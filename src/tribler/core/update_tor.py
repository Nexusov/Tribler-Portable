"""Short-lived Tor client for GitHub release requests only."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.request import BaseHandler, ProxyHandler, build_opener

from tribler.core import tor_bundle

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from urllib.request import OpenerDirector, Request

BOOTSTRAP_TIMEOUT = 90
LISTENER = re.compile(rb"Opened HTTP tunnel listener .* on (127\.0\.0\.1:\d+)\s")


class GitHubTunnel(BaseHandler):
    """Apply CONNECT to every request, including redirects, independently of NO_PROXY."""

    def __init__(self, address: str) -> None:
        self.address = address

    def https_request(self, request: Request) -> Request:
        host = request.host
        if request.type != "https" or not (host in {"api.github.com", "github.com"}
                                           or host.endswith(".githubusercontent.com")):
            raise ValueError("Unexpected release redirect.")
        request.set_proxy(self.address, "http")
        return request

    http_request = https_request
    ftp_request = https_request


def _wait(process: subprocess.Popen, log: Path, stopping: Callable[[], bool]) -> str:
    deadline = time.monotonic() + BOOTSTRAP_TIMEOUT
    while time.monotonic() < deadline:
        if stopping():
            raise InterruptedError("Tribler is closing")
        if process.poll() is not None:
            raise ConnectionError("Tor exited during startup.")
        output = log.read_bytes()
        listener = LISTENER.search(output)
        if listener and b"Bootstrapped 100%" in output:
            return listener[1].decode("ascii")
        time.sleep(0.2)
    raise TimeoutError("Tor could not connect in time.")


@contextmanager
def tor_opener(root: Path, stopping: Callable[[], bool]) -> Iterator[OpenerDirector]:
    """Keep Tor's configuration and state private to one update attempt."""
    tor_bundle.verify(root)
    binary = tor_bundle.executable(root)
    data = root / "Tor/data"
    env = os.environ.copy()
    if sys.platform == "linux":
        env["LD_LIBRARY_PATH"] = str(binary.parent)
    with TemporaryDirectory(dir=root / "Temp", prefix="tor-") as directory:
        work = Path(directory)
        config = work / "torrc"
        config.touch()
        log = work / "startup.log"
        command = [
            str(binary), "-f", str(config), "--DataDirectory", str(work / "state"),
            "--GeoIPFile", str(data / "geoip"), "--GeoIPv6File", str(data / "geoip6"),
            "--ClientOnly", "1", "--SocksPort", "0", "--HTTPTunnelPort", "auto",
            "--AvoidDiskWrites", "1", "--Log", "notice stdout", "--__OwningControllerProcess", str(os.getpid()),
        ]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with log.open("wb") as stream, subprocess.Popen(
            command, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
            creationflags=flags,
        ) as process:
            try:
                address = _wait(process, log, stopping)
                yield build_opener(ProxyHandler({}), GitHubTunnel(address))
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        process.kill()
