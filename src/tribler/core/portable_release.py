"""Fetch and verify stable Tribler Portable archives for the current platform."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tarfile
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryFile
from time import monotonic
from typing import TYPE_CHECKING, NamedTuple
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import BinaryIO
    from urllib.request import OpenerDirector

REPO = "Nexusov/Tribler-Portable"
PACKAGE = "Tribler Portable"
WINDOWS = sys.platform == "win32"
RESERVED = {"data", "downloads", "temp", "tools"}
CHUNK_SIZE = 1024 * 1024
METADATA_LIMIT = 1024 * 1024
METADATA_TIMEOUT = 12
DOWNLOAD_TIMEOUT = 10 * 60


class IncompleteDownload(ValueError):
    """A closed connection left fewer bytes than the release advertised."""


class Release(NamedTuple):
    """Stable release and platform asset selected from the project's GitHub metadata."""

    tag: str
    url: str
    digest: str
    size: int


def version(tag: str) -> tuple[int, ...]:
    """Compare release numbers numerically. Legacy upstream tags are not portable releases."""
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Invalid portable release tag.")
    return tuple(map(int, tag[1:].split(".")))


def _chunks(url: str, limit: int, *, socket_timeout: int, total_timeout: int,
            opener: OpenerDirector | None) -> Iterator[bytes]:
    """Bound both idle sockets and streams that keep a connection alive by trickling bytes."""
    deadline = monotonic() + total_timeout
    received = 0
    open_url = opener.open if opener else urlopen
    with open_url(url, timeout=socket_timeout) as response:
        content_type = getattr(response, "headers", {}).get("Content-Type", "")
        if content_type.partition(";")[0].strip().lower() == "text/html":
            raise ConnectionError("GitHub returned an HTML page.")
        while monotonic() < deadline:
            # read() could wait indefinitely for a whole chunk on a slow connection.
            chunk = response.read1(CHUNK_SIZE)
            if monotonic() >= deadline:
                break
            if not chunk:
                if getattr(response, "length", None):
                    raise IncompleteDownload("GitHub response ended early.")
                return
            if not received and chunk.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
                raise ConnectionError("GitHub returned an HTML page.")
            received += len(chunk)
            if received > limit:
                raise ValueError("Unexpected release size.")
            yield chunk
    raise TimeoutError("GitHub response exceeded the time limit.")


def latest(root: Path, *, opener: OpenerDirector | None = None) -> Release | None:
    """Only offer an update if GitHub published a complete asset for this platform."""
    current = version((root / "portable-version.txt").read_text(encoding="ascii").strip())
    url = f"https://api.github.com/repos/{REPO}/releases/latest"
    chunks = _chunks(url, METADATA_LIMIT, socket_timeout=10, total_timeout=METADATA_TIMEOUT, opener=opener)
    metadata = json.loads(b"".join(chunks))
    if metadata["draft"] is not False or metadata["prerelease"] is not False:
        raise ValueError("Expected a published stable release.")
    tag = metadata["tag_name"]
    if version(tag) <= current:
        return None

    suffix = "win-x64.zip" if WINDOWS else "linux-x86_64.tar.gz"
    name = f"Tribler-Portable-{tag[1:]}-{suffix}"
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    assets = [item for item in metadata["assets"] if item["name"] == name]
    if len(assets) != 1 or assets[0]["browser_download_url"] != url:
        raise ValueError("Missing or unexpected release archive.")
    size, digest = assets[0]["size"], assets[0]["digest"]
    if type(size) is not int or size <= 0:
        raise ValueError("Invalid release size.")
    if not isinstance(digest, str) or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise ValueError("Invalid SHA-256 digest.")
    return Release(tag, url, digest, size)


def _download(release: Release, stream: BinaryIO, progress: Callable[[int, int], None] | None,
              opener: OpenerDirector | None) -> None:
    digest = hashlib.sha256()
    for chunk in _chunks(release.url, release.size, socket_timeout=20, total_timeout=DOWNLOAD_TIMEOUT, opener=opener):
        stream.write(chunk)
        digest.update(chunk)
        if progress is not None:
            progress(stream.tell(), release.size)
    if stream.tell() != release.size:
        raise IncompleteDownload("GitHub download ended early.")
    if "sha256:" + digest.hexdigest() != release.digest:
        raise ValueError("Download failed SHA-256 verification.")
    stream.seek(0)


def _safe_part(part: str) -> bool:
    if not part or part in {".", ".."} or "\\" in part or "\0" in part:
        return False
    if not WINDOWS:
        return True
    # Reject stream names, short aliases, devices and names normalized by Win32.
    return (not part.endswith((" ", ".")) and not PureWindowsPath(part).is_reserved()
            and not re.search(r'[<>:"|?*\x00-\x1f]|~[0-9]', part))


def _entries(package: ZipFile | tarfile.TarFile) -> Iterator[tuple[str, int, bool]]:
    if isinstance(package, ZipFile):
        for entry in package.infolist():
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG):
                raise ValueError("Unexpected entry in the release ZIP.")
            yield entry.orig_filename, entry.file_size, entry.is_dir()
        return

    for member in package:
        if not (member.isdir() or member.isfile()):
            raise ValueError("Unexpected entry in the release tarball.")
        yield member.name, member.size, member.isdir()


def _validate(package: ZipFile | tarfile.TarFile, work: Path) -> None:
    seen: set[tuple[str, ...]] = set()
    files: set[tuple[str, ...]] = set()
    directories: set[tuple[str, ...]] = set()
    total = 0
    for name, size, directory in _entries(package):
        parts = tuple(name.removesuffix("/").split("/"))
        if (parts[0] != PACKAGE or not all(map(_safe_part, parts))
                or (len(parts) == 1 and not directory)
                or (len(parts) > 1 and parts[1].casefold() in RESERVED)):
            raise ValueError("Unexpected path in the release archive.")
        key = tuple(map(str.casefold, parts)) if WINDOWS else parts
        parents = {key[:index] for index in range(1, len(key))}
        if key in seen or files.intersection(parents) or (not directory and key in directories):
            raise ValueError("Conflicting paths in the release archive.")
        seen.add(key)
        directories.update(parents)
        if not directory:
            files.add(key)
        total += size
    required = {"tribler.exe" if WINDOWS else "tribler", "portable.ini", "portable-version.txt", "lib/library.zip"}
    if not required.issubset({"/".join(path[1:]) for path in files}):
        raise ValueError("Incomplete portable release.")
    if total > shutil.disk_usage(work).free:
        raise OSError("Insufficient free space to extract the release.")


def stage(release: Release, work: Path, progress: Callable[[int, int], None] | None = None,
          *, opener: OpenerDirector | None = None) -> Path:
    """Extract a verified release into a private work directory, never over the running app."""
    root = work / PACKAGE
    if root.exists() or root.is_symlink():
        raise ValueError("Staging folder is already in use.")
    if shutil.disk_usage(work).free < release.size:
        raise OSError("Insufficient free space on the portable drive.")
    with TemporaryFile(dir=work) as stream:
        _download(release, stream, progress, opener)
        try:
            if WINDOWS:
                with ZipFile(stream) as archive:
                    _validate(archive, work)
                    archive.extractall(work)
            else:
                with tarfile.open(fileobj=stream, mode="r:gz") as tar:
                    _validate(tar, work)
                    tar.extractall(work, filter="data")
        except (BadZipFile, tarfile.TarError, EOFError) as error:
            raise ValueError("Invalid portable release archive.") from error

    if (root / "portable-version.txt").read_text(encoding="ascii").strip() != release.tag:
        raise ValueError("Package version mismatch.")
    if not WINDOWS and not os.access(root / "tribler", os.X_OK):
        raise ValueError("The new Tribler binary cannot run from this drive.")
    return root
