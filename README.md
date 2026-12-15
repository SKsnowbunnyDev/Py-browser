# Py Browser

A lightweight desktop browser built with Python and Qt WebEngine. The interface
includes a custom start page, icon-led navigation, movable tabs, a bookmarks and
history library, downloads, proxy settings, and optional browser-only WireGuard
routing.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run

```powershell
python main.py
python -m py_browser
```

Application code is grouped in `py_browser/`, with automated tests in `tests/`.
The root `main.py` remains as a launcher for existing commands.

## Software license manager

Open **Tools → Software License Manager** to issue and validate signed licenses
for software you own or distribute. The manager supports trial, standard, pro,
and enterprise tiers; expiration or perpetual licenses; optional machine binding;
bulk generation; and CSV export. Licenses use Ed25519 signatures.

The signing key pair is created under the current user's application-data
directory in `license-keys/`. **Never distribute `license_private.pem`**:
keep it backed up and private. Only the public key may be embedded in a product
for offline license verification.

The browser starts in direct mode unless a proxy is saved. On a first run, it
automatically uses `proxy.txt` if that file is beside `main.py`. To use a
proxy, enter an HTTP, HTTPS, or SOCKS5 URL in **Proxy**, or start with one:

```powershell
python main.py --proxy socks5://127.0.0.1:9050
python main.py --proxy http://127.0.0.1:8080
```

The proxy setting is saved in the current Windows user profile. The browser
keeps a local proxy router running on `127.0.0.1`; changing the upstream proxy
updates that router without restarting the app. Open tabs reload so new
connections use the selected proxy. Do not put credentials in the `--proxy`
argument; use the proxy list file for authenticated proxies.

When a proxy list is selected, the browser checks entries in order by making a
small HTTPS `HEAD` request to `https://example.com` and uses the first route
that connects. If none work, it alerts you, keeps the browser open without
falling back to direct mode, and watches the selected file for changes before
retrying. Each check sends a request through that candidate proxy; it does not
guarantee that every website will be reachable through the selected proxy.

## Import a proxy list

Open **Proxy**, choose a text file containing one proxy per line, click **Load**,
select a profile, and save. Blank lines and lines beginning with `#` are
ignored. URL lines support `http://`, `https://`, and `socks5://`. The
`host:port:username:password` format is also accepted and defaults to HTTP;
prefix it with `https://` or `socks5://` for those proxy types. Credentials in
URL lines should be percent-encoded:

```text
# HTTP proxy with credentials
http://my-user:p%40ss%3Aword@proxy.example:8080

# HTTPS proxy
https://user:password@secure-proxy.example:8443

# SOCKS5 proxy with credentials
socks5://user:password@socks.example:1080

# host:port:user:password, assumed to be HTTP
45.38.107.97:6014:my-user:my-password

# explicitly use SOCKS5 with colon-separated credentials
socks5://socks.example:1080:my-user:my-password
```

You can load `proxy.txt` from the current folder explicitly, or it is detected
beside `main.py` on a first run. `--proxy-index` sets the zero-based starting
entry for the ordered health check, which wraps to the top of the list:

```powershell
python main.py --proxy-list .\proxy.txt
python main.py --proxy-list .\proxy.txt --proxy-index 1
```

`--proxy-file` is an alias for `--proxy-list`. The selected file path and entry
are saved in your user settings, so later runs of `python main.py` reuse them.
The root `proxy.txt` is ignored by Git to help prevent accidental credential
commits.

The local router binds only to `127.0.0.1` and forwards browser HTTP and HTTPS
connections to the selected upstream. HTTP/HTTPS proxy credentials use Basic
authentication. On plain HTTP proxies, credentials are not encrypted between
the browser and the proxy; use an HTTPS proxy when the provider supports it.
Authenticated SOCKS5 profiles use a temporary bridge bound only to
`127.0.0.1`; SOCKS5 username/password authentication is not encrypted between
the bridge and the upstream proxy. The bridge and router support TCP, not UDP.
The browser stores the selected file path and profile index, not its username
or password. The file itself contains plaintext credentials—keep it private
and do not commit it.

For an HTTPS proxy whose certificate hostname resolves to the wrong server IP,
you can supply a browser-only IPv4 override:

```powershell
python main.py --proxy https://proxy.example:9002 --proxy-ip 203.0.113.10
```

The router connects to the supplied IP but continues validating TLS against
the hostname in the proxy URL. Use this only when the proxy provider confirms
the hostname/IP pair. It does not modify Windows DNS or routing, and
certificate checks are not disabled.

## WireGuard browser-only tunnel

The **WireGuard** toolbar button can route the browser through a WireGuard
configuration using the separately installed
[wireproxy](https://github.com/windtf/wireproxy) userspace helper. Install
wireproxy yourself and make it available on `PATH`, or browse to its
executable in the WireGuard dialog. Select a standard WireGuard `.conf` file
there and choose **Connect**; the selected paths are saved in your user
settings after a successful connection. Use **Disconnect** in the dialog to
restore the browser's configured proxy route.

Py Browser creates a temporary copy of the selected config with a SOCKS5
listener bound to `127.0.0.1`, then removes that copy when disconnecting or
normally closing the browser. The original config is not changed. The temporary
copy contains the WireGuard private key; force-terminating the browser may leave
that file in the user's temporary directory, so keep that account private and
remove any `py-browser-wireguard-*` folder left behind after a crash.

This is a browser-only userspace tunnel, not a system-wide VPN. The helper is
not bundled or downloaded automatically. The browser sends its proxied HTTP
and HTTPS traffic through the local SOCKS5 tunnel; if the helper stops, the
browser will not fall back to direct connections. UDP and other system
applications are not routed through WireGuard. The selected config's
`AllowedIPs` determines what the WireGuard peer carries; for full browser
routing, include the appropriate default routes (for example,
`0.0.0.0/0` and `::/0`). The existing QUIC/WebRTC safeguards still apply.

Bookmarks, browsing history, and proxy settings are stored with Qt's per-user
application settings. Browsing history is saved in `history\history.csv`;
existing saved history is migrated there the first time the browser runs after
this change. The CSV is ignored by Git because it contains personal browsing
data. Use the **History** tab's **Clear history** button and
**Bookmarks → Clear bookmarks** to remove those lists. Use **View → Library**
or the toolbar's **Library** button to show the bookmark/history sidebar.

## Tests

```powershell
python -m unittest discover -s tests -v
```
