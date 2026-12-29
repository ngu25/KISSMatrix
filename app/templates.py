"""Modular template library auto-discovered from templates/*.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import _blank_tile, validate_tile


def load_template_file(path: Path) -> dict[str, Any]:
    """Load, validate, and normalize a single modular template JSON file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Template '{path.name}' must be a JSON object.")

    tpl_id = str(raw.get("id") or path.stem).strip()[:48]
    name = str(raw.get("name") or tpl_id.replace("_", " ").title()).strip()[:40]
    category = str(raw.get("category") or "General").strip()[:32]
    description = str(raw.get("description") or "").strip()[:160]
    icon = str(raw.get("icon") or "layers").strip()[:48]
    order = int(raw.get("order", 100))

    tags_raw = raw.get("tags") if isinstance(raw.get("tags"), list) else []
    tags = [str(t).strip()[:32] for t in tags_raw if str(t).strip()][:10]

    match_raw = raw.get("matchApps") if isinstance(raw.get("matchApps"), list) else []
    match_apps = [str(m).strip()[:80] for m in match_raw if str(m).strip()]

    tiles_raw = raw.get("tiles") if isinstance(raw.get("tiles"), list) else []
    seen_ids: set[str] = set()
    tiles: list[dict[str, Any]] = []
    for idx in range(9):
        item = tiles_raw[idx] if idx < len(tiles_raw) and isinstance(tiles_raw[idx], dict) else _blank_tile(idx)
        tiles.append(validate_tile(item, tpl_id, idx, seen_ids))

    return {
        "id": tpl_id,
        "name": name,
        "category": category,
        "description": description,
        "icon": icon,
        "order": order,
        "tags": tags,
        "matchApps": match_apps,
        "tiles": tiles,
    }


class TemplateLibrary:
    """Auto-discovers and caches modular templates from templates/*.json."""

    def __init__(self, templates_dir: Path) -> None:
        self.templates_dir = templates_dir
        self._cache_sig: tuple[tuple[str, float], ...] | None = None
        self._cache_items: list[dict[str, Any]] = []

    def _dir_signature(self) -> tuple[tuple[str, float], ...]:
        if not self.templates_dir.is_dir():
            return ()
        return tuple(
            sorted(
                (p.name, p.stat().st_mtime)
                for p in self.templates_dir.glob("*.json")
                if p.is_file()
            )
        )

    def list_templates(self) -> list[dict[str, Any]]:
        """Return all valid templates sorted by (order, name). Automatically reloads when files change."""
        sig = self._dir_signature()
        if sig == self._cache_sig:
            return self._cache_items

        loaded: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        if self.templates_dir.is_dir():
            for path in sorted(self.templates_dir.glob("*.json")):
                try:
                    tpl = load_template_file(path)
                except Exception:
                    continue
                if tpl["id"] in seen_ids:
                    continue
                seen_ids.add(tpl["id"])
                loaded.append(tpl)

        loaded.sort(key=lambda t: (t.get("order", 100), t.get("name", "").lower()))
        self._cache_sig = sig
        self._cache_items = loaded
        return loaded
