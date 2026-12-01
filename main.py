import argparse
import os
import subprocess
import sys

from proxy import build_proxy_host_resolver_rule, validate_proxy_url
from proxy_list import ProxyProfile, load_proxy_list
from socks5_bridge import Socks5AuthBridge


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
        help="IPv4 address override for an HTTPS proxy hostname (browser only)",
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
            parser.error("saved proxy list selection is outside the file.")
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
    if proxy_profile is not None and not proxy_url.startswith("https://"):
        proxy_ip = ""

    if proxy_url:
        try:
            validate_proxy_url(proxy_url)
        except ValueError as exc:
            parser.error(f"saved proxy setting is invalid: {exc}")
    try:
        proxy_rule = build_proxy_host_resolver_rule(proxy_url, proxy_ip)
    except ValueError as exc:
        parser.error(f"invalid proxy IP override: {exc}")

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

    proxy_username = proxy_profile.username if proxy_profile is not None else None
    proxy_password = proxy_profile.password if proxy_profile is not None else None
    bridge = None
    engine_proxy_url = proxy_url
    if (
        proxy_profile is not None
        and proxy_url.startswith("socks5://")
        and proxy_username is not None
    ):
        try:
            bridge = Socks5AuthBridge(proxy_profile)
        except ValueError as exc:
            parser.error(f"invalid SOCKS5 credentials: {exc}")
        engine_proxy_url = bridge.local_proxy_url

    browser_flags = []
    if engine_proxy_url:
        browser_flags.append(f"--proxy-server={engine_proxy_url}")
    else:
        browser_flags.append("--no-proxy-server")
    if proxy_rule and bridge is None:
        browser_flags.append(proxy_rule)
    browser_flags.extend(
        [
            "--disable-quic",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ]
    )
    existing_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
        f"{existing_flags} {' '.join(browser_flags)}".strip()
    )

    from browser_ui import RESTART_EXIT_CODE, run_browser

    try:
        result = run_browser(
            proxy_url,
            proxy_ip,
            proxy_username,
            proxy_password,
            proxy_list_path,
            proxy_list_index,
        )
    finally:
        if bridge is not None:
            bridge.close()

    if result == RESTART_EXIT_CODE:
        child_args = [os.path.abspath(sys.argv[0])]
        skip_next = False
        for argument in sys.argv[1:]:
            if skip_next:
                skip_next = False
                continue
            if argument in {
                "--proxy",
                "--proxy-ip",
                "--proxy-list",
                "--proxy-file",
                "--proxy-index",
            }:
                skip_next = True
            elif not argument.startswith(
                (
                    "--proxy=",
                    "--proxy-ip=",
                    "--proxy-list=",
                    "--proxy-file=",
                    "--proxy-index=",
                )
            ):
                child_args.append(argument)
        subprocess.Popen([sys.executable, *child_args], cwd=os.getcwd())
        return 0
    return result


if __name__ == "__main__":
    raise SystemExit(main())
