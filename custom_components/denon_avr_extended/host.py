"""Host normalization for Denon HTTP/HEOS."""

from __future__ import annotations

from urllib.parse import urlparse


def normalize_denon_host(host: str) -> str:
    """Strip scheme, path and port (e.g. https://192.168.1.1:10443/foo)."""
    raw = (host or "").strip()
    if not raw:
        return raw
    if "://" in raw:
        parsed = urlparse(raw)
        hostname = parsed.hostname
        if hostname:
            return hostname.strip("[]")
    if "/" in raw:
        raw = raw.split("/", 1)[0]
    if raw.startswith("[") and "]" in raw:
        return raw[1 : raw.index("]")]
    if raw.count(":") == 1:
        host_part, port_part = raw.rsplit(":", 1)
        if port_part.isdigit():
            return host_part
    return raw.strip("[]")