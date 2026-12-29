---
trigger: always_on
description: KISSMatrix architecture map, non-negotiable KISS & security invariants, cross-platform rules, and test commands.
---

# KISSMatrix Project Rules

KISSMatrix (**K**eep **I**t **S**uper **S**imple) turns any smartphone browser (PWA) into a wireless 3×3 tactile shortcut keypad for a Windows/macOS/Linux computer via a lightweight local Python server.

## Architecture & File Map

- `kissmatrix.py` — CLI entry point (`--host`, `--port`, `--no-open`, `--dry-run`, `--data-dir`), signal handling, graceful `<1 ms` shutdown.
- `app/server.py` — `aiohttp` HTTP + WebSocket server, strict loopback admin guard, first-frame WS auth, connection caps & rate limiter, `TCP_NODELAY`, security headers, mtime-cached static assets, idle-aware active-window watcher.
- `app/config.py` — Config schema, OS-agnostic starter 3-page defaults, atomic JSON persistence (`config.json`), 192-bit CSPRNG token auth (`auth.json`), pad config sanitizer.
- `app/actions.py` — Allowlist-only action dispatcher (10 action types: `hotkey`, `macro` including `close_app`/`launch_app` steps, `media`, `launch_app` with cross-OS `terminal`/`camera`/`kicad` aliases, `close_app`, `git_workflow`, `shell`, `snippet`, `open_url`, `switch_page`).
- `app/templates.py` — Auto-discovering, mtime-cached modular template library loading `templates/*.json` with full tile validation.
- `templates/` — Plug-and-play modular template JSON files (`kicad.json`, `vscode.json`, `video_editing.json`, `figma.json`, `meetings.json`, `cad_3d.json`) + `templates/README.md`.
- `app/os_hid.py` — Native Win32 `ctypes` HID (`SendInput`, `LockWorkStation`, `WM_CLOSE`, `HWND`-cached foreground process) + macOS (`osascript`) and Linux (`xdotool`) adapters.
- `app/net.py` — TTL-cached LAN interface discovery & crisp `viewBox` SVG QR generator (`segno`).
- `web/` — Zero-build vanilla HTML/CSS/JS UIs (`pad.html`, `studio.html`, `icons.js`, `manifest.json`).
- `setup.bat` / `start.bat` / `setup.sh` / `start.sh` — One-shot clone-and-launch scripts creating an isolated `.venv/`.
- `tests/test_kissmatrix.py` — Unit, E2E, performance, and security tests (run in `.github/workflows/ci.yml` on Windows, Ubuntu, and macOS).

## Non-Negotiable Invariants

1. **KISS & Zero `.exe`:** Keep dependencies minimal (`aiohttp`, `segno` only in `requirements.txt`), zero frontend build step (`npm`/bundlers), zero compiled binaries.
2. **Security Boundaries:**
   - `/studio`, `/ws/studio`, and `/api/admin/*` MUST stay strictly loopback-only (`_peer_ip` in `127.0.0.1` / `::1`) with `Host`, `Origin`, `Sec-Fetch-Site`, and `X-KISSMatrix-Studio: 1` CSRF checks.
   - Phone `/ws` MUST authenticate via the first WebSocket frame (`{"type":"auth","token":"..."}`), never URL query strings, with constant-time `hmac.compare_digest`.
   - Phone triggers MUST remain allowlist-only `(pageId, tileId)` — never accept raw shell strings, paths, or arbitrary keycodes over `/ws`, and never leak laptop paths in `sanitize_config_for_pad()`.
   - Git workflows and shell actions MUST execute with `shell=False` and literal OS argv lists.
   - Preserve HTTP security headers (`Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`), connection caps, failed-auth IP lockouts, and tap rate limiting.
3. **Privacy & Hygiene:** Never commit `auth.json`, `config.json`, `.venv/`, or `promo/`. Never reference third-party commercial macro-keypad brands in docs, UI, or code.
4. **Cross-Platform Scripts:** Keep `*.sh` LF-only and executable (`0755`), `*.bat` CRLF (enforced by `.gitattributes`). Do not print pairing QR codes or tokens to the launch terminal (QR belongs in Studio only).
5. **Fast Shutdown:** Keep WebSocket/watcher teardown in `app.on_shutdown` with `shutdown_timeout=1.0` so `Ctrl+C` exits in `<100 ms`.

## Verification Commands

```powershell
# Windows (inside repo root)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# macOS / Linux
.venv/bin/python -m unittest discover -s tests -v
```

Verify JS syntax (e.g., `node --check`) after editing `web/icons.js`, `web/pad.html`, or `web/studio.html`.
