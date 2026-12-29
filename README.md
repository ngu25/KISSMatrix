# KISSMatrix

**Turn any smartphone into a fast, wireless 3×3 tactile macro keypad for your computer.**
*KISS = **K**eep **I**t **S**uper **S**imple — zero phone app install, zero `.exe` build, 1-click launch.*

🌐 **Product Site & Interactive Preview:** https://ngu25.github.io/KISSMatrix/

```text
Phone Browser (PWA)  <── Local Wi-Fi WebSocket (<5 ms) ──>  KISSMatrix Python Server (Laptop)
  • 3×3 tactile grid                                           • Native Win32 HID (SendInput)
  • Swipeable pages + Page Lock                                • Launch & close apps, media, hotkeys
  • Haptics, Wake Lock & Hold-to-Confirm                       • Safe Git workflows (Status/Pull/Push)
  • Quick-prompt sheet (commit messages)                       • Localhost-only Web Editor (/studio)
```

---

## Quick Start (30 Seconds)

**Requirements:** Windows, macOS, or Linux computer *(auto-bootstraps isolated Python 3.12 via `uv` if Python 3.10+ isn't installed)* and any phone browser on the same Wi-Fi.

### 1. Clone & One-Shot Launch
```powershell
git clone https://github.com/ngu25/KISSMatrix.git
cd KISSMatrix
.\start.bat          # Windows (auto-sets up isolated .venv on first run)
# ./start.sh         # macOS / Linux
```

On first run, `start.bat` / `start.sh` automatically creates a self-contained `.venv` with just **2 lightweight packages** (`aiohttp`, `segno`) and launches immediately — nothing installed globally and no `.exe` built.

### 2. Platform Notes & Pairing
- **Windows:** Allow **Private networks** if Windows Firewall prompts on first run.
- **macOS:** Grant Terminal/Python **Accessibility** permission in *System Settings → Privacy & Security* for keystrokes.
- **Linux:** Install `xdotool` for X11 hotkeys/media keys.

**KISSMatrix Studio** opens at `http://127.0.0.1:8765/studio`, displaying a scannable **QR code** right below **Pages** in the **Pair Phone** card.

### 3. Scan & Tap (Android & iOS)
1. Scan the QR code with your phone camera (on iOS, tap **Allow** if asked for Local Network access).
2. *(Recommended)* Tap **Add to Home Screen** (Chrome `⋮` on Android, or Share → *Add to Home Screen* in Safari on iOS) for a fullscreen, address-bar-free keypad. *(On iOS, paste the token once using Studio's **Copy Token** button on first PWA launch.)*

> **Updating later:** Just `git pull` and run `start.bat` — no recompiling or reinstalling.

---

## What You Can Customize in Studio (`/studio`)

- **Drag & Drop 3×3 Grid:** Click any key to edit, drag keys onto each other to swap, and press `Ctrl+S` to push changes live to your phone.
- **Icons & LED Accent Colors:** Pick from 40+ built-in SVG icons, Emojis, or upload custom PNG/WebP/JPEG images (auto-resized to `128×128`).
- **10 Action Types:**
  - **Keyboard Hotkeys** (with interactive **Record Shortcut** button) & **Multi-Step Macros**
  - **Media & System:** Volume ±, Mute, Play/Pause, Next/Prev, Screenshot, Lock PC
  - **Launch App** (`code`, `wt`, `chrome`, `slack`, or any `.exe`) & **Close App** (graceful `WM_CLOSE` on active window or target process)
  - **Git Workflows:** `status`, `pull`, `push`, and `commit_push` (with optional phone quick-prompt for commit messages + live `✓`/`✗` toast)
  - **Shell Commands**, **Text Snippets**, **Open URL**, and **Switch Page**
- **Manual Swipe, Quick Page Jump & Page Lock:** Swipe manually between pages on your phone, tap the page name at the bottom for a 1-tap **Jump to Page** sheet, or tap the **Lock** icon to pin the current page. You can also opt in to App-Aware Auto-Switch from Studio's Global Preferences.
- **Modular Template Library (`+ Templates`):** Click **`+ Templates`** in Studio to search and add ready-made 3×3 layouts for **KiCad EDA**, **VS Code**, **Video Editing** (DaVinci/Premiere), **Figma**, **Meetings**, and **3D CAD** — or click **Pages → Edit → Export JSON** to save any custom page into [`templates/`](templates/README.md) (auto-discovered on next launch with zero code changes).
- **3 Starter Pages Included:** *General*, *Dev & Git*, and *Media & Web* (auto-created in `config.json` on first launch).

---

## Security & Privacy Built In

KISSMatrix controls your keyboard, apps, and Git repos, so it is hardened by default:

- **100% Local & Private:** Layouts and tokens stay strictly on your laptop — zero cloud accounts, zero telemetry.
- **Localhost-Only Web Editor:** `/studio`, `/ws/studio`, and `/api/admin/*` verify raw TCP loopback peer IP (`127.0.0.1` / `::1`) plus `Host`, `Origin`, `Sec-Fetch-Site`, CSP (`frame-ancestors 'none'`), and custom CSRF headers to block LAN access, DNS rebinding, CSRF, and WebSocket hijacking.
- **Allowlist-Only Execution & Zero Shell Injection:** Phones can only trigger pre-configured tile IDs (never raw commands or paths). Git workflows run via `shell=False` literal OS argv (`["git", "commit", "-m", msg]`).
- **First-Frame WebSocket Auth & Anti-DoS:** A 192-bit CSPRNG token is sent in the first WS frame (never in `/ws` URLs), verified in constant time, and paired with connection caps (`max 8`), failed-auth IP lockouts (`429`), and tap rate limiting (`15/s`).
- **Safety Guards:** Optional 0.55 s Hold-to-Confirm ring on destructive tiles, strict `#hex` colors, and raster-only (`png`/`webp`/`jpeg`) custom icons.
- **Public / Office Wi-Fi:** Local LAN WebSockets use plaintext `ws://` (ideal on trusted home Wi-Fi); on untrusted Wi-Fi, select your **Tailscale** interface (WireGuard-encrypted) or use **Android USB `adb reverse`** (`127.0.0.1`).

---

## FAQ & Common Issues

<details>
<summary><strong>Phone scans the QR code, but nothing loads / page times out</strong></summary>

1. **Same Wi-Fi band / AP isolation:** Some home and office routers isolate 2.4 GHz from 5 GHz clients or block device-to-device traffic. Connect both devices to the same Wi-Fi band, or switch Studio's **Network Interface** dropdown to your **Tailscale** IP or phone hotspot.
2. **Wrong network adapter selected:** If you run WSL, Docker, or a VPN, pick your actual Wi-Fi IP in Studio's **Pair Phone → Network Interface** dropdown — the QR updates live.
3. **Windows Firewall:** Allow Python on **Private** (or **Public**, if your Wi-Fi is marked Public) networks when prompted, or run in an elevated PowerShell:
   ```powershell
   New-NetFirewallRule -DisplayName "KISSMatrix" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow
   ```
4. **Android USB zero-Wi-Fi fallback:**
   ```powershell
   adb reverse tcp:8765 tcp:8765
   ```
   Then select `USB adb reverse (127.0.0.1)` in Studio and open the URL on your phone.

</details>

<details>
<summary><strong>Does it work on iPhone / iPad (iOS)?</strong></summary>

Yes — QR pairing, WebSockets, hold-to-confirm, swipe + lock, and live sync all work in Safari. A few iOS notes:
- Tap **Allow** if iOS asks for *Local Network* access.
- For fullscreen mode, use **Share → Add to Home Screen** (iPhone Safari disables the in-tab fullscreen button).
- iOS separates `localStorage` between Safari and Home-Screen PWAs — on first PWA launch, click **Copy Token** in Studio and paste it once; it stays saved afterward.
- Safari/WebKit does not support `navigator.vibrate` (haptics), and Wake Lock requires HTTPS/localhost, so visual press feedback is used instead.

</details>

<details>
<summary><strong>macOS or Linux hotkeys aren't triggering</strong></summary>

- **macOS:** Grant Terminal/Python permission under **System Settings → Privacy & Security → Accessibility**, then restart `./start.sh`.
- **Linux (X11):** Install `xdotool` (e.g. `sudo apt install xdotool`). On pure Wayland sessions, `xdotool` only controls XWayland windows.

</details>

<details>
<summary><strong>The Hotkey Recorder didn't capture an OS shortcut (like <code>Win+H</code> or <code>Alt+Tab</code>)</strong></summary>

The OS intercepts system-reserved shortcuts before the browser sees them. Type the combo directly into the **Key Combination** text field in Studio instead (e.g. `win+h`, `alt+tab`, `win+shift+s`) and click **Save & Push**.

</details>

<details>
<summary><strong>How do I update KISSMatrix without losing my custom keys?</strong></summary>

Just run `git pull` and restart `start.bat` / `./start.sh`. Your local `config.json` and `auth.json` are preserved locally, so pulling updates never overwrites your custom pages or icons.

</details>

<details>
<summary><strong>Is KISSMatrix safe to use on office or public Wi-Fi?</strong></summary>

Studio (`/studio`) is locked strictly to `127.0.0.1` with CSRF/Origin/Host checks, and the phone can only trigger allowlisted tile IDs. However, local LAN WebSockets run over plaintext `ws://` — on untrusted/public Wi-Fi, use **Tailscale** (WireGuard-encrypted) or **Android USB `adb reverse`** (`127.0.0.1`), and click **Rotate Token** in Studio anytime to revoke paired devices.

</details>

<details>
<summary><strong>How do I run on a custom port or without opening the browser?</strong></summary>

```powershell
.\.venv\Scripts\python.exe kissmatrix.py --port 9000 --no-open
```

</details>

---

## License

[GNU GPL v3](LICENSE)
