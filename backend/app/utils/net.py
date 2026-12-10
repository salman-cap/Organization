"""Network helpers."""

from __future__ import annotations

import ipaddress

from starlette.requests import Request


def client_ip(request: Request | None) -> str | None:
    """The peer IP address, or ``None`` when it is missing or not a valid IP.

    ``request.client.host`` is not always an IP: Unix-socket deployments report no client,
    some proxies and test clients report a name. Stored values go into PostgreSQL ``inet``
    columns, which reject anything else and would turn an audit write into a 500.
    """
    if request is None or request.client is None:
        return None
    try:
        return str(ipaddress.ip_address(request.client.host))
    except ValueError:
        return None
