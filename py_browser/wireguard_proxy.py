import os
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path


_SOCKS5_SECTION = re.compile(r"^\s*\[Socks5\]\s*$", re.IGNORECASE | re.MULTILINE)


def _render_wireproxy_config(config: str, port: int) -> str:
    if not re.search(r"^\s*\[Interface\]\s*$", config, re.IGNORECASE | re.MULTILINE):
        raise ValueError("WireGuard config is missing an [Interface] section.")
    if not re.search(r"^\s*\[Peer\]\s*$", config, re.IGNORECASE | re.MULTILINE):
        raise ValueError("WireGuard config is missing a [Peer] section.")
    if _SOCKS5_SECTION.search(config):
        raise ValueError(
            "This config already has a [Socks5] section; select a standard "
            "WireGuard config instead."
        )
    return (
        f"{config.rstrip()}\n\n[Socks5]\n"
        f"BindAddress = 127.0.0.1:{port}\n"
    )


class WireGuardProxy:
    def __init__(
        self,
        executable_path: str,
        config_path: str,
        startup_timeout: float = 10,
    ) -> None:
        if startup_timeout <= 0:
            raise ValueError("WireGuard startup timeout must be greater than zero.")
        self.executable_path = executable_path
        self.config_path = config_path
        self.startup_timeout = startup_timeout
        self.process: subprocess.Popen[bytes] | None = None
        self.proxy_url: str | None = None
        self._temporary_directory: tempfile.TemporaryDirectory[str] | None = None

    @staticmethod
    def _read_config(path: str) -> str:
        try:
            return Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Could not read WireGuard config: {exc}") from exc

    @staticmethod
    def _reserve_local_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            return int(listener.getsockname()[1])

    @staticmethod
    def _socks5_ready(port: int) -> bool:
        try:
            with socket.create_connection(
                ("127.0.0.1", port),
                timeout=0.2,
            ) as connection:
                connection.settimeout(0.2)
                connection.sendall(bytes((5, 1, 0)))
                return connection.recv(2) == bytes((5, 0))
        except (OSError, TimeoutError):
            return False

    def start(self) -> str:
        if self.process is not None:
            raise RuntimeError("WireGuard proxy is already running.")

        config = self._read_config(self.config_path)
        port = self._reserve_local_port()
        generated_config = _render_wireproxy_config(config, port)
        self._temporary_directory = tempfile.TemporaryDirectory(
            prefix="py-browser-wireguard-"
        )
        generated_path = os.path.join(
            self._temporary_directory.name,
            "wireproxy.conf",
        )
        Path(generated_path).write_text(generated_config, encoding="utf-8")

        try:
            self.process = subprocess.Popen(
                [self.executable_path, "-c", generated_path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline:
                exit_code = self.process.poll()
                if exit_code is not None:
                    raise RuntimeError(
                        f"wireproxy exited during startup with code {exit_code}."
                    )
                if self._socks5_ready(port):
                    self.proxy_url = f"socks5://127.0.0.1:{port}"
                    return self.proxy_url
                time.sleep(0.1)
            raise TimeoutError(
                "wireproxy did not start its local SOCKS5 listener in time."
            )
        finally:
            if self.proxy_url is None:
                self.close()

    def close(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                if process.poll() is None:
                    raise
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError(
                        "wireproxy did not stop after being terminated."
                    ) from exc
        self.process = None
        self.proxy_url = None
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None
