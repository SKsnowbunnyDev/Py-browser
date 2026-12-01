import ipaddress
import re
from urllib.parse import urlsplit


def validate_proxy_url(value: str) -> str:
    if value.strip() != value:
        raise ValueError("Proxy URL must not start or end with whitespace.")

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Proxy URL has an invalid port or host.") from exc

    if parsed.scheme.lower() not in {"socks5", "http", "https"}:
        raise ValueError("Proxy scheme must be socks5, http, or https.")
    if not parsed.hostname or port is None or not 1 <= port <= 65535:
        raise ValueError("Proxy URL must include a host and a port from 1 to 65535.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(
            "Proxy authentication is not supported; do not put credentials in the URL."
        )
    if parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Proxy URL must not include a path, query, or fragment.")

    return value


def build_proxy_host_resolver_rule(proxy_url: str, host_ip: str) -> str:
    if not host_ip:
        return ""
    validate_proxy_url(proxy_url)
    parsed = urlsplit(proxy_url)
    if parsed.scheme.lower() != "https":
        raise ValueError("A proxy IP override is supported only for HTTPS proxies.")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("The HTTPS proxy URL must include a hostname.")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise ValueError(
            "Use the proxy certificate hostname in the URL, not its IP address."
        )

    hostname = hostname.encode("idna").decode("ascii").rstrip(".")
    labels = hostname.split(".")
    if any(
        not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in labels
    ):
        raise ValueError("The HTTPS proxy hostname is not a valid DNS name.")

    try:
        address = str(ipaddress.IPv4Address(host_ip))
    except ipaddress.AddressValueError as exc:
        raise ValueError("Proxy IP override must be a valid IPv4 address.") from exc

    return f'--host-resolver-rules="MAP {hostname} {address}"'
