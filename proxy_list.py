import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from proxy import validate_proxy_url


@dataclass(frozen=True)
class ProxyProfile:
    proxy_url: str
    username: str | None
    password: str | None
    line_number: int

    @property
    def label(self) -> str:
        return f"{self.proxy_url} (line {self.line_number})"


def _decode_credential(value: str, line_number: int) -> str:
    if re.search(r"%(?![0-9A-Fa-f]{2})", value):
        raise ValueError(f"Line {line_number}: invalid percent-encoding in credentials.")
    try:
        decoded = unquote(value, errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Line {line_number}: credentials must use valid UTF-8 percent-encoding."
        ) from exc
    if any(character in decoded for character in "\r\n\x00"):
        raise ValueError(f"Line {line_number}: credentials contain a forbidden character.")
    return decoded


def parse_proxy_list(contents: str) -> list[ProxyProfile]:
    profiles = []
    for line_number, raw_line in enumerate(contents.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        try:
            parsed = urlsplit(line)
            port = parsed.port
        except ValueError as exc:
            raise ValueError(f"Line {line_number}: invalid proxy URL or port.") from exc

        username = parsed.username
        password = parsed.password
        if (username is None) != (password is None):
            raise ValueError(
                f"Line {line_number}: provide both a username and password, or neither."
            )
        if username is not None and password is not None:
            username = _decode_credential(username, line_number)
            password = _decode_credential(password, line_number)

        host = parsed.hostname
        if not host or port is None:
            raise ValueError(
                f"Line {line_number}: proxy URL must include a host and port."
            )
        host_part = f"[{host}]" if ":" in host else host
        proxy_url = f"{parsed.scheme.lower()}://{host_part}:{port}"
        try:
            validate_proxy_url(proxy_url)
        except ValueError as exc:
            raise ValueError(f"Line {line_number}: {exc}") from exc

        profiles.append(
            ProxyProfile(
                proxy_url=proxy_url,
                username=username,
                password=password,
                line_number=line_number,
            )
        )

    if not profiles:
        raise ValueError("The proxy list contains no valid proxy URLs.")
    return profiles


def load_proxy_list(path: str) -> list[ProxyProfile]:
    try:
        contents = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"Could not read the proxy list file: {exc}") from exc
    return parse_proxy_list(contents)
