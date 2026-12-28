"""KISSMatrix CLI launcher.

Starts the local HTTP + WebSocket server, prints a scannable pairing QR code,
and opens the localhost-only Config Studio in your default laptop browser.
"""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from app import __version__, net
from app.server import KISSMatrixServer


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="kissmatrix",
        description="KISSMatrix — Wireless 3x3 tactile phone keypad for your laptop.",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0 for LAN access)")
    parser.add_argument("--port", type=int, default=8765, help="Server TCP port (default: 8765)")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open Laptop Studio in browser")
    parser.add_argument("--dry-run", action="store_true", help="Log actions without injecting real OS HID input")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Directory for config.json and auth.json (default: project root)",
    )
    return parser.parse_args(argv)


async def run_server(args: argparse.Namespace) -> None:
    root_dir = Path(__file__).resolve().parent
    data_dir = args.data_dir.resolve() if args.data_dir else root_dir
    web_dir = root_dir / "web"

    srv = KISSMatrixServer(
        data_dir=data_dir,
        web_dir=web_dir,
        port=args.port,
        dry_run=args.dry_run,
    )
    app = srv.build_app()
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
    await runner.setup()

    site = web.TCPSite(runner, host=args.host, port=args.port)
    await site.start()

    interfaces = await asyncio.to_thread(net.discover_lan_interfaces)
    primary_ip = interfaces[0]["ip"]
    studio_url = f"http://127.0.0.1:{args.port}/studio"

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print("\n" + "=" * 58)
    print(f"  KISSMatrix v{__version__}  —  Running on port {args.port}")
    if args.dry_run:
        print("  [DRY-RUN MODE: OS HID & commands simulated]")
    print("=" * 58)
    print(f"  Laptop Studio (QR & Config) : {studio_url}")
    print(f"  Phone LAN Address           : http://{primary_ip}:{args.port}/")
    print(f"  Config file                 : {data_dir / 'config.json'}")
    print("-" * 58)
    print("  Open Laptop Studio to scan the pairing QR code.")
    print("  Press Ctrl+C to stop KISSMatrix.\n")

    if not args.no_open:
        try:
            webbrowser.open(studio_url)
        except Exception:
            pass

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _trigger_stop(*_sig_args: object) -> None:
        loop.call_soon_threadsafe(stop_event.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _trigger_stop)
        except (ValueError, OSError):
            pass

    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        print("\nShutting down KISSMatrix...")
        await runner.cleanup()
        print("Stopped.")


def main() -> None:
    args = parse_args()
    try:
        asyncio.run(run_server(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
