# Py Browser

A lightweight desktop browser built with Python and Qt WebEngine. The interface
includes tabs, search/address navigation, bookmarks, browsing history, downloads,
and a proxy settings dialog.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

The browser starts in direct mode. To use a proxy, enter an HTTP, HTTPS, or
SOCKS5 URL in **Proxy**, or start with one:

```powershell
python main.py --proxy socks5://127.0.0.1:9050
python main.py --proxy http://127.0.0.1:8080
```

The proxy setting is saved in the current Windows user profile. Changing it
from the browser restarts the app to apply the new connection setting. Proxy
credentials in URLs are not supported.

## VPN limitations

The browser does not include or launch a VPN engine. It can connect through any
local or remote HTTP/SOCKS proxy that is already running. A proxy by itself is
not the same as a VPN: it may not carry UDP or every browser subsystem's traffic,
and it is not a kill switch.

On Windows, a full OpenVPN or WireGuard tunnel typically installs/configures a
network adapter or service and requires administrator permission. A
userspace WireGuard-to-proxy implementation can avoid creating a system
interface, but it is a separate backend with its own limitations. This project
does not bundle WireProxy or another VPN backend.

The browser disables QUIC and non-proxied WebRTC UDP when started. This reduces
some bypass paths but does not guarantee that all traffic is routed through the
proxy. Do not treat this browser as anonymity software or a full-tunnel VPN.

Bookmarks, browsing history, and proxy settings are stored with Qt's per-user
application settings. Use **History → Clear history** and **Bookmarks → Clear
bookmarks** to remove those lists.

## Tests

```powershell
python -m unittest discover -s tests -v
```
