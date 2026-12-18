"""Validate a stored Venta address without performing DNS resolution."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket

from aiohttp.resolver import AsyncResolver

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


def is_ip_address(host: str) -> bool:
    """Return whether a host is a numeric IP address."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def normalize_dns_server(value: str) -> str:
    """Accept an optional numeric DNS server address, never a hostname."""
    server = value.strip()
    if not server:
        return ""
    return str(ipaddress.ip_address(server))


async def resolve_addresses(host: str, dns_server: str = "") -> tuple[str, ...]:
    """Resolve DNS for a connection; never return a hostname."""
    if is_ip_address(host):
        return (str(ipaddress.ip_address(host)),)

    async with asyncio.timeout(8):
        if dns_server:
            # Use a fresh resolver and the configured local DNS server rather
            # than Home Assistant's HTTP resolver or its DNS cache.
            resolver = AsyncResolver(nameservers=[dns_server])
            try:
                results = await resolver.resolve(
                    host, family=socket.AF_UNSPEC
                )
                addresses = [result["host"] for result in results]
            finally:
                await resolver.close()
        else:
            results = await asyncio.get_running_loop().getaddrinfo(
                host, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
            )
            addresses = [result[4][0] for result in results]

    # Venta devices are commonly IPv4-only. Keep all usable answers and
    # preserve the verified address when it still appears in the DNS answers.
    unique = {ipaddress.ip_address(address) for address in addresses}
    if not unique:
        raise OSError(f"No IP addresses returned for {host}")
    return tuple(str(address) for address in sorted(unique, key=lambda a: (a.version, a)))


def same_device(expected: str | None, actual: str | None) -> bool:
    """Require the original device identity before accepting a new IP."""
    return (
        isinstance(expected, str)
        and bool(expected)
        and isinstance(actual, str)
        and expected.casefold() == actual.casefold()
    )
