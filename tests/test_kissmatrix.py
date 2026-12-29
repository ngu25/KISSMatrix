"""End-to-end, security, HID struct, and Git-safety tests for KISSMatrix."""

from __future__ import annotations

import asyncio
import ctypes
import json
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import actions, net, os_hid
from app.config import AuthStore, ConfigStore, default_config, sanitize_config_for_pad, validate_and_normalize_config
from app.server import KISSMatrixServer, _require_loopback
from app.templates import TemplateLibrary


class TestKISSMatrixUnit(unittest.TestCase):
    def test_win32_input_struct_size(self) -> None:
        if platform.system() == "Windows":
            expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
            self.assertEqual(ctypes.sizeof(os_hid.INPUT), expected)
            proc, title = os_hid.get_foreground_app()
            self.assertIsInstance(proc, str)
            self.assertIsInstance(title, str)

    def test_config_sanitization_strips_laptop_secrets(self) -> None:
        cfg = default_config()
        cfg["pages"][1]["tiles"][6]["action"]["repoPath"] = r"C:\Secret\PrivateRepo"
        pad_cfg = sanitize_config_for_pad(cfg)
        raw = json.dumps(pad_cfg)
        self.assertNotIn("PrivateRepo", raw)
        self.assertNotIn("repoPath", raw)
        # Prompt metadata IS exposed so phone opens the commit-message sheet
        commit_tile = pad_cfg["pages"][1]["tiles"][6]
        self.assertTrue(commit_tile["requiresPrompt"])
        self.assertTrue(commit_tile["holdToConfirm"])

    def test_auth_store_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(Path(td) / "auth.json")
            tok1 = store.token
            self.assertTrue(store.verify(tok1))
            self.assertFalse(store.verify("wrong-token"))
            tok2 = store.rotate()
            self.assertNotEqual(tok1, tok2)
            self.assertFalse(store.verify(tok1))
            self.assertTrue(store.verify(tok2))

    def test_qr_and_lan_discovery(self) -> None:
        ifaces = net.discover_lan_interfaces()
        self.assertGreaterEqual(len(ifaces), 1)
        self.assertIn("ip", ifaces[0])
        svg = net.make_qr_svg("http://192.168.1.50:8765/?token=abc1234567890")
        self.assertIn("<svg", svg)
        self.assertIn('viewBox="', svg)
        self.assertNotIn('width="', svg)
        self.assertIn('shape-rendering="crispEdges"', svg)
        term = net.make_qr_terminal("http://192.168.1.50:8765/?token=abc1234567890")
        self.assertGreater(len(term), 20)

    def test_git_commit_push_is_shell_injection_safe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            remote = base / "remote.git"
            repo = base / "work"
            marker = base / "should_not_exist.txt"

            subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
            subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@kissmatrix.local"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "KISSMatrix Test"], check=True)
            subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(remote)], check=True)
            (repo / "hello.txt").write_text("initial\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
            branch = subprocess.run(
                ["git", "-C", str(repo), "branch", "--show-current"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", branch], check=True, capture_output=True)

            # Modify file and test commit_push with malicious shell metacharacters in prompt
            (repo / "hello.txt").write_text("updated\n", encoding="utf-8")
            tile = {
                "id": "d7",
                "label": "Commit & Push",
                "action": {
                    "type": "git_workflow",
                    "operation": "commit_push",
                    "repoPath": str(repo),
                    "defaultMessage": "wip",
                    "promptMessage": True,
                },
            }
            malicious_msg = f'fix: safe & echo pwned > "{marker}" && whoami'
            res = asyncio.run(actions.execute_tile(tile, prompt_value=malicious_msg, dry_run=False))
            self.assertTrue(res.ok, res.message)
            self.assertFalse(marker.exists(), "Shell metacharacter must NEVER be executed!")

            last_msg = subprocess.run(
                ["git", "-C", str(repo), "log", "-1", "--pretty=%s"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            self.assertEqual(last_msg, malicious_msg)

    def test_loopback_guard_rejects_lan_ip(self) -> None:
        class FakeTransport:
            def get_extra_info(self, key: str):
                return ("192.168.1.42", 54321) if key == "peername" else None

        class FakeReq:
            transport = FakeTransport()
            remote = "192.168.1.42"
            headers = {"Host": "192.168.1.42:8765"}

        with self.assertRaises(web.HTTPForbidden):
            _require_loopback(FakeReq())  # type: ignore[arg-type]

    def test_strict_color_and_raster_image_validation(self) -> None:
        cfg = default_config()
        cfg["pages"][0]["tiles"][0]["color"] = "red; background:url(evil)"
        cfg["pages"][0]["tiles"][1]["iconType"] = "image"
        cfg["pages"][0]["tiles"][1]["icon"] = "data:image/svg+xml;base64,PHN2Zz48c2NyaXB0Lz48L3N2Zz4="
        normalized = validate_and_normalize_config(cfg)
        self.assertEqual(normalized["pages"][0]["tiles"][0]["color"], "#38bdf8")
        self.assertEqual(normalized["pages"][0]["tiles"][1]["iconType"], "svg")
        self.assertEqual(normalized["pages"][0]["tiles"][1]["icon"], "zap")

    def test_modular_template_library_and_macro_restart(self) -> None:
        lib = TemplateLibrary(ROOT / "templates")
        templates = lib.list_templates()
        ids = {t["id"] for t in templates}
        for required in ("kicad", "vscode", "video_editing", "figma", "meetings", "cad_3d"):
            self.assertIn(required, ids)
        for tpl in templates:
            self.assertEqual(len(tpl["tiles"]), 9, f"Template {tpl['id']} must have 9 tiles")
            for tile in tpl["tiles"]:
                self.assertRegex(tile["color"], r"^#[0-9a-fA-F]{6}$")
                self.assertTrue(tile["label"])
                self.assertIn("type", tile["action"])

        # KiCad Restart tile uses close_app + delay + launch_app macro
        kicad = next(t for t in templates if t["id"] == "kicad")
        restart_tile = kicad["tiles"][0]
        self.assertTrue(restart_tile["holdToConfirm"])
        res = asyncio.run(actions.execute_tile(restart_tile, dry_run=True))
        self.assertTrue(res.ok, res.message)
        self.assertIn("dry-run", res.message.lower())

        # Auto-discovery detects newly dropped JSON files without restart
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            tlib = TemplateLibrary(tdir)
            self.assertEqual(tlib.list_templates(), [])
            (tdir / "custom_eda.json").write_text(
                json.dumps({"id": "custom_eda", "name": "Custom EDA", "category": "Hardware", "tiles": []}),
                encoding="utf-8",
            )
            discovered = tlib.list_templates()
            self.assertEqual(len(discovered), 1)
            self.assertEqual(discovered[0]["id"], "custom_eda")
            self.assertEqual(len(discovered[0]["tiles"]), 9)


class TestKISSMatrixServerE2E(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.srv = KISSMatrixServer(
            data_dir=self.data_dir,
            web_dir=ROOT / "web",
            port=0,
            dry_run=True,
            enable_window_watcher=False,
        )
        self.app = self.srv.build_app()
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, host="127.0.0.1", port=0)
        await self.site.start()
        sock = self.site._server.sockets[0]  # type: ignore[union-attr]
        self.port = sock.getsockname()[1]
        self.srv.port = self.port
        self.base_url = f"http://127.0.0.1:{self.port}"

    async def asyncTearDown(self) -> None:
        await self.runner.cleanup()
        self._tmp.cleanup()

    async def test_full_http_ws_and_security_flow(self) -> None:
        async with ClientSession() as session:
            # 1. Static web surfaces render
            async with session.get(f"{self.base_url}/") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("KISSMatrix", await r.text())

            async with session.get(f"{self.base_url}/studio") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("KISSMatrix Studio", await r.text())

            async with session.get(f"{self.base_url}/icons.js") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("KISSMatrixIcons", await r.text())

            # 2. Admin state & templates API work on loopback
            async with session.get(f"{self.base_url}/api/admin/state") as r:
                self.assertEqual(r.status, 200)
                state = await r.json()
                self.assertEqual(len(state["config"]["pages"]), 3)
                self.assertGreaterEqual(len(state.get("templates", [])), 6)
                token = state["pairing"]["token"]

            async with session.get(f"{self.base_url}/api/admin/templates") as r:
                self.assertEqual(r.status, 200)
                tpl_data = await r.json()
                self.assertTrue(tpl_data["ok"])
                self.assertIn("kicad", {t["id"] for t in tpl_data["templates"]})

            # 2b. Security: DNS rebinding Host, cross-origin Origin, Sec-Fetch-Site, and missing CSRF header blocked
            async with session.get(f"{self.base_url}/api/admin/state", headers={"Host": "evil.example:8765"}) as r:
                self.assertEqual(r.status, 403)
            async with session.get(f"{self.base_url}/api/admin/templates", headers={"Origin": "https://evil.example"}) as r:
                self.assertEqual(r.status, 403)
            async with session.get(f"{self.base_url}/api/admin/state", headers={"Origin": "https://evil.example"}) as r:
                self.assertEqual(r.status, 403)
            async with session.get(f"{self.base_url}/api/admin/state", headers={"Sec-Fetch-Site": "cross-site"}) as r:
                self.assertEqual(r.status, 403)
            async with session.post(f"{self.base_url}/api/admin/reset") as r:
                self.assertEqual(r.status, 403)
            with self.assertRaises(Exception):
                await session.ws_connect(f"{self.base_url}/ws/studio", headers={"Origin": "https://evil.example"})

            # 3. Phone WebSocket rejects bad first-frame token (and ignores ?token= query string alone)
            async with session.ws_connect(f"{self.base_url}/ws?token={token}") as ws_bad:
                await ws_bad.send_str(json.dumps({"type": "auth", "token": "invalid"}))
                close_frame = await ws_bad.receive()
                self.assertEqual(close_frame.type, WSMsgType.CLOSE)
                self.assertEqual(close_frame.data, 4003)

            # 4. Phone WebSocket connects cleanly via first-frame auth (no token in URL)
            async with session.ws_connect(f"{self.base_url}/ws") as ws:
                await ws.send_str(json.dumps({"type": "auth", "token": token}))
                init_msg = json.loads(await ws.receive_str())
                self.assertEqual(init_msg["type"], "init")
                self.assertEqual(len(init_msg["config"]["pages"]), 3)

                await ws.send_str(json.dumps({"type": "ping", "ts": 1234}))
                pong = json.loads(await ws.receive_str())
                self.assertEqual(pong["type"], "pong")
                self.assertEqual(pong["ts"], 1234)

                # Trigger allowlisted tile
                await ws.send_str(json.dumps({"type": "trigger", "requestId": "req1", "pageId": "general", "tileId": "g4"}))
                res = json.loads(await ws.receive_str())
                self.assertEqual(res["type"], "result")
                self.assertTrue(res["ok"])
                self.assertEqual(res["requestId"], "req1")

                # Unknown tile must be rejected cleanly
                await ws.send_str(json.dumps({"type": "trigger", "requestId": "req2", "pageId": "general", "tileId": "evil_inject"}))
                bad_res = json.loads(await ws.receive_str())
                self.assertFalse(bad_res["ok"])

                # 5. Studio config save pushes live config_updated over WebSocket
                cfg = state["config"]
                cfg["pages"][0]["tiles"][0]["label"] = "My Custom IDE"
                async with session.put(
                    f"{self.base_url}/api/admin/config",
                    json=cfg,
                    headers={"X-KISSMatrix-Studio": "1"},
                ) as r:
                    self.assertEqual(r.status, 200)
                    save_data = await r.json()
                    self.assertTrue(save_data["ok"])
                    self.assertEqual(save_data["pushedPhones"], 1)

                upd = json.loads(await ws.receive_str())
                self.assertEqual(upd["type"], "config_updated")
                self.assertEqual(upd["config"]["pages"][0]["tiles"][0]["label"], "My Custom IDE")

                # 6. Rotating token immediately kicks active phone with code 4001
                async with session.post(
                    f"{self.base_url}/api/admin/rotate-token",
                    headers={"X-KISSMatrix-Studio": "1"},
                ) as r:
                    self.assertEqual(r.status, 200)
                    rot = await r.json()
                    new_token = rot["pairing"]["token"]
                    self.assertNotEqual(new_token, token)

                close_msg = await ws.receive()
                self.assertEqual(close_msg.type, WSMsgType.CLOSE)
                self.assertEqual(close_msg.data, 4001)

    async def test_local_vulnerability_suite_phone_and_laptop(self) -> None:
        async with ClientSession() as session:
            # 1. Security headers present on Phone (/) and Laptop (/studio)
            for route in ("/", "/studio"):
                async with session.get(f"{self.base_url}{route}") as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
                    self.assertEqual(r.headers.get("Referrer-Policy"), "no-referrer")
                    csp = r.headers.get("Content-Security-Policy", "")
                    self.assertIn("frame-ancestors 'none'", csp)
                    self.assertIn("default-src 'self'", csp)

            # 2. Sensitive files & path traversal blocked (404)
            for bad_path in ("/auth.json", "/config.json", "/../auth.json", "/%2e%2e/auth.json", "/app/config.py"):
                async with session.get(f"{self.base_url}{bad_path}") as r:
                    self.assertIn(r.status, (400, 403, 404), f"{bad_path} returned {r.status}")

            # 3. Blind text/plain CSRF without X-KISSMatrix-Studio header blocked (403)
            async with session.post(
                f"{self.base_url}/api/admin/test-tile",
                data='{"pageId":"general","tileId":"g1"}',
                headers={"Content-Type": "text/plain"},
            ) as r:
                self.assertEqual(r.status, 403)

            # 4. Dangerous URI schemes rejected by open_url action
            for bad_url in (
                "file:///C:/Windows/System32/calc.exe",
                "javascript:alert(1)",
                "ms-msdt:/id",
                "cmd:calc",
            ):
                res = await actions.execute_tile(
                    {"id": "u", "label": "BadURL", "action": {"type": "open_url", "url": bad_url}},
                    dry_run=False,
                )
                self.assertFalse(res.ok, f"Dangerous URI scheme allowed: {bad_url}")

            # 5. Oversized custom image (> 512 KB) rejected on config save
            cfg = default_config()
            cfg["pages"][0]["tiles"][0]["iconType"] = "image"
            cfg["pages"][0]["tiles"][0]["icon"] = "data:image/png;base64," + ("A" * (600 * 1024))
            async with session.put(
                f"{self.base_url}/api/admin/config",
                json=cfg,
                headers={"X-KISSMatrix-Studio": "1"},
            ) as r:
                self.assertEqual(r.status, 400)

            # 6. Phone WebSocket rejects forged inline actions & malformed JSON without crashing
            token = self.srv.auth_store.token
            async with session.ws_connect(f"{self.base_url}/ws") as ws:
                await ws.send_str(json.dumps({"type": "auth", "token": token}))
                _init = json.loads(await ws.receive_str())
                await ws.send_str("{broken json")
                await ws.send_str(
                    json.dumps(
                        {
                            "type": "trigger",
                            "requestId": "forged",
                            "pageId": "nonexistent",
                            "tileId": "evil",
                            "action": {"type": "shell", "program": "calc"},
                            "prompt": "X" * 10000,
                        }
                    )
                )
                reply = json.loads(await ws.receive_str())
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["requestId"], "forged")

    async def test_rate_limit_connection_cap_and_auth_throttling(self) -> None:
        token = self.srv.auth_store.token
        self.srv.max_phone_connections = 2
        self.srv.trigger_burst_cap = 3.0
        self.srv.trigger_rate_per_sec = 1.0

        async with ClientSession() as session:
            # 1. Connection cap: 2 allowed, 3rd gets 429 Too Many Requests
            ws1 = await session.ws_connect(f"{self.base_url}/ws")
            await ws1.send_str(json.dumps({"type": "auth", "token": token}))
            _ = await ws1.receive_str()

            ws2 = await session.ws_connect(f"{self.base_url}/ws")
            await ws2.send_str(json.dumps({"type": "auth", "token": token}))
            _ = await ws2.receive_str()

            with self.assertRaises(Exception) as ctx:
                await session.ws_connect(f"{self.base_url}/ws")
            self.assertIn("429", str(ctx.exception))

            # 2. Trigger burst rate limiting (burst cap = 3 -> 4th instant tap rate-limited)
            for i in range(3):
                await ws1.send_str(json.dumps({"type": "trigger", "requestId": f"ok_{i}", "pageId": "general", "tileId": "g4"}))
                r = json.loads(await ws1.receive_str())
                self.assertTrue(r["ok"])
            await ws1.send_str(json.dumps({"type": "trigger", "requestId": "rl", "pageId": "general", "tileId": "g4"}))
            rl_res = json.loads(await ws1.receive_str())
            self.assertFalse(rl_res["ok"])
            self.assertIn("Rate limit", rl_res["message"])

            await ws1.close()
            await ws2.close()

            # 3. Repeated failed auth attempts trigger 429 IP lockout
            for _ in range(8):
                async with session.ws_connect(f"{self.base_url}/ws") as wbad:
                    await wbad.send_str(json.dumps({"type": "auth", "token": "wrong"}))
                    close_msg = await wbad.receive()
                    self.assertEqual(close_msg.data, 4003)

            with self.assertRaises(Exception) as ctx2:
                await session.ws_connect(f"{self.base_url}/ws")
            self.assertIn("429", str(ctx2.exception))

    async def test_fast_shutdown_with_active_websockets(self) -> None:
        import time

        token = self.srv.auth_store.token
        async with ClientSession() as session:
            ws_phone = await session.ws_connect(f"{self.base_url}/ws")
            await ws_phone.send_str(json.dumps({"type": "auth", "token": token}))
            ws_studio = await session.ws_connect(f"{self.base_url}/ws/studio")
            _ = await ws_phone.receive_str()
            _ = await ws_studio.receive_str()

            t0 = time.perf_counter()
            await self.runner.cleanup()
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 0.5, f"Shutdown took too long: {elapsed:.2f}s")

            await ws_phone.close()
            await ws_studio.close()
            # Re-setup minimal runner so asyncTearDown cleanup is a clean no-op
            self.runner = web.AppRunner(self.srv.build_app(), shutdown_timeout=1.0)
            await self.runner.setup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
