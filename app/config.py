"""Configuration schema, 3-page starter deck, atomic persistence, and CSPRNG token auth."""

from __future__ import annotations

import copy
import hmac
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any

MAX_IMAGE_DATA_URI_BYTES = 512 * 1024  # 512 KB cap per custom icon image
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?$")
ALLOWED_IMAGE_PREFIXES = (
    "data:image/png;base64,",
    "data:image/webp;base64,",
    "data:image/jpeg;base64,",
)


def _tile(
    tile_id: str,
    label: str,
    subtitle: str,
    icon: str,
    color: str,
    action: dict[str, Any],
    *,
    icon_type: str = "svg",
    hold_to_confirm: bool = False,
) -> dict[str, Any]:
    return {
        "id": tile_id,
        "label": label,
        "subtitle": subtitle,
        "iconType": icon_type,
        "icon": icon,
        "color": color,
        "holdToConfirm": hold_to_confirm,
        "action": action,
    }


def default_config() -> dict[str, Any]:
    """Return the out-of-the-box 3-page starter configuration."""
    return {
        "version": 1,
        "settings": {
            "autoSwitch": False,
            "holdDurationMs": 550,
            "haptics": True,
        },
        "pages": [
            {
                "id": "general",
                "name": "General",
                "matchApps": [],
                "tiles": [
                    _tile(
                        "g1",
                        "VS Code",
                        "Launch",
                        "code",
                        "#38bdf8",
                        {"type": "launch_app", "target": "code", "args": [], "cwd": ""},
                    ),
                    _tile(
                        "g2",
                        "Terminal",
                        "Launch",
                        "terminal",
                        "#a78bfa",
                        {"type": "launch_app", "target": "terminal", "args": [], "cwd": ""},
                    ),
                    _tile(
                        "g3",
                        "Git Pull",
                        "Sync",
                        "git_pull",
                        "#34d399",
                        {
                            "type": "git_workflow",
                            "operation": "pull",
                            "repoPath": "",
                            "defaultMessage": "wip: quick update",
                            "promptMessage": False,
                        },
                    ),
                    _tile(
                        "g4",
                        "Reload",
                        "Ctrl + Shift + R",
                        "refresh",
                        "#2dd4bf",
                        {"type": "hotkey", "keys": ["ctrl", "shift", "r"]},
                    ),
                    _tile(
                        "g5",
                        "Gmail",
                        "Open Mail",
                        "mail",
                        "#f472b6",
                        {"type": "open_url", "url": "https://mail.google.com"},
                    ),
                    _tile(
                        "g6",
                        "Gemini",
                        "Ask AI",
                        "sparkles",
                        "#fb923c",
                        {"type": "open_url", "url": "https://gemini.google.com/app"},
                    ),
                    _tile(
                        "g7",
                        "Search",
                        "Google",
                        "search",
                        "#fbbf24",
                        {"type": "open_url", "url": "https://www.google.com"},
                    ),
                    _tile(
                        "g8",
                        "Camera",
                        "Open App",
                        "camera",
                        "#60a5fa",
                        {"type": "launch_app", "target": "camera", "args": [], "cwd": ""},
                    ),
                    _tile(
                        "g9",
                        "Lock PC",
                        "Hold",
                        "lock",
                        "#f87171",
                        {"type": "media", "command": "lock"},
                        hold_to_confirm=True,
                    ),
                ],
            },
            {
                "id": "dev",
                "name": "Dev & Git",
                "matchApps": ["Code.exe", "WindowsTerminal.exe", "Cursor.exe", "pwsh.exe"],
                "tiles": [
                    _tile(
                        "d1",
                        "Palette",
                        "Ctrl+Shift+P",
                        "command",
                        "#38bdf8",
                        {"type": "hotkey", "keys": ["ctrl", "shift", "p"]},
                    ),
                    _tile(
                        "d2",
                        "Quick Open",
                        "Ctrl + P",
                        "search",
                        "#60a5fa",
                        {"type": "hotkey", "keys": ["ctrl", "p"]},
                    ),
                    _tile(
                        "d3",
                        "Toggle Term",
                        "Ctrl + `",
                        "terminal",
                        "#a78bfa",
                        {"type": "hotkey", "keys": ["ctrl", "`"]},
                    ),
                    _tile(
                        "d4",
                        "Format Doc",
                        "Shift+Alt+F",
                        "sparkles",
                        "#c084fc",
                        {"type": "hotkey", "keys": ["shift", "alt", "f"]},
                    ),
                    _tile(
                        "d5",
                        "Git Status",
                        "Repo Check",
                        "git_branch",
                        "#34d399",
                        {
                            "type": "git_workflow",
                            "operation": "status",
                            "repoPath": "",
                            "defaultMessage": "wip: quick update",
                            "promptMessage": False,
                        },
                    ),
                    _tile(
                        "d6",
                        "Git Pull",
                        "Sync Latest",
                        "git_pull",
                        "#2dd4bf",
                        {
                            "type": "git_workflow",
                            "operation": "pull",
                            "repoPath": "",
                            "defaultMessage": "wip: quick update",
                            "promptMessage": False,
                        },
                    ),
                    _tile(
                        "d7",
                        "Commit & Push",
                        "Prompt + Hold",
                        "git_push",
                        "#f59e0b",
                        {
                            "type": "git_workflow",
                            "operation": "commit_push",
                            "repoPath": "",
                            "defaultMessage": "wip: quick update",
                            "promptMessage": True,
                        },
                        hold_to_confirm=True,
                    ),
                    _tile(
                        "d8",
                        "Close Tab",
                        "Ctrl + W",
                        "x_square",
                        "#fb7185",
                        {"type": "hotkey", "keys": ["ctrl", "w"]},
                    ),
                    _tile(
                        "d9",
                        "Close App",
                        "Hold",
                        "power",
                        "#ef4444",
                        {"type": "close_app", "mode": "active", "processName": ""},
                        hold_to_confirm=True,
                    ),
                ],
            },
            {
                "id": "media",
                "name": "Media & Web",
                "matchApps": ["chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"],
                "tiles": [
                    _tile(
                        "m1",
                        "Prev Track",
                        "Media",
                        "skip_back",
                        "#818cf8",
                        {"type": "media", "command": "prev"},
                    ),
                    _tile(
                        "m2",
                        "Play / Pause",
                        "Media",
                        "play_pause",
                        "#f472b6",
                        {"type": "media", "command": "play_pause"},
                    ),
                    _tile(
                        "m3",
                        "Next Track",
                        "Media",
                        "skip_forward",
                        "#818cf8",
                        {"type": "media", "command": "next"},
                    ),
                    _tile(
                        "m4",
                        "Vol −",
                        "Audio",
                        "vol_down",
                        "#fbbf24",
                        {"type": "media", "command": "vol_down"},
                    ),
                    _tile(
                        "m5",
                        "Mute",
                        "Audio",
                        "vol_mute",
                        "#f87171",
                        {"type": "media", "command": "mute"},
                    ),
                    _tile(
                        "m6",
                        "Vol +",
                        "Audio",
                        "vol_up",
                        "#fb923c",
                        {"type": "media", "command": "vol_up"},
                    ),
                    _tile(
                        "m7",
                        "New Tab",
                        "Ctrl + T",
                        "plus_square",
                        "#38bdf8",
                        {"type": "hotkey", "keys": ["ctrl", "t"]},
                    ),
                    _tile(
                        "m8",
                        "Reopen Tab",
                        "Ctrl+Shift+T",
                        "rotate_ccw",
                        "#34d399",
                        {"type": "hotkey", "keys": ["ctrl", "shift", "t"]},
                    ),
                    _tile(
                        "m9",
                        "Screenshot",
                        "Win+Shift+S",
                        "camera",
                        "#a78bfa",
                        {"type": "media", "command": "screenshot"},
                    ),
                ],
            },
        ],
    }


def _blank_tile(idx: int) -> dict[str, Any]:
    return _tile(
        f"tile_{idx}_{secrets.token_hex(2)}",
        f"Key {idx + 1}",
        "Unassigned",
        "zap",
        "#64748b",
        {"type": "hotkey", "keys": []},
    )


def validate_and_normalize_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate incoming config from Studio and ensure strict 3x3 structure."""
    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a JSON object.")

    pages_raw = raw.get("pages")
    if not isinstance(pages_raw, list) or len(pages_raw) == 0:
        raise ValueError("Configuration must include at least one page.")
    if len(pages_raw) > 20:
        raise ValueError("Maximum of 20 pages supported.")

    settings_raw = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
    settings = {
        "autoSwitch": bool(settings_raw.get("autoSwitch", False)),
        "holdDurationMs": max(250, min(2000, int(settings_raw.get("holdDurationMs", 550)))),
        "haptics": bool(settings_raw.get("haptics", True)),
    }

    seen_page_ids: set[str] = set()
    pages: list[dict[str, Any]] = []

    for p_idx, p in enumerate(pages_raw):
        if not isinstance(p, dict):
            raise ValueError(f"Page {p_idx} must be an object.")
        page_id = str(p.get("id") or f"page_{p_idx + 1}").strip()[:48]
        if not page_id or page_id in seen_page_ids:
            page_id = f"page_{p_idx + 1}_{secrets.token_hex(2)}"
        seen_page_ids.add(page_id)

        name = str(p.get("name") or f"Page {p_idx + 1}").strip()[:40]
        match_apps_raw = p.get("matchApps") if isinstance(p.get("matchApps"), list) else []
        match_apps = [str(m).strip()[:80] for m in match_apps_raw if str(m).strip()]

        tiles_raw = p.get("tiles") if isinstance(p.get("tiles"), list) else []
        tiles: list[dict[str, Any]] = []
        seen_tile_ids: set[str] = set()

        for t_idx in range(9):
            t = tiles_raw[t_idx] if t_idx < len(tiles_raw) and isinstance(tiles_raw[t_idx], dict) else _blank_tile(t_idx)
            tile_id = str(t.get("id") or f"{page_id}_t{t_idx + 1}").strip()[:48]
            if not tile_id or tile_id in seen_tile_ids:
                tile_id = f"{page_id}_t{t_idx + 1}_{secrets.token_hex(2)}"
            seen_tile_ids.add(tile_id)

            icon_type = str(t.get("iconType") or "svg")
            if icon_type not in ("svg", "emoji", "image"):
                icon_type = "svg"
            icon_val = str(t.get("icon") or "zap")
            if icon_type == "image":
                if not icon_val.startswith(ALLOWED_IMAGE_PREFIXES):
                    icon_type = "svg"
                    icon_val = "zap"
                elif len(icon_val.encode("utf-8")) > MAX_IMAGE_DATA_URI_BYTES:
                    raise ValueError(f"Custom image on tile '{tile_id}' exceeds 512 KB limit.")
            else:
                icon_val = icon_val[:64]

            raw_color = str(t.get("color") or "#38bdf8").strip()
            color = raw_color if HEX_COLOR_RE.fullmatch(raw_color) else "#38bdf8"
            action = t.get("action") if isinstance(t.get("action"), dict) else {"type": "hotkey", "keys": []}
            action_type = str(action.get("type") or "hotkey")
            allowed_types = {
                "hotkey",
                "macro",
                "media",
                "launch_app",
                "close_app",
                "git_workflow",
                "shell",
                "snippet",
                "open_url",
                "switch_page",
            }
            if action_type not in allowed_types:
                raise ValueError(f"Unsupported action type '{action_type}' on tile '{tile_id}'.")

            tiles.append(
                {
                    "id": tile_id,
                    "label": str(t.get("label") or "").strip()[:32],
                    "subtitle": str(t.get("subtitle") or "").strip()[:32],
                    "iconType": icon_type,
                    "icon": icon_val,
                    "color": color,
                    "holdToConfirm": bool(t.get("holdToConfirm", False)),
                    "action": copy.deepcopy(action),
                }
            )

        pages.append(
            {
                "id": page_id,
                "name": name,
                "matchApps": match_apps,
                "tiles": tiles,
            }
        )

    return {"version": 1, "settings": settings, "pages": pages}


def sanitize_config_for_pad(config: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive laptop paths/commands; send only UI & UX metadata to phone."""
    pad_pages = []
    for page in config.get("pages", []):
        pad_tiles = []
        for tile in page.get("tiles", []):
            action = tile.get("action", {})
            atype = action.get("type", "hotkey")
            requires_prompt = False
            prompt_title = ""
            prompt_placeholder = ""
            default_prompt = ""
            prompt_presets: list[str] = []

            if atype == "git_workflow" and action.get("operation") == "commit_push" and action.get("promptMessage", True):
                requires_prompt = True
                prompt_title = f"{tile.get('label') or 'Git Commit & Push'}"
                prompt_placeholder = "Commit message..."
                default_prompt = str(action.get("defaultMessage") or "wip: quick update")
                prompt_presets = [
                    default_prompt,
                    "feat: update",
                    "fix: quick fix",
                    "chore: checkpoint",
                ]
                # Deduplicate presets while preserving order
                prompt_presets = list(dict.fromkeys([p for p in prompt_presets if p]))

            pad_tiles.append(
                {
                    "id": tile["id"],
                    "label": tile.get("label", ""),
                    "subtitle": tile.get("subtitle", ""),
                    "iconType": tile.get("iconType", "svg"),
                    "icon": tile.get("icon", "zap"),
                    "color": tile.get("color", "#38bdf8"),
                    "holdToConfirm": bool(tile.get("holdToConfirm", False)),
                    "actionType": atype,
                    "requiresPrompt": requires_prompt,
                    "promptTitle": prompt_title,
                    "promptPlaceholder": prompt_placeholder,
                    "defaultPrompt": default_prompt,
                    "promptPresets": prompt_presets,
                }
            )
        pad_pages.append(
            {
                "id": page["id"],
                "name": page["name"],
                "matchApps": page.get("matchApps", []),
                "tiles": pad_tiles,
            }
        )

    return {
        "version": config.get("version", 1),
        "settings": copy.deepcopy(config.get("settings", {})),
        "pages": pad_pages,
    }


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    tmp_path.write_text(payload + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


class ConfigStore:
    """Manages loading, validating, and atomically saving config.json."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, Any] = self._load_or_create()

    def _load_or_create(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                return validate_and_normalize_config(raw)
            except Exception:
                # Preserve broken file as backup before regenerating defaults
                backup = self.path.with_suffix(".json.bak")
                try:
                    os.replace(self.path, backup)
                except OSError:
                    pass
        cfg = default_config()
        _atomic_write_json(self.path, cfg)
        return cfg

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    def update(self, raw: dict[str, Any]) -> dict[str, Any]:
        normalized = validate_and_normalize_config(raw)
        _atomic_write_json(self.path, normalized)
        self._data = normalized
        return self._data

    def find_tile(self, page_id: str, tile_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        for page in self._data.get("pages", []):
            if page.get("id") == page_id:
                for tile in page.get("tiles", []):
                    if tile.get("id") == tile_id:
                        return page, tile
        return None

    def match_page_for_process(self, process_name: str) -> str | None:
        if not process_name:
            return None
        needle = process_name.strip().lower()
        needle_stem = needle[:-4] if needle.endswith(".exe") else needle
        for page in self._data.get("pages", []):
            for rule in page.get("matchApps", []):
                r = rule.strip().lower()
                r_stem = r[:-4] if r.endswith(".exe") else r
                if r and (r == needle or r_stem == needle_stem):
                    return page["id"]
        return None


class AuthStore:
    """Manages persistent CSPRNG pairing token stored in auth.json."""

    def __init__(self, path: Path):
        self.path = path
        self._token: str = self._load_or_create()

    def _load_or_create(self) -> str:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                tok = str(raw.get("token") or "").strip()
                if len(tok) >= 16:
                    return tok
            except Exception:
                pass
        return self.rotate()

    @property
    def token(self) -> str:
        return self._token

    def verify(self, candidate: str | None) -> bool:
        if not candidate:
            return False
        return hmac.compare_digest(candidate.strip(), self._token)

    def rotate(self) -> str:
        self._token = secrets.token_urlsafe(24)
        _atomic_write_json(self.path, {"token": self._token})
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return self._token
