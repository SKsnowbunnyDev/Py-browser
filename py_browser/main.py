import argparse
import os
from urllib.parse import urlsplit

from .proxy import validate_proxy_url
from .proxy_list import ProxyProfile, load_proxy_list
from .proxy_router import ProxyRouter


def main() -> int:
    parser = argparse.ArgumentParser(description="A small Python browser using a proxy.")
    proxy_source = parser.add_mutually_exclusive_group()
    proxy_source.add_argument(
        "--proxy",
        type=validate_proxy_url,
        default=None,
        help="HTTP, HTTPS, or SOCKS5 proxy URL (default: saved setting or direct)",
    )
    proxy_source.add_argument(
        "--proxy-list",
        "--proxy-file",
        dest="proxy_list",
        default=None,
        help="Load proxy URLs from a text file and select the first entry by default",
    )
    parser.add_argument(
        "--proxy-index",
        type=int,
        default=None,
        help="Zero-based entry to use with --proxy-list (default: 0)",
    )
    parser.add_argument(
        "--proxy-ip",
        default=None,
        help="IPv4 address override for an HTTPS proxy hostname",
    )
    args = parser.parse_args()

    from PySide6.QtCore import QSettings

    settings = QSettings("PyBrowser", "PyBrowser")
    proxy_list_path = str(settings.value("proxy_list_path", ""))
    try:
        proxy_list_index = int(str(settings.value("proxy_list_index", -1)))
    except (TypeError, ValueError):
        parser.error("saved proxy list selection is invalid.")

    if args.proxy_index is not None and args.proxy_list is None:
        parser.error("--proxy-index requires --proxy-list.")
    if (
        args.proxy is None
        and args.proxy_list is None
        and not proxy_list_path
        and not settings.contains("proxy_url")
    ):
        project_root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )
        local_proxy_list = os.path.join(project_root, "proxy.txt")
        if os.path.isfile(local_proxy_list):
            proxy_list_path = local_proxy_list
            proxy_list_index = 0

    proxy_profile: ProxyProfile | None = None
    if args.proxy_list is not None:
        proxy_list_path = os.path.abspath(args.proxy_list)
        try:
            proxy_profiles = load_proxy_list(proxy_list_path)
        except ValueError as exc:
            parser.error(str(exc))
        proxy_list_index = args.proxy_index if args.proxy_index is not None else 0
        if not 0 <= proxy_list_index < len(proxy_profiles):
            parser.error("--proxy-index is outside the proxy list.")
        proxy_profile = proxy_profiles[proxy_list_index]
        proxy_url = proxy_profile.proxy_url
    elif args.proxy is not None:
        proxy_url = args.proxy
        proxy_list_path = ""
        proxy_list_index = -1
    elif proxy_list_path:
        try:
            proxy_profiles = load_proxy_list(proxy_list_path)
        except ValueError as exc:
            parser.error(str(exc))
        if not 0 <= proxy_list_index < len(proxy_profiles):
            proxy_list_index = 0
        proxy_profile = proxy_profiles[proxy_list_index]
        proxy_url = proxy_profile.proxy_url
    else:
        proxy_url = str(settings.value("proxy_url", ""))

    proxy_ip = args.proxy_ip
    if proxy_ip is None:
        proxy_ip = (
            ""
            if args.proxy is not None or args.proxy_list is not None
            else str(settings.value("proxy_ip", ""))
        )
    if (
        proxy_profile is not None
        and urlsplit(proxy_url).scheme.lower() != "https"
    ):
        if args.proxy_ip:
            parser.error("--proxy-ip is only valid for an HTTPS proxy.")
        proxy_ip = ""

    if proxy_url:
        try:
            validate_proxy_url(proxy_url)
        except ValueError as exc:
            parser.error(f"saved proxy setting is invalid: {exc}")
        if proxy_profile is None:
            proxy_profile = ProxyProfile(proxy_url, None, None, 0)

    try:
        router = (
            ProxyRouter(blocked=True)
            if proxy_list_path
            else ProxyRouter(proxy_profile, proxy_ip)
        )
    except (OSError, ValueError) as exc:
        parser.error(f"invalid proxy configuration: {exc}")

    try:
        if args.proxy_list is not None:
            settings.setValue("proxy_list_path", proxy_list_path)
            settings.setValue("proxy_list_index", proxy_list_index)
            settings.setValue("proxy_url", proxy_url)
            if args.proxy_ip is None:
                settings.setValue("proxy_ip", "")
        elif args.proxy is not None:
            settings.setValue("proxy_url", proxy_url)
            settings.setValue("proxy_list_path", "")
            settings.setValue("proxy_list_index", -1)
            if args.proxy_ip is None:
                settings.setValue("proxy_ip", "")
        if args.proxy_ip is not None:
            settings.setValue("proxy_ip", proxy_ip)

        browser_flags = [
            f"--proxy-server={router.local_proxy_url}",
            "--disable-quic",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ]
        existing_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
            f"{existing_flags} {' '.join(browser_flags)}".strip()
        )

        from .browser_ui import run_browser

        return run_browser(
            router,
            proxy_url,
            proxy_ip,
            proxy_list_path,
            proxy_list_index,
        )
    finally:
        router.close()


if __name__ == "__main__":
    raise SystemExit(main())
