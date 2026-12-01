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
