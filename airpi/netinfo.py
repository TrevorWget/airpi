"""Local address and uptime formatting. No extra packages."""

from __future__ import annotations

import socket


def primary_ipv4() -> str:
    """Address of the default route, without sending a packet.

    ``192.0.2.1`` is documentation space (TEST-NET-1). Connecting a UDP socket
    to it only asks the kernel which local address it would use.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("192.0.2.1", 80))
        address = sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()
    if not address or address.startswith("127."):
        return "127.0.0.1"
    return address


def format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, _ = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"
