"""Native OS HID injection and foreground-window watcher.

On Windows, calls user32.dll / kernel32.dll directly via Python stdlib ctypes (<1 ms, zero dependencies).
Includes clean fallback adapters for macOS (osascript) and Linux (xdotool).
"""

from __future__ import annotations

import ctypes
import platform
import shutil
import subprocess
import time
from ctypes import wintypes

IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"

# ---------------------------------------------------------------------------
# Virtual-Key Table (Windows VK codes)
# ---------------------------------------------------------------------------
VK_MAP: dict[str, int] = {
    # Modifiers
    "ctrl": 0x11,
    "control": 0x11,
    "lctrl": 0xA2,
    "rctrl": 0xA3,
    "shift": 0x10,
    "lshift": 0xA0,
    "rshift": 0xA1,
    "alt": 0x12,
    "lalt": 0xA4,
    "ralt": 0xA5,
    "win": 0x5B,
    "meta": 0x5B,
    "cmd": 0x5B,
    "super": 0x5B,
    # Control & Editing
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    # OEM punctuation
    ";": 0xBA,
    "semicolon": 0xBA,
    "=": 0xBB,
    "equal": 0xBB,
    "plus": 0xBB,
    ",": 0xBC,
    "comma": 0xBC,
    "-": 0xBD,
    "minus": 0xBD,
    ".": 0xBE,
    "period": 0xBE,
    "/": 0xBF,
    "slash": 0xBF,
    "`": 0xC0,
    "backquote": 0xC0,
    "tilde": 0xC0,
    "[": 0xDB,
    "bracketleft": 0xDB,
    "\\": 0xDC,
    "backslash": 0xDC,
    "]": 0xDD,
    "bracketright": 0xDD,
    "'": 0xDE,
    "quote": 0xDE,
    # Media & Browser keys
    "vol_mute": 0xAD,
    "mute": 0xAD,
    "vol_down": 0xAE,
    "vol_up": 0xAF,
    "media_next": 0xB0,
    "media_prev": 0xB1,
    "media_stop": 0xB2,
    "media_play_pause": 0xB3,
}

# Add A-Z, 0-9, F1-F24
for _ch in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_ch] = ord(_ch.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)
for _n in range(1, 25):
    VK_MAP[f"f{_n}"] = 0x6F + _n

EXTENDED_VKS: set[int] = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # Nav & arrows
    0x2C, 0x2D, 0x2E,  # PrtSc, Ins, Del
    0x5B, 0x5C,  # Win keys
    0xA3, 0xA5,  # RCtrl, RAlt
    0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3,  # Media keys
}


if IS_WINDOWS:
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    INPUT_KEYBOARD = 1
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    WM_CLOSE = 0x0010
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("_u",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("_u", _INPUT_UNION),
        ]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    _user32.SendInput.restype = wintypes.UINT

    _user32.GetForegroundWindow.argtypes = ()
    _user32.GetForegroundWindow.restype = wintypes.HWND

    _user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    _user32.GetWindowTextLengthW.restype = ctypes.c_int

    _user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetWindowTextW.restype = ctypes.c_int

    _user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    _user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _user32.PostMessageW.restype = wintypes.BOOL

    _user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    _user32.IsWindowVisible.restype = wintypes.BOOL

    _user32.LockWorkStation.argtypes = ()
    _user32.LockWorkStation.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    _ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _send_inputs(items: list[INPUT]) -> int:
        if not items:
            return 0
        arr = (INPUT * len(items))(*items)
        return int(_user32.SendInput(len(items), arr, ctypes.sizeof(INPUT)))

    def _vk_input(vk: int, key_up: bool = False) -> INPUT:
        flags = KEYEVENTF_KEYUP if key_up else 0
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))

    def _unicode_inputs(char: str) -> list[INPUT]:
        if char == "\n":
            return [_vk_input(0x0D, False), _vk_input(0x0D, True)]
        if char == "\t":
            return [_vk_input(0x09, False), _vk_input(0x09, True)]
        encoded = char.encode("utf-16-le")
        out: list[INPUT] = []
        for i in range(0, len(encoded), 2):
            code_unit = int.from_bytes(encoded[i : i + 2], "little")
            out.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    ki=KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0),
                )
            )
            out.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    ki=KEYBDINPUT(
                        wVk=0,
                        wScan=code_unit,
                        dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                        time=0,
                        dwExtraInfo=0,
                    ),
                )
            )
        return out

    _last_fg_hwnd: int = 0
    _last_fg_app: tuple[str, str] = ("", "")

    def _get_foreground_hwnd() -> int:
        return int(_user32.GetForegroundWindow() or 0)
    def _process_name_from_pid(pid: int) -> str:
        if pid <= 0:
            return ""
        handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buf_len = wintypes.DWORD(512)
            buf = ctypes.create_unicode_buffer(512)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                full_path = buf.value
                return full_path.rsplit("\\", 1)[-1]
            return ""
        finally:
            _kernel32.CloseHandle(handle)


def normalize_key_name(key: str) -> str:
    k = key.strip().lower()
    aliases = {
        " ": "space",
        "arrowup": "up",
        "arrowdown": "down",
        "arrowleft": "left",
        "arrowright": "right",
        "os": "win",
        "command": "win",
        "option": "alt",
    }
    return aliases.get(k, k)


def send_hotkey(keys: list[str]) -> None:
    """Inject a simultaneous key combination via native OS HID."""
    cleaned = [normalize_key_name(k) for k in keys if str(k).strip()]
    if not cleaned:
        raise ValueError("No keys configured for hotkey.")

    if IS_WINDOWS:
        vks: list[int] = []
        for k in cleaned:
            vk = VK_MAP.get(k)
            if vk is None:
                raise ValueError(f"Unsupported key: '{k}'")
            vks.append(vk)
        down_events = [_vk_input(vk, False) for vk in vks]
        up_events = [_vk_input(vk, True) for vk in reversed(vks)]
        _send_inputs(down_events)
        time.sleep(0.004)
        _send_inputs(up_events)
        return

    if IS_MACOS:
        mod_map = {"ctrl": "control down", "shift": "shift down", "alt": "option down", "win": "command down", "cmd": "command down"}
        mods = [mod_map[k] for k in cleaned[:-1] if k in mod_map]
        main_key = cleaned[-1]
        using_clause = f" using {{{', '.join(mods)}}}" if mods else ""
        key_codes = {
            "enter": 36, "return": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53,
            "escape": 53, "left": 123, "right": 124, "down": 125, "up": 126, "delete": 117,
        }
        if main_key in key_codes:
            script = f'tell application "System Events" to key code {key_codes[main_key]}{using_clause}'
        else:
            safe_k = main_key.replace("\\", "\\\\").replace('"', '\\"')
            script = f'tell application "System Events" to keystroke "{safe_k}"{using_clause}'
        subprocess.run(["osascript", "-e", script], check=True, timeout=5)
        return

    if shutil.which("xdotool"):
        xd_map = {
            "ctrl": "ctrl", "shift": "shift", "alt": "alt", "win": "super",
            "enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
            "backspace": "BackSpace", "delete": "Delete", "space": "space", "tab": "Tab",
            "up": "Up", "down": "Down", "left": "Left", "right": "Right",
            "vol_up": "XF86AudioRaiseVolume", "vol_down": "XF86AudioLowerVolume",
            "vol_mute": "XF86AudioMute", "media_play_pause": "XF86AudioPlay",
            "media_next": "XF86AudioNext", "media_prev": "XF86AudioPrev", "media_stop": "XF86AudioStop",
        }
        combo = "+".join(xd_map.get(k, k) for k in cleaned)
        subprocess.run(["xdotool", "key", "--clearmodifiers", combo], check=True, timeout=5)
        return

    raise RuntimeError("No supported HID backend found on this OS.")


def type_text(text: str, press_enter: bool = False) -> None:
    """Type arbitrary Unicode text into the currently focused window."""
    if not text and not press_enter:
        return

    if IS_WINDOWS:
        events: list[INPUT] = []
        for ch in text:
            events.extend(_unicode_inputs(ch))
        if press_enter:
            events.append(_vk_input(0x0D, False))
            events.append(_vk_input(0x0D, True))
        # Send in chunks to avoid OS input buffer overflow on long snippets
        chunk_size = 128
        for i in range(0, len(events), chunk_size):
            _send_inputs(events[i : i + chunk_size])
            if i + chunk_size < len(events):
                time.sleep(0.002)
        return

    if IS_MACOS:
        safe = text.replace("\\", "\\\\").replace('"', '\\"')
        script = f'tell application "System Events" to keystroke "{safe}"'
        subprocess.run(["osascript", "-e", script], check=True, timeout=5)
        if press_enter:
            subprocess.run(["osascript", "-e", 'tell application "System Events" to key code 36'], check=True, timeout=5)
        return

    if shutil.which("xdotool"):
        subprocess.run(["xdotool", "type", "--delay", "2", "--", text], check=True, timeout=10)
        if press_enter:
            subprocess.run(["xdotool", "key", "Return"], check=True, timeout=5)
        return

    raise RuntimeError("No supported text-typing backend found on this OS.")


def send_media(command: str) -> str:
    """Execute a media or system hardware command."""
    cmd = command.strip().lower()
    if cmd == "lock":
        if IS_WINDOWS:
            if not _user32.LockWorkStation():
                raise RuntimeError("Windows LockWorkStation failed.")
            return "PC locked"
        if IS_MACOS:
            subprocess.run(["pmset", "displaysleepnow"], check=True, timeout=5)
            return "Display slept"
        if shutil.which("loginctl"):
            subprocess.run(["loginctl", "lock-session"], check=True, timeout=5)
            return "Session locked"
        raise RuntimeError("Lock screen unsupported on this OS.")

    if cmd == "screenshot":
        if IS_WINDOWS:
            send_hotkey(["win", "shift", "s"])
            return "Screenshot overlay opened"
        if IS_MACOS:
            send_hotkey(["cmd", "shift", "4"])
            return "Screenshot tool opened"
        send_hotkey(["printscreen"])
        return "Screenshot triggered"

    vk_lookup = {
        "vol_up": ("vol_up", "Volume +"),
        "vol_down": ("vol_down", "Volume −"),
        "mute": ("vol_mute", "Audio muted / unmuted"),
        "play_pause": ("media_play_pause", "Play / Pause"),
        "next": ("media_next", "Next track"),
        "prev": ("media_prev", "Previous track"),
        "stop": ("media_stop", "Stopped"),
    }
    if cmd not in vk_lookup:
        raise ValueError(f"Unknown media command: '{command}'")

    if IS_MACOS:
        mac_audio = {
            "vol_up": "set volume output volume ((output volume of (get volume settings)) + 6)",
            "vol_down": "set volume output volume ((output volume of (get volume settings)) - 6)",
            "mute": "set volume output muted (not (output muted of (get volume settings)))",
        }
        if cmd in mac_audio:
            subprocess.run(["osascript", "-e", mac_audio[cmd]], check=True, timeout=5)
            return vk_lookup[cmd][1]

    key_name, label = vk_lookup[cmd]
    send_hotkey([key_name])
    return label


def close_active_window() -> str:
    """Gracefully close the currently focused window."""
    if IS_WINDOWS:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            raise RuntimeError("No active foreground window found.")
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = _process_name_from_pid(pid.value) or "active window"
        _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return f"Closed {proc}"

    if IS_MACOS:
        send_hotkey(["cmd", "q"])
        return "Sent Cmd+Q"

    send_hotkey(["alt", "f4"])
    return "Sent Alt+F4"


def close_process_windows(process_name: str) -> str:
    """Gracefully send WM_CLOSE to all visible windows matching a process name."""
    target = process_name.strip().lower()
    if not target:
        return close_active_window()
    target_stem = target[:-4] if target.endswith(".exe") else target

    if IS_WINDOWS:
        closed = 0

        def _cb(hwnd: int, _lparam: int) -> bool:
            nonlocal closed
            if not _user32.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pname = _process_name_from_pid(pid.value).lower()
            pstem = pname[:-4] if pname.endswith(".exe") else pname
            if pname and (pname == target or pstem == target_stem):
                _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                closed += 1
            return True

        _user32.EnumWindows(_ENUM_PROC(_cb), 0)
        if closed == 0:
            return f"No open '{process_name}' windows found"
        return f"Sent close to {closed} {process_name} window(s)"

    if IS_MACOS:
        safe = process_name.replace('"', "")
        subprocess.run(["osascript", "-e", f'tell application "{safe}" to quit'], check=True, timeout=5)
        return f"Quit {process_name}"

    raise RuntimeError("Targeted process close is only implemented on Windows/macOS.")


def get_foreground_app() -> tuple[str, str]:
    """Return (process_name, window_title) of the currently focused laptop app.

    Caches the last HWND on Windows so unchanged windows cost only a ~5 us GetForegroundWindow call
    with zero OpenProcess handle churn.
    """
    if IS_WINDOWS:
        global _last_fg_hwnd, _last_fg_app
        hwnd = _get_foreground_hwnd()
        if not hwnd:
            return "", ""
        if hwnd == _last_fg_hwnd and _last_fg_app[0]:
            return _last_fg_app
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = _process_name_from_pid(pid.value)
        length = _user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
        _last_fg_hwnd = hwnd
        _last_fg_app = (proc_name, title)
        return _last_fg_app

    if IS_MACOS:
        try:
            r = subprocess.run(
                ["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            return r.stdout.strip(), ""
        except Exception:
            return "", ""

    if shutil.which("xdotool"):
        try:
            pid_r = subprocess.run(["xdotool", "getwindowfocus", "getwindowpid"], capture_output=True, text=True, timeout=1.0)
            pid = pid_r.stdout.strip()
            if pid.isdigit():
                from pathlib import Path
                comm = Path(f"/proc/{pid}/comm")
                if comm.is_file():
                    return comm.read_text(encoding="utf-8", errors="ignore").strip(), ""
        except Exception:
            pass

    return "", ""
