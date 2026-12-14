"""Install the optional Tor runtime from a pinned Tor Project Expert Bundle."""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
from collections.abc import Callable
from pathlib import Path
from time import monotonic
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.request import urlopen


class Bundle(NamedTuple):
    """Pinned archive and the subset shipped with the portable application."""

    os: str
    size: int
    sha256: str
    contents: str
    files: set[str]


# Archive digests from https://dist.torproject.org/torbrowser/16.0.4/sha256sums-signed-build.txt
VERSION = "16.0.4"
COMMON = {"data/geoip", "data/geoip6", "docs/libevent.txt", "docs/openssl.txt", "docs/tor.txt"}
WINDOWS = Bundle("windows", 23887396,
                 "a604c095282582fb7a466a47c945715f0ea148cbe8bbfe71a070970c702dbbd9",
                 "f0e6a0b78864f7e15423d7c9603b1156ed3da2af16fa45393344d93c7d96e8dc",
                 COMMON | {"docs/zlib.txt", "tor/tor.exe"})
LINUX = Bundle("linux", 33873831,
               "a5ac5838df392c793e98170ff86b4de01d85e9ac11a6471e5c8b6b60c83fc6c7",
               "5155df3262eda90674da0dfae6f31e62aed6ef0ca366716e0fd8d138333c4545",
               COMMON | {"tor/tor", "tor/libcrypto.so.3", "tor/libevent-2.1.so.7", "tor/libssl.so.3"})
BUNDLE = WINDOWS if sys.platform == "win32" else LINUX
SOCKET_TIMEOUT = 20
DOWNLOAD_TIMEOUT = 180
CHUNK_SIZE = 256 * 1024


def executable(root: Path) -> Path:
    return root / "Tor/tor" / ("tor.exe" if BUNDLE.os == "windows" else "tor")


def installed(root: Path) -> bool:
    return executable(root).is_file()


def check_layout(root: Path) -> None:
    """Refuse to replace or remove foreign files, including links and junctions."""
    folder = root / "Tor"
    if folder.is_symlink() or folder.is_junction() or (folder.exists() and not folder.is_dir()):
        raise ValueError("The Tor folder must be a local directory.")
    if not folder.exists():
        return
    for item in folder.iterdir():
        if item.name not in {"tor", "docs", "data"} or item.is_symlink() or item.is_junction() or not item.is_dir():
            raise ValueError("Unexpected item in the Tor folder.")
        for path in item.iterdir():
            if path.relative_to(folder).as_posix() not in BUNDLE.files or path.is_symlink() or not path.is_file():
                raise ValueError("Unexpected file in the Tor folder.")


def verify(root: Path) -> None:
    """Check the ordered list of raw SHA-256 digests before running Tor."""
    check_layout(root)
    digest = hashlib.sha256()
    for name in sorted(BUNDLE.files):
        with (root / "Tor" / name).open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    if digest.hexdigest() != BUNDLE.contents or not os.access(executable(root), os.X_OK):
        raise ValueError("The Tor files failed verification.")


def _download(path: Path, stopping: Callable[[], bool] | None) -> None:
    asset = f"torbrowser/{VERSION}/tor-expert-bundle-{BUNDLE.os}-x86_64-{VERSION}.tar.gz"
    deadline = monotonic() + DOWNLOAD_TIMEOUT
    try:
        response = urlopen(f"https://dist.torproject.org/{asset}", timeout=SOCKET_TIMEOUT)
    except HTTPError as error:
        # Older builds move to the Tor Project archive.
        if error.code not in (404, 410):
            raise
        error.close()
        response = urlopen(f"https://archive.torproject.org/tor-package-archive/{asset}", timeout=SOCKET_TIMEOUT)
    digest = hashlib.sha256()
    with response, path.open("xb") as output:
        while chunk := response.read1(CHUNK_SIZE):
            if stopping and stopping():
                raise InterruptedError("Tribler is closing")
            if monotonic() >= deadline:
                raise TimeoutError("Tor download timed out.")
            if output.tell() + len(chunk) > BUNDLE.size:
                raise ValueError("Unexpected Tor download size.")
            digest.update(chunk)
            output.write(chunk)
    if path.stat().st_size != BUNDLE.size or digest.hexdigest() != BUNDLE.sha256:
        raise ValueError("The Tor download failed verification.")


def install(root: Path, stopping: Callable[[], bool] | None = None) -> None:
    """Expose the runtime only after both archive and extracted files are verified."""
    check_layout(root)
    folder = root / "Tor"
    if installed(root):
        verify(root)
        return
    with tempfile.TemporaryDirectory(dir=root, prefix=".tor-") as temp:
        stage = Path(temp)
        archive = stage / "bundle.tar.gz"
        _download(archive, stopping)
        with tarfile.open(archive, "r|gz") as bundle:
            for entry in bundle:
                if entry.name not in BUNDLE.files or not entry.isfile():
                    continue
                target = stage / "Tor" / entry.name
                target.parent.mkdir(parents=True, exist_ok=True)
                source = bundle.extractfile(entry)
                if source is None:
                    raise ValueError("Missing file contents in the Tor archive.")
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
        executable(stage).chmod(0o755)
        verify(stage)
        if folder.exists():
            remove(root)
        (stage / "Tor").rename(folder)


def remove(root: Path) -> None:
    check_layout(root)
    folder = root / "Tor"
    if folder.exists():
        with tempfile.TemporaryDirectory(dir=root, prefix=".tor-") as temp:
            folder.rename(Path(temp) / "Tor")


def enabled(root: Path) -> bool:
    return installed(root) and not (root / "Data/tor-removed").is_file()


def set_enabled(root: Path, enable: bool, stopping: Callable[[], bool] | None = None) -> None:
    """Keep the user's choice across upgrades, including manual profile transfers."""
    marker = root / "Data/tor-removed"
    if enable:
        install(root, stopping)
        marker.unlink(missing_ok=True)
        return
    remove(root)
    marker.touch()


if __name__ == "__main__":
    install(Path(sys.argv[1]))
