"""Exercise the packaged executable in a fresh, disposable portable profile."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from zipfile import ZipFile

TIMEOUT = 60
HOST = "127.0.0.2"
PAYLOAD = b"Portable smoke test\n"


class Client:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.settings = json.loads((root / "Data/8.0/configuration.json").read_text())
        api = self.settings["api"]
        assert api["http_host"] == HOST
        assert Path(self.settings["state_dir"]) == root / "Data"
        assert Path(self.settings["libtorrent"]["download_defaults"]["saveas"]) == root / "Downloads"
        assert all(Path(key["file"]).parent == root / "Data" for key in self.settings["ipv8"]["keys"] if "file" in key)
        self.port = api["http_port_running"]
        self.key = api["key"]

    def request(self, path: str, method: str = "GET", data: bytes | None = None) -> bytes:
        connection = HTTPConnection(HOST, self.port, timeout=TIMEOUT)
        headers = {"X-Api-Key": self.key}
        if data:
            headers["Content-Type"] = "application/json" if method == "POST" else "applications/x-bittorrent"
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            body = response.read()
            assert response.status == 200, (path, response.status)
            return body
        finally:
            connection.close()

    def add_fixture(self) -> None:
        (self.root / "Downloads/portable.txt").write_bytes(PAYLOAD)
        # One private piece with no tracker. All its data is already on disk.
        info = (b"d6:lengthi" + str(len(PAYLOAD)).encode() + b"e4:name12:portable.txt12:piece lengthi16384e"
                b"6:pieces20:" + hashlib.sha1(PAYLOAD).digest() + b"7:privatei1ee")
        self.request("/api/downloads?anon_hops=0&safe_seeding=false", "PUT", b"d4:info" + info + b"e")

    def verify_download(self) -> None:
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            tasks = json.loads(self.request("/api/downloads"))["downloads"]
            if tasks and tasks[0]["progress"] == 1:
                assert len(tasks) == 1
                assert Path(tasks[0]["destination"]) == self.root / "Downloads"
                assert (self.root / "Downloads/portable.txt").read_bytes() == PAYLOAD
                return
            time.sleep(0.25)
        raise TimeoutError(f"Local fixture did not finish: {[item['status'] for item in tasks]}")


@contextmanager
def running(root: Path):
    executable = "Tribler.exe" if sys.platform == "win32" else "tribler"
    command = [str(root / executable), "--server"]
    environment = dict(os.environ, TSTATEDIR=str(root.parent / "wrong"), CORE_API_PORT="invalid")
    started = time.monotonic()
    process = subprocess.Popen(command, cwd=root.parent, env=environment)
    try:
        while not (root / "Temp/ready").is_file():
            assert process.poll() is None, process.returncode
            if time.monotonic() - started > TIMEOUT:
                raise TimeoutError("Startup timed out")
            time.sleep(0.05)
        client = Client(root)
        try:
            assert json.loads(client.request("/api/events/info"))["version"] == "8.4.3"
            print(f"API ready in {time.monotonic() - started:.2f}s", flush=True)
            assert not (root.parent / "wrong").exists()
            subprocess.run(command, cwd=root.parent, env=environment, timeout=TIMEOUT, check=True)
            yield client
        finally:
            client.request("/api/shutdown", "PUT")
            assert process.wait(timeout=TIMEOUT) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def check_update(root: Path, archive: Path) -> None:
    """Run the actual worker and relaunch from the same directory with an offline release fixture."""
    from unittest.mock import patch

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from tribler.core import portable_install, portable_release

    version = root / "portable-version.txt"
    tag = version.read_text().strip()
    version.write_text("v0.0.1")
    trackers = root / "My files/trackers.txt"
    trackers.parent.mkdir()
    trackers.write_bytes(PAYLOAD)
    release = portable_release.Release(tag, "https://example.invalid", "sha256:" + hashlib.sha256(
        archive.read_bytes()).hexdigest(), archive.stat().st_size)
    with patch.object(portable_release, "urlopen", return_value=archive.open("rb")):
        work = portable_install.prepare(root, release)
    runner = work / "runner" / portable_install.LAUNCHER
    subprocess.run([runner, "--finish-portable-update", "--server"], cwd=runner.parent, check=True, timeout=120)
    ready = root / "Temp/ready"
    assert ready.exists()
    client = Client(root)
    try:
        assert version.read_text().strip() == tag
        assert not (root / "Temp/update-failed").exists()
        assert trackers.read_bytes() == PAYLOAD
        state = json.loads(client.request("/api/portable-update"))["state"]
        assert state in {"checking", "current", "available", "error"}
        client.verify_download()
    finally:
        client.request("/api/shutdown", "PUT")
        deadline = time.monotonic() + TIMEOUT
        while ready.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not ready.exists()
    print("In-place update, relaunch and resume passed.")


def relocate(root: Path) -> Path:
    # The worker's child may still hold its working directory after removing Temp/ready.
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            return root.rename(root.with_name("Перенос 100%"))
        except PermissionError:
            if sys.platform != "win32" or time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def check_tor(root: Path) -> None:
    binary = root / "Tor/tor" / ("tor.exe" if sys.platform == "win32" else "tor")
    env = os.environ.copy()
    if sys.platform == "linux":
        env["LD_LIBRARY_PATH"] = str(binary.parent)
    output = subprocess.check_output([binary, "--version"], env=env, timeout=TIMEOUT)
    assert b"Tor version" in output
    print(output.splitlines()[0].decode())


def smoke(archive: Path) -> None:
    with tempfile.TemporaryDirectory() as work:
        # Windows runners may expose TEMP via a DOS short name such as RUNNER~1.
        base = Path(work).resolve()
        root = base / "Tribler Portable"
        if sys.platform == "linux":
            with tarfile.open(archive) as package:
                assert all(item.isfile() or item.isdir() for item in package)
                package.extractall(work, filter="data")
            for name in ("tribler", "Maintenance.sh"):
                assert os.access(root / name, os.X_OK)
            subprocess.run([root / "Maintenance.sh", "--help"], check=True, timeout=TIMEOUT)
        else:
            with ZipFile(archive) as package:
                assert not any(name.lower().endswith(".bat") for name in package.namelist())
                package.extractall(work)
            assert all((root / name).is_file() for name in ("Maintenance.cmd", "Maintenance.ps1"))
        check_tor(root)
        for directory in ("Data", "Downloads", "Temp"):
            assert not (root / directory).exists()
        with running(root) as first:
            assert json.loads(first.request("/api/portable-update/tor"))["installed"]
            page = first.request("/ui/").decode()
            assert "<title>Tribler</title>" in page
            assert 'rel="icon" type="image/x-icon" href="./favicon.ico"' in page
            assert first.request("/ui/favicon.ico") == (root / "lib/tribler/ui/dist/favicon.ico").read_bytes()
            asset = re.search(r'src="\./(assets/index-[\w-]+\.js)"', page)
            assert asset and b"StrictBlocked" in first.request("/ui/" + asset[1])
            version = (root / "portable-version.txt").read_text(encoding="ascii").strip()
            assert version.startswith("v") and f'content="{version}"' in page
            platform = "windows" if sys.platform == "win32" else "linux"
            assert f'name="portable-platform" content="{platform}"' in page
            assert json.loads(first.request("/ui/locales/en_US.json"))["StrictAnonymity"]
            assert json.loads(first.request("/ui/locales/ru_RU.json"))["FindingExits"]
            statistics = json.loads(first.request("/api/statistics/tribler"))["tribler_statistics"]
            assert statistics["endpoint_version"] == "0.1.76+portable.6"
            assert statistics["socks5_sessions"]
            assert statistics["tunnel_exits"] >= 0 and statistics["tunnel_peers"] >= 0
            first.add_fixture()
            first.verify_download()
        if sys.platform == "linux":
            subprocess.run([root / "Maintenance.sh", "backup"], check=True, timeout=TIMEOUT)
        identity = (root / "Data/ec_multichain.pem").read_bytes()
        if "--update" in sys.argv:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
            from tribler.core import tor_bundle

            tor_bundle.verify(root)
            tor_bundle.set_enabled(root, False)
            check_update(root, archive)
            assert not (root / "Tor").exists()
            assert (root / "Data/tor-removed").exists()
        moved = relocate(root)
        with running(moved) as second:
            assert (moved / "Data/ec_multichain.pem").read_bytes() == identity
            second.verify_download()
            settings = {"libtorrent": {"download_defaults": {"strict_anonymity": True}}}
            second.request("/api/settings", "POST", json.dumps(settings).encode())
        checkpoint, = (moved / "Data/dlcheckpoints").glob("*.conf")
        saved = checkpoint.read_bytes()
        with running(moved) as strict:
            tasks = json.loads(strict.request("/api/downloads"))
            assert tasks["checkpoints"]["strict_anonymity"]
            assert tasks["checkpoints"]["blocked"] == 1
            assert not tasks["downloads"]
        assert checkpoint.read_bytes() == saved
        assert not root.exists()
        print("Extraction, second launch, shutdown, relocation and resume passed.")


if __name__ == "__main__":
    smoke(Path(sys.argv[1]))
