from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address

from fastapi import Request


@dataclass(frozen=True)
class RequestMeta:
    ip_address: IPv4Address | IPv6Address | None
    user_agent: str | None


def get_request_meta(request: Request) -> RequestMeta:
    host = request.client.host if request.client else None
    try:
        parsed = ip_address(host) if host else None
    except ValueError:
        parsed = None
    user_agent = request.headers.get("user-agent")
    return RequestMeta(ip_address=parsed, user_agent=user_agent[:512] if user_agent else None)
