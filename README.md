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
from the browser restarts the app to apply the new connection setting. Do not
put credentials in the `--proxy` argument; use the proxy list file for
authenticated proxies.

## Import a proxy list

Open **Proxy**, choose a text file containing one proxy URL per line, click
**Load**, select a profile, and save. Blank lines and lines beginning with `#`
are ignored. Supported schemes are `http://`, `https://`, and `socks5://`.
Credentials are optional and should be percent-encoded in the URL:

```text
# HTTP proxy with credentials
http://my-user:p%40ss%3Aword@proxy.example:8080

# HTTPS proxy
https://user:password@secure-proxy.example:8443

# SOCKS5 proxy with credentials
socks5://user:password@socks.example:1080
```

You can also load `proxy.txt` from the current folder when starting the app.
It selects the first valid line by default; `--proxy-index` uses a zero-based
entry number:

```powershell
python main.py --proxy-list .\proxy.txt
python main.py --proxy-list .\proxy.txt --proxy-index 1
```

`--proxy-file` is an alias for `--proxy-list`. The selected file path and entry
are saved in your user settings, so later runs of `python main.py` reuse them.
The root `proxy.txt` is ignored by Git to help prevent accidental credential
commits.

HTTP and HTTPS proxy credentials are supplied to Qt WebEngine when requested.
Chromium does not support authentication on SOCKS5 proxies, so authenticated
SOCKS5 profiles use a temporary bridge bound only to `127.0.0.1`; credentials
are sent only to the configured upstream proxy. The bridge supports TCP
connections, not UDP. SOCKS5 username/password authentication is not encrypted
on the connection to the upstream SOCKS5 proxy; use it only over a trusted
network or a separately encrypted tunnel. The browser stores the selected file
path and profile index, not its username or password. The file itself contains
plaintext credentials—keep it private and do not commit it.

For an HTTPS proxy whose certificate hostname resolves to the wrong server IP,
you can supply a browser-only IPv4 override:

```powershell
python main.py --proxy https://proxy.example:9002 --proxy-ip 203.0.113.10
```

The browser connects to the supplied IP but continues validating TLS against
the hostname in the proxy URL. Use this only when the proxy provider confirms
the hostname/IP pair. It does not modify Windows DNS or routing.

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
