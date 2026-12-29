# KISSMatrix Modular Template Library

Every `.json` file in this folder is **auto-discovered at runtime** by `app/templates.py` and appears immediately under **Pages → `+ Templates`** in KISSMatrix Studio — with zero Python or HTML edits required.

## Add a New Template (Fastest Way)

1. Build and test your 3×3 page in **KISSMatrix Studio**.
2. Click **Pages → Edit → Export JSON**.
3. Drop the downloaded `<id>.json` into `templates/` and commit/push.
4. Anyone who runs `git pull` gets the new template automatically in their searchable `+ Templates` picker on next launch without overwriting their personal `config.json`.

## Template Schema

```json
{
  "id": "my_tool",
  "name": "My Tool",
  "category": "Dev",
  "description": "Short 1-line summary shown in the template picker.",
  "icon": "layers",
  "order": 70,
  "tags": ["keyword1", "keyword2"],
  "matchApps": ["MyTool.exe", "mytool"],
  "tiles": [
    {
      "id": "my_tool_t1",
      "label": "Build",
      "subtitle": "Ctrl + B",
      "iconType": "svg",
      "icon": "zap",
      "color": "#38bdf8",
      "holdToConfirm": false,
      "action": { "type": "hotkey", "keys": ["ctrl", "b"] }
    }
  ]
}
```

- `tiles`: Must contain up to 9 tiles (missing slots are filled with blank placeholders automatically).
- `color`: Strict 6-digit hex color (`#38bdf8`).
- `icon`: Any key from `web/icons.js` (e.g., `cpu`, `code`, `film`, `pen_tool`, `video`, `box`, `layers`, `zap`).
- `action.type`: `hotkey`, `media`, `launch_app`, `close_app`, `git_workflow`, `macro`, `shell`, `snippet`, `open_url`, or `switch_page`.
- Macro steps support `hotkey`, `text`, `delay`, `close_app`, and `launch_app`.
