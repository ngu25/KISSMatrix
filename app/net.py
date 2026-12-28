"""LAN interface discovery and crisp QR code generation (SVG + Unicode terminal)."""

from __future__ import annotations

import io
import ipaddress
import platform
import re
import socket
import subprocess
import time
from typing import Any

import segno

_IFACE_CACHE_TTL_SEC = 15.0
_iface_cache_ts: float = 0.0
_iface_cache_data: list[dict[str, Any]] | None = None


def _score_ip(ip_str: str, iface_name: str = "") -> int:
    """Higher score = better candidate for Phone -> Laptop LAN pairing."""
    try:
        ip = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return -1000
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        return -500

    score = 0
    lower_name = iface_name.lower()
    if any(k in lower_name for k in ("wi-fi", "wifi", "wlan", "wireless")):
        score += 60
    elif any(k in lower_name for k in ("ethernet", "lan", "en0")):
        score += 45

    if any(k in lower_name for k in ("wsl", "hyper-v", "vethernet", "virtual", "vmware", "vbox", "docker", "tailscale", "zerotier", "bluetooth", "vpn", "wireguard")):
        score -= 80

    # Standard home/office private subnets
    if ip_str.startswith("192.168."):
        score += 40
    elif ip_str.startswith("10."):
        score += 30
    elif ip.is_private:
        score += 15
    return score


def _windows_ipconfig_interfaces() -> list[tuple[str, str]]:
    """Parse Windows ipconfig output to associate adapter names with IPv4 addresses."""
    results: list[tuple[str, str]] = []
    try:
        proc = subprocess.run(
            ["ipconfig"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=0x08000000,
        )
        current_adapter = "Network"
        for line in proc.stdout.splitlines():
            if line and not line[0].isspace() and line.rstrip().endswith(":"):
                current_adapter = line.rstrip().rstrip(":")
            elif "IPv4" in line:
                m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
                if m:
                    results.append((m.group(1), current_adapter))
    except Exception:
        pass
    return results


def discover_lan_interfaces(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    """Return sorted list of candidate LAN IPv4 interfaces [{ip, label, primary}] with 15s TTL cache."""
    global _iface_cache_ts, _iface_cache_data
    now = time.monotonic()
    if not force_refresh and _iface_cache_data is not None and (now - _iface_cache_ts) < _IFACE_CACHE_TTL_SEC:
        return _iface_cache_data

    seen: dict[str, str] = {}

    # 1. Default outbound route IP (usually the exact active Wi-Fi/Ethernet IP)
    primary_route_ip = ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("192.0.2.1", 80))
        primary_route_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass

    if platform.system() == "Windows":
        for ip_str, adapter in _windows_ipconfig_interfaces():
            seen[ip_str] = adapter

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip_str = info[4][0]
            if ip_str not in seen:
                seen[ip_str] = "LAN"
    except Exception:
        pass

    if primary_route_ip and primary_route_ip not in seen:
        seen[primary_route_ip] = "Primary LAN"

    candidates: list[tuple[int, str, str]] = []
    for ip_str, name in seen.items():
        sc = _score_ip(ip_str, name)
        if sc < -400:
            continue
        if ip_str == primary_route_ip:
            sc += 50
        candidates.append((sc, ip_str, name))

    candidates.sort(key=lambda x: (-x[0], x[1]))
    if not candidates:
        result = [{"ip": "127.0.0.1", "label": "Localhost (no LAN detected)", "primary": True}]
    else:
        result = [
            {
                "ip": ip_str,
                "label": f"{name} ({ip_str})",
                "primary": idx == 0,
            }
            for idx, (_sc, ip_str, name) in enumerate(candidates)
        ]
    _iface_cache_data = result
    _iface_cache_ts = now
    return result


def make_qr_svg(url: str) -> str:
    """Return crisp, unclipped inline SVG markup (with viewBox + full quiet zone) for a pairing URL QR code."""
    qr = segno.make(url, error="M")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        xmldecl=False,
        omitsize=True,
        border=4,
        dark="#000000",
        light="#ffffff",
    )
    svg = buf.getvalue().decode("utf-8")
    return svg.replace("<svg ", '<svg shape-rendering="crispEdges" ', 1)


def make_qr_terminal(url: str) -> str:
    """Return compact Unicode half-block QR string suitable for Windows Terminal / PowerShell."""
    qr = segno.make(url, error="L")
    buf = io.StringIO()
    qr.terminal(out=buf, border=2, compact=True)
    return buf.getvalue()
