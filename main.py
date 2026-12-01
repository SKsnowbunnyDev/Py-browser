import argparse
import os
import subprocess
import sys

from proxy import validate_proxy_url


def main() -> int:
    parser = argparse.ArgumentParser(description="A small Python browser using a proxy.")
    parser.add_argument(
        "--proxy",
        type=validate_proxy_url,
        default=None,
        help="HTTP, HTTPS, or SOCKS5 proxy URL (default: saved setting or direct)",
    )
    args = parser.parse_args()

    from PySide6.QtCore import QSettings

    settings = QSettings("PyBrowser", "PyBrowser")
    proxy_url = args.proxy
    if proxy_url is None:
        proxy_url = str(settings.value("proxy_url", ""))
    elif proxy_url:
        settings.setValue("proxy_url", proxy_url)

    if proxy_url:
        try:
            validate_proxy_url(proxy_url)
        except ValueError as exc:
            parser.error(f"saved proxy setting is invalid: {exc}")

    browser_flags = []
    if proxy_url:
        browser_flags.append(f"--proxy-server={proxy_url}")
    else:
        browser_flags.append("--no-proxy-server")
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

    result = run_browser(proxy_url)
    if result == RESTART_EXIT_CODE:
        child_args = [os.path.abspath(sys.argv[0])]
        skip_next = False
        for argument in sys.argv[1:]:
            if skip_next:
                skip_next = False
                continue
            if argument == "--proxy":
                skip_next = True
            elif not argument.startswith("--proxy="):
                child_args.append(argument)
        subprocess.Popen([sys.executable, *child_args], cwd=os.getcwd())
        return 0
    return result


if __name__ == "__main__":
    raise SystemExit(main())
