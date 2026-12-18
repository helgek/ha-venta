"""Validate a stored Venta address without performing DNS resolution."""

from __future__ import annotations

import ipaddress
import re

_MAX_HOSTNAME_LENGTH = 253
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def normalize_host(value: str) -> str:
    """Accept IPv4, IPv6 or a DNS hostname, never a URL or custom port."""
    host = value.strip()
    if "%" in host:
        raise ValueError("Invalid host")
    if host.startswith("[") and host.endswith("]"):
        return str(ipaddress.IPv6Address(host[1:-1]))
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass

    # Reject URLs, ports, credentials, scoped addresses and empty host names.
    if not host or any(c in host for c in "/\\:@?#%[]"):
        raise ValueError("Invalid host")
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError as err:
        raise ValueError("Invalid host") from err
    name = ascii_host.removesuffix(".")
    labels = name.split(".")
    if (
        len(name) > _MAX_HOSTNAME_LENGTH
        or not all(_LABEL.fullmatch(label) for label in labels)
        or (len(labels) > 1 and all(label.isdigit() for label in labels))
    ):
        raise ValueError("Invalid host")
    return ascii_host
