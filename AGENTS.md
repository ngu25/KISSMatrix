# AGENTS.md — KISSMatrix Guide for Coding Agents

KISSMatrix (**K**eep **I**t **S**uper **S**imple) turns any smartphone browser (PWA) into a wireless 3×3 tactile shortcut keypad for a Windows/macOS/Linux computer via a lightweight local Python server.

## Architecture & File Map

- `kissmatrix.py` — CLI entry point (`--host`, `--port`, `--no-open`, `--dry-run`, `--data-dir`), signal handling, graceful `<1 ms` shutdown.
- `app/server.py` — `aiohttp` HTTP + WebSocket server, strict loopback admin guard, first-frame WS auth, connection caps & rate limiter, `TCP_NODELAY`, security headers, mtime-cached static assets, idle-aware active-window watcher.
- `app/config.py` — Config schema, starter 3-page defaults, atomic JSON persistence (`config.json`), 192-bit CSPRNG token auth (`auth.json`), pad config sanitizer.
- `app/actions.py` — Allowlist-only action dispatcher (10 action types: `hotkey`, `macro`, `media`, `launch_app`, `close_app`, `git_workflow`, `shell`, `snippet`, `open_url`, `switch_page`).
- `app/os_hid.py` — Native Win32 `ctypes` HID (`SendInput`, `LockWorkStation`, `WM_CLOSE`, `HWND`-cached foreground process) + macOS (`osascript`) and Linux (`xdotool`) adapters.
- `app/net.py` — TTL-cached LAN interface discovery & crisp `viewBox` SVG QR generator (`segno`).
- `web/` — Zero-build vanilla HTML/CSS/JS UIs:
  - `pad.html` — Phone 3×3 tactile PWA keypad (manual swipe + Page Lock, `pointerdown` fast-fire when locked, hold-to-confirm ring, quick-prompt sheet).
  - `studio.html` — Localhost-only Web Editor (above-the-fold Pages + compact Pair Phone QR card, drag-swap tiles, hotkey recorder, SVG/Emoji/Image icons, live audit log).
  - `icons.js`, `manifest.json` — Shared SVG icon library and PWA manifest.
- `setup.bat` / `start.bat` / `setup.sh` / `start.sh` — One-shot clone-and-launch scripts creating an isolated `.venv/`.
- `tests/test_kissmatrix.py` — Automated unit, E2E, performance, and security test suite (also run in `.github/workflows/ci.yml` on Windows, Ubuntu, and macOS).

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

For JS edits in `web/icons.js`, `web/pad.html`, or `web/studio.html`, verify syntax cleanly (e.g., `node --check`) before committing.
