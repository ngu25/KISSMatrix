"""aiohttp HTTP + WebSocket server for KISSMatrix.

Security boundaries:
- /studio, /ws/studio, and /api/admin/* enforce strict TCP loopback peer checks (127.0.0.1 / ::1).
- /ws requires a valid persistent CSPRNG pairing token checked via constant-time comparison.
- Remote phone clients can only trigger allowlisted (pageId, tileId) entries stored locally.
"""

from __future__ import annotations

import asyncio
import json
import socket
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from aiohttp import WSCloseCode, WSMsgType, web

from app import __version__, actions, net, os_hid
from app.config import AuthStore, ConfigStore, default_config, sanitize_config_for_pad
from app.templates import TemplateLibrary

LOOPBACK_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

MAX_PHONE_CONNECTIONS = 8
AUTH_HANDSHAKE_TIMEOUT_SEC = 3.0
AUTH_FAIL_WINDOW_SEC = 60.0
AUTH_MAX_FAILURES = 8
TRIGGER_RATE_PER_SEC = 15.0
TRIGGER_BURST_CAP = 20.0

SECURITY_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def _set_tcp_nodelay(request: web.Request) -> None:
    """Disable Nagle buffering on WebSocket TCP sockets for lowest Wi-Fi tap latency."""
    transport = request.transport
    if transport is None:
        return
    sock = transport.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass


@web.middleware
async def _security_headers_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
    try:
        resp = await handler(request)
    except web.HTTPException as exc:
        exc.headers.setdefault("X-Content-Type-Options", "nosniff")
        exc.headers.setdefault("X-Frame-Options", "DENY")
        exc.headers.setdefault("Referrer-Policy", "no-referrer")
        raise
    if not resp.prepared:
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if resp.content_type == "text/html":
            resp.headers.setdefault("Content-Security-Policy", SECURITY_CSP)
    return resp


def _peer_ip(request: web.Request) -> str:
    transport = request.transport
    if transport is not None:
        peer = transport.get_extra_info("peername")
        if isinstance(peer, tuple) and peer:
            return str(peer[0])
    return str(request.remote or "")


def _extract_host_name(host_header: str) -> str:
    raw = host_header.strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else ""
    return raw.split(":", 1)[0]


def _require_loopback(request: web.Request, *, require_csrf: bool = False) -> None:
    """Enforce loopback peer IP, Host allowlist (anti-DNS-rebinding), Origin check (anti-CSWSH), and CSRF header."""
    ip = _peer_ip(request)
    if ip not in LOOPBACK_ADDRS:
        raise web.HTTPForbidden(
            text=json.dumps({"error": "Studio and admin APIs are restricted to localhost (127.0.0.1)."}),
            content_type="application/json",
        )

    host_hdr = request.headers.get("Host")
    if host_hdr is not None and _extract_host_name(host_hdr) not in LOOPBACK_HOSTS:
        raise web.HTTPForbidden(
            text=json.dumps({"error": "Invalid Host header for localhost endpoint."}),
            content_type="application/json",
        )

    origin = request.headers.get("Origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
            raise web.HTTPForbidden(
                text=json.dumps({"error": "Cross-origin access to Studio is forbidden."}),
                content_type="application/json",
            )

    sec_fetch_site = request.headers.get("Sec-Fetch-Site")
    if sec_fetch_site and sec_fetch_site not in ("same-origin", "none"):
        raise web.HTTPForbidden(
            text=json.dumps({"error": "Cross-site request to Studio is forbidden."}),
            content_type="application/json",
        )

    if require_csrf and request.headers.get("X-KISSMatrix-Studio") != "1":
        raise web.HTTPForbidden(
            text=json.dumps({"error": "Missing required X-KISSMatrix-Studio CSRF header."}),
            content_type="application/json",
        )


class KISSMatrixServer:
    """Core runtime state, WebSocket hubs, active-window watcher, and aiohttp app."""

    def __init__(
        self,
        *,
        data_dir: Path,
        web_dir: Path,
        templates_dir: Path | None = None,
        port: int = 8765,
        dry_run: bool = False,
        enable_window_watcher: bool = True,
    ) -> None:
        self.data_dir = data_dir
        self.web_dir = web_dir
        self.templates_dir = templates_dir or (web_dir.parent / "templates")
        self.port = port
        self.dry_run = dry_run
        self.enable_window_watcher = enable_window_watcher

        self.config_store = ConfigStore(data_dir / "config.json")
        self.auth_store = AuthStore(data_dir / "auth.json")
        self.template_library = TemplateLibrary(self.templates_dir)

        self.phone_sockets: set[web.WebSocketResponse] = set()
        self.studio_sockets: set[web.WebSocketResponse] = set()
        self.audit_log: deque[dict[str, Any]] = deque(maxlen=60)
        self.recent_apps: deque[str] = deque(maxlen=12)

        self.active_process: str = ""
        self.active_title: str = ""
        self.hostname: str = socket.gethostname()
        self._watcher_task: asyncio.Task[None] | None = None
        self._asset_cache: dict[str, tuple[float, str]] = {}
        self._auth_failures: dict[str, deque[float]] = {}
        self.max_phone_connections: int = MAX_PHONE_CONNECTIONS
        self.trigger_rate_per_sec: float = TRIGGER_RATE_PER_SEC
        self.trigger_burst_cap: float = TRIGGER_BURST_CAP

    def _is_ip_auth_throttled(self, ip: str) -> bool:
        now = time.monotonic()
        q = self._auth_failures.get(ip)
        if not q:
            return False
        while q and (now - q[0]) > AUTH_FAIL_WINDOW_SEC:
            q.popleft()
        return len(q) >= AUTH_MAX_FAILURES

    def _record_auth_failure(self, ip: str) -> None:
        now = time.monotonic()
        q = self._auth_failures.setdefault(ip, deque())
        while q and (now - q[0]) > AUTH_FAIL_WINDOW_SEC:
            q.popleft()
        q.append(now)

    def _clear_auth_failures(self, ip: str) -> None:
        self._auth_failures.pop(ip, None)

    def build_app(self) -> web.Application:
        app = web.Application(
            client_max_size=4 * 1024 * 1024,
            middlewares=[_security_headers_middleware],
        )
        app.on_startup.append(self._on_startup)
        app.on_shutdown.append(self._on_shutdown)
        app.on_cleanup.append(self._on_cleanup)

        # Phone & Shared Static Web Assets
        app.router.add_get("/", self.handle_pad_html)
        app.router.add_get("/manifest.json", self.handle_manifest)
        app.router.add_get("/icons.js", self.handle_icons_js)
        app.router.add_get("/ws", self.handle_phone_ws)
        app.router.add_get("/api/health", self.handle_health)

        # Laptop-Only Studio & Admin APIs (strict loopback enforced)
        app.router.add_get("/studio", self.handle_studio_html)
        app.router.add_get("/ws/studio", self.handle_studio_ws)
        app.router.add_get("/api/admin/state", self.handle_admin_state)
        app.router.add_get("/api/admin/templates", self.handle_admin_templates)
        app.router.add_put("/api/admin/config", self.handle_admin_save_config)
        app.router.add_post("/api/admin/reset", self.handle_admin_reset)
        app.router.add_post("/api/admin/rotate-token", self.handle_admin_rotate_token)
        app.router.add_get("/api/admin/qr", self.handle_admin_qr)
        app.router.add_post("/api/admin/test-tile", self.handle_admin_test_tile)
        return app

    async def _on_startup(self, _app: web.Application) -> None:
        if self.enable_window_watcher:
            self._watcher_task = asyncio.create_task(self._active_window_loop())

    async def _on_shutdown(self, _app: web.Application) -> None:
        """Close active WebSockets BEFORE aiohttp drains connections so Ctrl+C exits in <100 ms."""
        if self._watcher_task is not None and not self._watcher_task.done():
            self._watcher_task.cancel()

        sockets = list(self.phone_sockets) + list(self.studio_sockets)
        self.phone_sockets.clear()
        self.studio_sockets.clear()
        if sockets:
            close_tasks = [
                ws.close(code=WSCloseCode.GOING_AWAY, message=b"Server shutting down")
                for ws in sockets
                if not ws.closed
            ]
            if close_tasks:
                try:
                    await asyncio.wait_for(asyncio.gather(*close_tasks, return_exceptions=True), timeout=0.5)
                except asyncio.TimeoutError:
                    pass

    async def _on_cleanup(self, _app: web.Application) -> None:
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            try:
                await asyncio.wait_for(self._watcher_task, timeout=0.5)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass

    # ------------------------------------------------------------------
    # Pairing helpers
    # ------------------------------------------------------------------
    def pairing_url(self, ip: str) -> str:
        return f"http://{ip}:{self.port}/?token={self.auth_store.token}"

    def pairing_payload(self, selected_ip: str | None = None, *, force_refresh: bool = False) -> dict[str, Any]:
        interfaces = net.discover_lan_interfaces(force_refresh=force_refresh)
        ip = selected_ip or interfaces[0]["ip"]
        if selected_ip and not any(i["ip"] == selected_ip for i in interfaces):
            # Allow custom IP/localhost for adb reverse convenience
            if selected_ip in ("127.0.0.1", "localhost"):
                ip = selected_ip
            else:
                ip = interfaces[0]["ip"]
        url = self.pairing_url(ip)
        return {
            "selectedIp": ip,
            "interfaces": interfaces,
            "url": url,
            "token": self.auth_store.token,
            "qrSvg": net.make_qr_svg(url),
            "port": self.port,
        }

    async def pairing_payload_async(self, selected_ip: str | None = None, *, force_refresh: bool = False) -> dict[str, Any]:
        return await asyncio.to_thread(self.pairing_payload, selected_ip, force_refresh=force_refresh)

    # ------------------------------------------------------------------
    # Broadcast helpers
    # ------------------------------------------------------------------
    async def _broadcast(self, sockets: set[web.WebSocketResponse], payload: dict[str, Any]) -> None:
        if not sockets:
            return
        text = json.dumps(payload, ensure_ascii=False)
        stale: list[web.WebSocketResponse] = []
        for ws in list(sockets):
            if ws.closed:
                stale.append(ws)
                continue
            try:
                await ws.send_str(text)
            except Exception:
                stale.append(ws)
        for ws in stale:
            sockets.discard(ws)

    async def _broadcast_studio_status(self) -> None:
        await self._broadcast(
            self.studio_sockets,
            {
                "type": "status",
                "connectedPhones": len(self.phone_sockets),
                "activeProcess": self.active_process,
                "activeTitle": self.active_title,
                "recentApps": list(self.recent_apps),
            },
        )

    async def _record_audit(self, entry: dict[str, Any]) -> None:
        self.audit_log.appendleft(entry)
        await self._broadcast(self.studio_sockets, {"type": "audit", "entry": entry})

    # ------------------------------------------------------------------
    # Background active-window watcher
    # ------------------------------------------------------------------
    async def _active_window_loop(self) -> None:
        while True:
            try:
                auto_on = bool(self.config_store.data.get("settings", {}).get("autoSwitch", False))
                # Pause polling completely when nobody needs live window updates (near-zero idle CPU)
                if not self.studio_sockets and (not self.phone_sockets or not auto_on):
                    await asyncio.sleep(0.8)
                    continue

                proc, title = os_hid.get_foreground_app() if os_hid.IS_WINDOWS else await asyncio.to_thread(os_hid.get_foreground_app)
                if proc and proc != self.active_process:
                    self.active_process = proc
                    self.active_title = title
                    if proc in self.recent_apps:
                        self.recent_apps.remove(proc)
                    self.recent_apps.appendleft(proc)

                    matched_page = self.config_store.match_page_for_process(proc) if auto_on else None
                    await self._broadcast(
                        self.phone_sockets,
                        {
                            "type": "active_app",
                            "process": proc,
                            "title": title[:80],
                            "matchedPageId": matched_page,
                        },
                    )
                    await self._broadcast_studio_status()
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            await asyncio.sleep(0.45)

    # ------------------------------------------------------------------
    # Static web handlers (mtime-cached in memory)
    # ------------------------------------------------------------------
    def _serve_web_file(self, filename: str, content_type: str) -> web.Response:
        path = self.web_dir / filename
        if not path.is_file():
            raise web.HTTPNotFound(text=f"Missing asset: {filename}")
        mtime = path.stat().st_mtime
        cached = self._asset_cache.get(filename)
        if cached is not None and cached[0] == mtime:
            body = cached[1]
        else:
            body = path.read_text(encoding="utf-8")
            self._asset_cache[filename] = (mtime, body)
        return web.Response(
            text=body,
            content_type=content_type,
            headers={"Cache-Control": "no-cache"},
        )

    async def handle_pad_html(self, _request: web.Request) -> web.Response:
        return self._serve_web_file("pad.html", "text/html")

    async def handle_manifest(self, _request: web.Request) -> web.Response:
        return self._serve_web_file("manifest.json", "application/manifest+json")

    async def handle_icons_js(self, _request: web.Request) -> web.Response:
        return self._serve_web_file("icons.js", "application/javascript")

    async def handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "name": "KISSMatrix", "version": __version__})

    async def handle_studio_html(self, request: web.Request) -> web.Response:
        _require_loopback(request)
        return self._serve_web_file("studio.html", "text/html")

    # ------------------------------------------------------------------
    # Admin API handlers (strictly loopback-only)
    # ------------------------------------------------------------------
    async def handle_admin_state(self, request: web.Request) -> web.Response:
        _require_loopback(request)
        pairing = await self.pairing_payload_async()
        return web.json_response(
            {
                "version": __version__,
                "hostname": self.hostname,
                "config": self.config_store.data,
                "templates": self.template_library.list_templates(),
                "pairing": pairing,
                "connectedPhones": len(self.phone_sockets),
                "activeProcess": self.active_process,
                "activeTitle": self.active_title,
                "recentApps": list(self.recent_apps),
                "auditLog": list(self.audit_log),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_templates(self, request: web.Request) -> web.Response:
        _require_loopback(request)
        return web.json_response(
            {"ok": True, "templates": self.template_library.list_templates()},
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_save_config(self, request: web.Request) -> web.Response:
        _require_loopback(request, require_csrf=True)
        try:
            body = await request.json()
            updated = self.config_store.update(body)
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

        await self._broadcast(
            self.phone_sockets,
            {"type": "config_updated", "config": sanitize_config_for_pad(updated)},
        )
        return web.json_response(
            {"ok": True, "config": updated, "pushedPhones": len(self.phone_sockets)},
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_reset(self, request: web.Request) -> web.Response:
        _require_loopback(request, require_csrf=True)
        updated = self.config_store.update(default_config())
        await self._broadcast(
            self.phone_sockets,
            {"type": "config_updated", "config": sanitize_config_for_pad(updated)},
        )
        return web.json_response(
            {"ok": True, "config": updated},
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_rotate_token(self, request: web.Request) -> web.Response:
        _require_loopback(request, require_csrf=True)
        self.auth_store.rotate()
        # Immediately kick all active phone sessions so old QR codes stop working
        for ws in list(self.phone_sockets):
            try:
                await ws.close(code=4001, message=b"Pairing token rotated")
            except Exception:
                pass
        self.phone_sockets.clear()
        await self._broadcast_studio_status()

        selected_ip = request.query.get("ip")
        pairing = await self.pairing_payload_async(selected_ip)
        return web.json_response(
            {"ok": True, "pairing": pairing},
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_qr(self, request: web.Request) -> web.Response:
        _require_loopback(request)
        selected_ip = request.query.get("ip")
        pairing = await self.pairing_payload_async(selected_ip)
        return web.json_response(
            pairing,
            headers={"Cache-Control": "no-store"},
        )

    async def handle_admin_test_tile(self, request: web.Request) -> web.Response:
        _require_loopback(request, require_csrf=True)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON body"}, status=400)

        page_id = str(body.get("pageId") or "")
        tile_id = str(body.get("tileId") or "")
        prompt_val = body.get("prompt")
        found = self.config_store.find_tile(page_id, tile_id)
        if not found:
            return web.json_response({"ok": False, "error": "Tile not found (save config first)"}, status=404)

        page, tile = found
        t0 = time.perf_counter()
        result = await actions.execute_tile(
            tile,
            prompt_value=str(prompt_val) if prompt_val is not None else None,
            dry_run=self.dry_run,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        await self._record_audit(
            {
                "time": datetime.now().strftime("%H:%M:%S"),
                "source": "Studio (test)",
                "page": page.get("name", page_id),
                "tile": tile.get("label") or tile_id,
                "actionType": tile.get("action", {}).get("type", ""),
                "ok": result.ok,
                "message": result.message,
                "ms": elapsed_ms,
            }
        )
        return web.json_response(
            {
                "ok": result.ok,
                "message": result.message,
                "switchPageId": result.switch_page_id,
                "ms": elapsed_ms,
            }
        )

    # ------------------------------------------------------------------
    # WebSocket handlers
    # ------------------------------------------------------------------
    async def handle_studio_ws(self, request: web.Request) -> web.WebSocketResponse:
        _require_loopback(request)
        _set_tcp_nodelay(request)
        ws = web.WebSocketResponse(heartbeat=20.0)
        await ws.prepare(request)
        self.studio_sockets.add(ws)
        try:
            await ws.send_str(
                json.dumps(
                    {
                        "type": "status",
                        "connectedPhones": len(self.phone_sockets),
                        "activeProcess": self.active_process,
                        "activeTitle": self.active_title,
                        "recentApps": list(self.recent_apps),
                    }
                )
            )
            async for _msg in ws:
                pass
        finally:
            self.studio_sockets.discard(ws)
        return ws

    async def handle_phone_ws(self, request: web.Request) -> web.WebSocketResponse:
        peer = _peer_ip(request)
        if self._is_ip_auth_throttled(peer):
            raise web.HTTPTooManyRequests(
                text=json.dumps({"error": "Too many failed pairing attempts. Try again in 60 seconds."}),
                content_type="application/json",
            )

        if len(self.phone_sockets) >= self.max_phone_connections:
            raise web.HTTPTooManyRequests(
                text=json.dumps({"error": "Maximum concurrent phone connections reached."}),
                content_type="application/json",
            )

        _set_tcp_nodelay(request)
        ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=64 * 1024)
        await ws.prepare(request)

        # Authenticate via X-KISSMatrix-Token header OR first WebSocket auth frame (never URL query string)
        header_token = request.headers.get("X-KISSMatrix-Token")
        authenticated = False
        if header_token is not None:
            authenticated = self.auth_store.verify(header_token)
        else:
            try:
                first_msg = await asyncio.wait_for(ws.receive(), timeout=AUTH_HANDSHAKE_TIMEOUT_SEC)
                if first_msg.type == WSMsgType.TEXT:
                    auth_payload = json.loads(first_msg.data)
                    if isinstance(auth_payload, dict) and auth_payload.get("type") == "auth":
                        authenticated = self.auth_store.verify(str(auth_payload.get("token") or ""))
            except (asyncio.TimeoutError, json.JSONDecodeError, Exception):
                authenticated = False

        if not authenticated:
            self._record_auth_failure(peer)
            await ws.close(code=4003, message=b"Authentication failed")
            return ws

        self._clear_auth_failures(peer)
        self.phone_sockets.add(ws)
        await self._broadcast_studio_status()

        # Token-bucket rate limiter per connected phone
        tokens = self.trigger_burst_cap
        last_refill = time.monotonic()

        try:
            matched_page = (
                self.config_store.match_page_for_process(self.active_process)
                if self.config_store.data.get("settings", {}).get("autoSwitch", False)
                else None
            )
            await ws.send_str(
                json.dumps(
                    {
                        "type": "init",
                        "serverName": self.hostname,
                        "config": sanitize_config_for_pad(self.config_store.data),
                        "activeProcess": self.active_process,
                        "matchedPageId": matched_page,
                    },
                    ensure_ascii=False,
                )
            )

            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue

                mtype = data.get("type")
                if mtype == "ping":
                    await ws.send_str(json.dumps({"type": "pong", "ts": data.get("ts", 0)}))
                    continue

                if mtype == "trigger":
                    req_id = str(data.get("requestId") or "")[:40]
                    page_id = str(data.get("pageId") or "")
                    tile_id = str(data.get("tileId") or "")

                    now = time.monotonic()
                    tokens = min(self.trigger_burst_cap, tokens + (now - last_refill) * self.trigger_rate_per_sec)
                    last_refill = now
                    if tokens < 1.0:
                        await ws.send_str(
                            json.dumps(
                                {
                                    "type": "result",
                                    "requestId": req_id,
                                    "tileId": tile_id,
                                    "ok": False,
                                    "message": "Rate limit exceeded — slow down taps",
                                }
                            )
                        )
                        continue
                    tokens -= 1.0

                    prompt_val = data.get("prompt")
                    if prompt_val is not None:
                        prompt_val = str(prompt_val)[:240]

                    found = self.config_store.find_tile(page_id, tile_id)
                    if not found:
                        await ws.send_str(
                            json.dumps(
                                {
                                    "type": "result",
                                    "requestId": req_id,
                                    "tileId": tile_id,
                                    "ok": False,
                                    "message": "Tile not found on server",
                                }
                            )
                        )
                        continue

                    page, tile = found
                    t0 = time.perf_counter()
                    result = await actions.execute_tile(
                        tile,
                        prompt_value=prompt_val,
                        dry_run=self.dry_run,
                    )
                    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

                    await ws.send_str(
                        json.dumps(
                            {
                                "type": "result",
                                "requestId": req_id,
                                "tileId": tile_id,
                                "ok": result.ok,
                                "message": result.message,
                                "switchPageId": result.switch_page_id,
                                "ms": elapsed_ms,
                            },
                            ensure_ascii=False,
                        )
                    )
                    await self._record_audit(
                        {
                            "time": datetime.now().strftime("%H:%M:%S"),
                            "source": peer,
                            "page": page.get("name", page_id),
                            "tile": tile.get("label") or tile_id,
                            "actionType": tile.get("action", {}).get("type", ""),
                            "ok": result.ok,
                            "message": result.message,
                            "ms": elapsed_ms,
                        }
                    )
        finally:
            self.phone_sockets.discard(ws)
            await self._broadcast_studio_status()

        return ws
