"""Allowlist-only action execution engine for KISSMatrix.

Security guarantee: the phone can NEVER send arbitrary commands or keycodes.
This module only executes actions already stored in the laptop's local config.json,
and passes optional prompt inputs (e.g. Git commit messages) strictly as argv list items
with shell=False to eliminate command injection.
"""

from __future__ import annotations

import asyncio
import os
import platform
import shlex
import shutil
import subprocess
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app import os_hid

IS_WINDOWS = platform.system() == "Windows"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


@dataclass
class ActionResult:
    ok: bool
    message: str
    switch_page_id: str | None = None


def _run_git(repo_path: Path, args: list[str], timeout: float = 25.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        shell=False,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def _execute_git_workflow(action: dict[str, Any], prompt_value: str | None) -> ActionResult:
    repo_raw = str(action.get("repoPath") or "").strip()
    if not repo_raw:
        return ActionResult(False, "Set repository folder in Laptop Studio first")

    repo_path = Path(repo_raw).expanduser()
    if not repo_path.is_dir():
        return ActionResult(False, f"Repo folder not found: {repo_path.name}")

    if not shutil.which("git"):
        return ActionResult(False, "git is not installed or not in PATH")

    op = str(action.get("operation") or "status").strip().lower()

    if op == "status":
        r = _run_git(repo_path, ["status", "--short", "--branch"])
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip().splitlines()
            return ActionResult(False, err[0][:90] if err else "Not a git repository")
        lines = [ln for ln in r.stdout.strip().splitlines() if ln.strip()]
        branch = lines[0].replace("## ", "") if lines else "repo"
        changed = max(0, len(lines) - 1)
        if changed == 0:
            return ActionResult(True, f"{branch} · clean")
        return ActionResult(True, f"{branch} · {changed} file(s) changed")

    if op == "pull":
        r = _run_git(repo_path, ["pull", "--ff-only"])
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip().splitlines()
            return ActionResult(False, f"Pull failed: {err[-1][:80]}" if err else "Git pull failed")
        out = r.stdout.strip().splitlines()
        summary = out[-1][:80] if out else "Up to date"
        return ActionResult(True, f"Pull: {summary}")

    if op == "push":
        r = _run_git(repo_path, ["push"])
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip().splitlines()
            return ActionResult(False, f"Push failed: {err[-1][:80]}" if err else "Git push failed")
        return ActionResult(True, "Pushed to remote")

    if op == "commit_push":
        default_msg = str(action.get("defaultMessage") or "wip: quick update").strip()
        msg = (prompt_value or "").strip() or default_msg
        # Strip NUL/newlines for single-line commit safety
        msg = " ".join(msg.replace("\x00", "").splitlines()).strip()[:200] or "wip: quick update"

        add_res = _run_git(repo_path, ["add", "-A"])
        if add_res.returncode != 0:
            err = (add_res.stderr or add_res.stdout).strip().splitlines()
            return ActionResult(False, f"git add failed: {err[-1][:80]}" if err else "git add failed")

        diff_res = _run_git(repo_path, ["diff", "--cached", "--quiet"])
        committed = False
        if diff_res.returncode == 1:
            # Staged changes exist -> commit with literal argv (zero shell injection)
            c_res = _run_git(repo_path, ["commit", "-m", msg])
            if c_res.returncode != 0:
                err = (c_res.stderr or c_res.stdout).strip().splitlines()
                return ActionResult(False, f"Commit failed: {err[-1][:80]}" if err else "Commit failed")
            committed = True
        elif diff_res.returncode != 0:
            return ActionResult(False, "Unable to inspect git diff")

        p_res = _run_git(repo_path, ["push"])
        if p_res.returncode != 0:
            err = (p_res.stderr or p_res.stdout).strip().splitlines()
            prefix = "Committed, push failed" if committed else "Push failed"
            return ActionResult(False, f"{prefix}: {err[-1][:70]}" if err else prefix)

        if committed:
            return ActionResult(True, f"Committed & pushed: {msg[:42]}")
        return ActionResult(True, "Working tree clean · pushed")

    return ActionResult(False, f"Unsupported git operation: {op}")


def _resolve_cross_platform_alias(target: str) -> str | None:
    """Resolve OS-agnostic launch aliases ('terminal', 'camera') to native system apps."""
    key = target.strip().lower()
    sys_name = platform.system()
    if key == "terminal":
        if sys_name == "Windows":
            return "wt" if shutil.which("wt") else "powershell.exe"
        if sys_name == "Darwin":
            return "Terminal"
        for cand in ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "kitty", "alacritty", "xterm"):
            if shutil.which(cand):
                return cand
        return None
    if key == "camera":
        if sys_name == "Windows":
            return "microsoft.windows.camera:"
        if sys_name == "Darwin":
            return "Photo Booth"
        for cand in ("snapshot", "cheese", "kamoso", "guvcview"):
            if shutil.which(cand):
                return cand
        return None
    if key == "kicad":
        if shutil.which("kicad"):
            return "kicad"
        if sys_name == "Windows":
            # Scan standard KiCad Windows install dirs (newest version first)
            pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "KiCad"
            if pf.is_dir():
                for ver_dir in sorted(pf.iterdir(), reverse=True):
                    exe = ver_dir / "bin" / "kicad.exe"
                    if exe.is_file():
                        return str(exe)
            return "kicad"
        if sys_name == "Darwin":
            return "KiCad"
        return "kicad"
    return target


def _execute_launch_app(action: dict[str, Any]) -> ActionResult:
    raw_target = str(action.get("target") or "").strip()
    if not raw_target:
        return ActionResult(False, "No app target configured")

    target = _resolve_cross_platform_alias(raw_target)
    if not target:
        return ActionResult(False, f"No {raw_target} app found on this OS")

    raw_args = action.get("args")
    if isinstance(raw_args, str):
        args = shlex.split(raw_args, posix=not IS_WINDOWS) if raw_args.strip() else []
    elif isinstance(raw_args, list):
        args = [str(a) for a in raw_args if str(a).strip()]
    else:
        args = []

    cwd_raw = str(action.get("cwd") or "").strip()
    cwd = str(Path(cwd_raw).expanduser()) if cwd_raw and Path(cwd_raw).expanduser().is_dir() else None

    if IS_WINDOWS and target.endswith(":") and not args:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return ActionResult(True, f"Opened {raw_target}")
        except OSError as exc:
            return ActionResult(False, f"Could not open '{raw_target}': {exc.strerror or exc}")

    resolved = shutil.which(target) or (target if Path(target).exists() else None)

    if resolved:
        lower = resolved.lower()
        # Windows .cmd/.bat shims (like VS Code's code.cmd) run cleanly with CREATE_NO_WINDOW
        if IS_WINDOWS and lower.endswith((".cmd", ".bat")):
            subprocess.Popen(
                ["cmd.exe", "/c", resolved, *args],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        else:
            subprocess.Popen(
                [resolved, *args],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0,
            )
        return ActionResult(True, f"Launched {Path(target).name}")

    # Fallback: Windows registered app / Start Menu shell alias (e.g., chrome, msedge, calc, wt)
    if IS_WINDOWS and not args:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return ActionResult(True, f"Launched {target}")
        except OSError as exc:
            return ActionResult(False, f"Could not launch '{target}': {exc.strerror or exc}")

    if platform.system() == "Darwin":
        subprocess.Popen(["open", "-a", target, *args])
        return ActionResult(True, f"Launched {target}")

    return ActionResult(False, f"App not found: {target}")


def _execute_shell(action: dict[str, Any]) -> ActionResult:
    program = str(action.get("program") or "").strip()
    raw_args = action.get("args")
    if isinstance(raw_args, str):
        args = shlex.split(raw_args, posix=not IS_WINDOWS) if raw_args.strip() else []
    elif isinstance(raw_args, list):
        args = [str(a) for a in raw_args]
    else:
        args = []

    if not program:
        return ActionResult(False, "No command program configured")

    resolved = shutil.which(program) or (program if Path(program).exists() else None)
    if not resolved:
        return ActionResult(False, f"Executable not found: {program}")

    cwd_raw = str(action.get("cwd") or "").strip()
    cwd = str(Path(cwd_raw).expanduser()) if cwd_raw and Path(cwd_raw).expanduser().is_dir() else None

    cmd = [resolved, *args]
    if IS_WINDOWS and resolved.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd.exe", "/c", resolved, *args]

    r = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        shell=False,
        timeout=20.0,
        creationflags=CREATE_NO_WINDOW,
    )
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip().splitlines()
        return ActionResult(False, f"Exit {r.returncode}: {err[-1][:80]}" if err else f"Exited with code {r.returncode}")
    out = r.stdout.strip().splitlines()
    return ActionResult(True, out[-1][:80] if out else f"Ran {Path(program).name}")


def _execute_sync(tile: dict[str, Any], prompt_value: str | None, dry_run: bool) -> ActionResult:
    action = tile.get("action") or {}
    atype = str(action.get("type") or "hotkey")
    label = tile.get("label") or atype

    if atype == "switch_page":
        target_page = str(action.get("targetPageId") or "").strip()
        if not target_page:
            return ActionResult(False, "No target page configured")
        return ActionResult(True, f"Switched page", switch_page_id=target_page)

    if dry_run:
        return ActionResult(True, f"[dry-run] {label} ({atype})")

    try:
        if atype == "hotkey":
            keys = action.get("keys") or []
            os_hid.send_hotkey(keys)
            combo = "+".join(k.upper() if len(k) == 1 else k.title() for k in keys)
            return ActionResult(True, f"{label} ({combo})")

        if atype == "macro":
            steps = action.get("steps") or []
            if not steps:
                return ActionResult(False, "Macro has no steps")
            for step in steps:
                kind = str(step.get("kind") or "hotkey")
                if kind == "hotkey":
                    os_hid.send_hotkey(step.get("keys") or [])
                elif kind == "text":
                    os_hid.type_text(str(step.get("text") or ""), bool(step.get("pressEnter", False)))
                elif kind == "delay":
                    ms = max(0, min(5000, int(step.get("ms", 100))))
                    time.sleep(ms / 1000.0)
                elif kind == "close_app":
                    mode = str(step.get("mode") or "process")
                    pname = str(step.get("processName") or "").strip()
                    if mode == "process" and pname:
                        os_hid.close_process_windows(pname)
                    else:
                        os_hid.close_active_window()
                elif kind == "launch_app":
                    res = _execute_launch_app(step)
                    if not res.ok:
                        return res
            return ActionResult(True, f"{label} ({len(steps)} steps)")

        if atype == "media":
            cmd = str(action.get("command") or "play_pause")
            msg = os_hid.send_media(cmd)
            return ActionResult(True, msg)

        if atype == "launch_app":
            return _execute_launch_app(action)

        if atype == "close_app":
            mode = str(action.get("mode") or "active")
            if mode == "process":
                pname = str(action.get("processName") or "").strip()
                return ActionResult(True, os_hid.close_process_windows(pname))
            return ActionResult(True, os_hid.close_active_window())

        if atype == "git_workflow":
            return _execute_git_workflow(action, prompt_value)

        if atype == "shell":
            return _execute_shell(action)

        if atype == "snippet":
            text = str(action.get("text") or "")
            if not text:
                return ActionResult(False, "Snippet text is empty")
            os_hid.type_text(text, bool(action.get("pressEnter", False)))
            return ActionResult(True, f"Typed: {label}")

        if atype == "open_url":
            url = str(action.get("url") or "").strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return ActionResult(False, "URL must start with http:// or https://")
            webbrowser.open(url)
            return ActionResult(True, f"Opened {parsed.netloc}")

        return ActionResult(False, f"Unsupported action type: {atype}")

    except subprocess.TimeoutExpired:
        return ActionResult(False, f"{label} timed out")
    except Exception as exc:
        return ActionResult(False, str(exc)[:110] or "Action failed")


FAST_INLINE_TYPES = {"hotkey", "media", "switch_page"}


async def execute_tile(tile: dict[str, Any], prompt_value: str | None = None, dry_run: bool = False) -> ActionResult:
    """Run fast native HID actions directly (<5 ms) and offload blocking subprocess/macro work to a thread."""
    action = tile.get("action") or {}
    atype = str(action.get("type") or "hotkey")
    if dry_run or (IS_WINDOWS and atype in FAST_INLINE_TYPES) or (IS_WINDOWS and atype == "close_app" and action.get("mode") != "process"):
        return _execute_sync(tile, prompt_value, dry_run)
    return await asyncio.to_thread(_execute_sync, tile, prompt_value, dry_run)
