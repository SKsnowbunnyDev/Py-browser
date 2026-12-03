import ipaddress
import json
import re
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


_MAX_RDAP_RESPONSE_BYTES = 1_000_000
_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class ResearchInputError(ValueError):
    pass


@dataclass(frozen=True)
class ResearchTarget:
    hostname: str
    scheme: str
    port: int | None
    is_ip_address: bool
    rdap_url: str | None


@dataclass(frozen=True)
class UrlResearchResult:
    target: ResearchTarget
    addresses: tuple[str, ...]
    dns_error: str | None
    registrar: str | None
    registration_events: tuple[tuple[str, str], ...]
    nameservers: tuple[str, ...]
    statuses: tuple[str, ...]
    rdap_error: str | None


def parse_research_target(value: str) -> ResearchTarget:
    raw_value = value.strip()
    if not raw_value:
        raise ResearchInputError("Enter a website address or domain.")

    candidate = raw_value if "://" in raw_value else f"https://{raw_value}"
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ResearchInputError("Enter a valid website address.") from exc

    if parsed.scheme.lower() not in {"http", "https"}:
        raise ResearchInputError("Only HTTP and HTTPS addresses are supported.")
    if parsed.username is not None or parsed.password is not None:
        raise ResearchInputError("Addresses containing credentials are not supported.")
    if hostname is None:
        raise ResearchInputError("Enter a website address with a host name.")
    if port is not None and not 1 <= port <= 65535:
        raise ResearchInputError("The port must be between 1 and 65535.")

    hostname = hostname.rstrip(".")
    is_global_address = False
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            hostname = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ResearchInputError("The domain name is not valid.") from exc
        if (
            len(hostname) > 253
            or any(not _DOMAIN_LABEL.fullmatch(label) for label in hostname.split("."))
        ):
            raise ResearchInputError("The domain name is not valid.")
        is_ip_address = False
    else:
        hostname = str(address)
        is_ip_address = True
        is_global_address = address.is_global

    rdap_url = None
    if is_ip_address:
        if is_global_address:
            rdap_url = f"https://rdap.org/ip/{quote(hostname, safe='')}"
    elif hostname != "localhost" and not hostname.endswith(
        (".local", ".localhost", ".internal")
    ):
        rdap_url = f"https://rdap.org/domain/{quote(hostname, safe='')}"

    return ResearchTarget(
        hostname=hostname,
        scheme=parsed.scheme.lower(),
        port=port,
        is_ip_address=is_ip_address,
        rdap_url=rdap_url,
    )


def _iter_entities(entities: object) -> Iterator[dict[str, object]]:
    if not isinstance(entities, list):
        return
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        yield entity
        yield from _iter_entities(entity.get("entities"))


def _entity_name(entity: dict[str, object]) -> str | None:
    vcard = entity.get("vcardArray")
    if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
        for field in vcard[1]:
            if (
                isinstance(field, list)
                and len(field) > 3
                and field[0] in {"fn", "org"}
            ):
                value = field[3]
                if isinstance(value, str) and value.strip():
                    return value.strip()
                if isinstance(value, list):
                    name = " ".join(
                        part.strip()
                        for part in value
                        if isinstance(part, str) and part.strip()
                    )
                    if name:
                        return name
    handle = entity.get("handle")
    return handle.strip() if isinstance(handle, str) and handle.strip() else None


def _rdap_summary(
    data: dict[str, object],
) -> tuple[
    str | None,
    tuple[tuple[str, str], ...],
    tuple[str, ...],
    tuple[str, ...],
]:
    registrar = None
    for entity in _iter_entities(data.get("entities")):
        roles = entity.get("roles")
        if isinstance(roles, list) and "registrar" in roles:
            registrar = _entity_name(entity)
            if registrar:
                break

    events: list[tuple[str, str]] = []
    raw_events = data.get("events")
    if isinstance(raw_events, list):
        for event in raw_events:
            if not isinstance(event, dict):
                continue
            action = event.get("eventAction")
            date = event.get("eventDate")
            if isinstance(action, str) and isinstance(date, str):
                events.append((action.replace("-", " ").title(), date))

    nameservers: list[str] = []
    raw_nameservers = data.get("nameservers")
    if isinstance(raw_nameservers, list):
        for nameserver in raw_nameservers:
            if isinstance(nameserver, dict):
                name = nameserver.get("ldhName")
                if isinstance(name, str) and name:
                    nameservers.append(name.lower())

    raw_statuses = data.get("status")
    statuses = (
        tuple(status for status in raw_statuses if isinstance(status, str))
        if isinstance(raw_statuses, list)
        else ()
    )
    return registrar, tuple(events), tuple(nameservers), statuses


def _resolve_addresses(hostname: str, is_ip_address: bool) -> tuple[str, ...]:
    if is_ip_address:
        return (hostname,)

    records = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    return tuple(
        sorted(
            {
                str(ipaddress.ip_address(record[4][0]))
                for record in records
                if record[4]
            }
        )
    )


def _fetch_rdap(
    rdap_url: str,
    proxy_url: str,
    timeout: float,
) -> dict[str, object]:
    request = Request(
        rdap_url,
        headers={
            "Accept": "application/rdap+json, application/json",
            "User-Agent": "PyBrowser passive research",
        },
    )
    opener = build_opener(ProxyHandler({"http": proxy_url, "https": proxy_url}))
    with opener.open(request, timeout=timeout) as response:
        raw_data = response.read(_MAX_RDAP_RESPONSE_BYTES + 1)
    if len(raw_data) > _MAX_RDAP_RESPONSE_BYTES:
        raise ValueError("RDAP response exceeds the supported size.")
    data = json.loads(raw_data.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("RDAP returned an unsupported response.")
    return data


def research_url(
    value: str,
    proxy_url: str,
    timeout: float = 6.0,
) -> UrlResearchResult:
    if timeout <= 0:
        raise ValueError("Research timeout must be greater than zero.")
    target = parse_research_target(value)

    addresses: tuple[str, ...] = ()
    dns_error = None
    try:
        addresses = _resolve_addresses(target.hostname, target.is_ip_address)
        if not addresses:
            dns_error = "No IP addresses were returned."
    except (OSError, ValueError) as exc:
        dns_error = str(exc)

    registrar = None
    registration_events: tuple[tuple[str, str], ...] = ()
    nameservers: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    rdap_error = None
    if target.rdap_url is None:
        rdap_error = "RDAP lookup is not available for local or non-public addresses."
    else:
        try:
            rdap_data = _fetch_rdap(target.rdap_url, proxy_url, timeout)
        except HTTPError as exc:
            rdap_error = f"RDAP server returned HTTP {exc.code}."
        except (
            URLError,
            TimeoutError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
        ) as exc:
            rdap_error = f"RDAP lookup failed: {exc}"
        else:
            (
                registrar,
                registration_events,
                nameservers,
                statuses,
            ) = _rdap_summary(rdap_data)

    return UrlResearchResult(
        target=target,
        addresses=addresses,
        dns_error=dns_error,
        registrar=registrar,
        registration_events=registration_events,
        nameservers=nameservers,
        statuses=statuses,
        rdap_error=rdap_error,
    )


def public_source_urls(target: ResearchTarget) -> dict[str, str]:
    if target.is_ip_address:
        return {}
    hostname = quote(target.hostname, safe="")
    return {
        "VirusTotal": f"https://www.virustotal.com/gui/domain/{hostname}",
        "crt.sh": f"https://crt.sh/?q={hostname}",
        "urlscan.io": f"https://urlscan.io/search/#domain:{hostname}",
    }
