"""Manage a Linux portable installation without an external Python interpreter."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, NamedTuple
from urllib.request import urlopen

if TYPE_CHECKING:
    from collections.abc import Iterator

REPO = "Nexusov/Tribler-Portable"
PACKAGE = "Tribler Portable"
LOCK = "instance.lock"
ACTIONS = ("check", "update", "backup", "restore", "clean")
RUNTIME = {"lib", "share", "tribler_source", "tools"}
PROFILE = {"Data", "Downloads", "Temp"}


class Release(NamedTuple):
    tag: str
    url: str
    digest: str
    size: int


def require_plain(path: Path) -> None:
    if path.is_symlink() or not (path.is_dir() or path.is_file()):
        raise ValueError(f"Unsupported link or special file in {path}")


def check_root(root: Path) -> None:
    require_plain(root)
    for name in ("portable.ini", "tribler", "portable-version.txt"):
        if (root / name).is_symlink() or not (root / name).is_file():
            raise ValueError("Select a complete Linux portable folder.")


@contextmanager
def profile_lock(root: Path) -> Iterator[None]:
    import fcntl

    temp = root / "Temp"
    temp.mkdir(exist_ok=True)
    require_plain(temp)
    with (temp / LOCK).open("a+b", opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW)) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Quit Tribler and close other maintenance windows first.") from error
        yield


def version(tag: str) -> tuple[int, ...]:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Invalid portable release tag.")
    return tuple(map(int, tag[1:].split(".")))


def latest(root: Path) -> Release | None:
    current = (root / "portable-version.txt").read_text(encoding="ascii").strip()
    with urlopen(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=30) as response:
        metadata = json.load(response)
    if metadata["draft"] or metadata["prerelease"]:
        raise ValueError("Expected a published stable release.")
    tag = metadata["tag_name"]
    if version(tag) <= version(current):
        print(f"Installed {current}. No newer stable release.")
        return None

    name = f"Tribler-Portable-{tag[1:]}-linux-x86_64.tar.gz"
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    assets = [item for item in metadata["assets"] if item["name"] == name]
    if len(assets) != 1 or assets[0]["browser_download_url"] != url:
        raise ValueError("Missing or unexpected Linux release archive.")
    asset = assets[0]
    if not re.fullmatch("sha256:[0-9a-f]{64}", asset["digest"]):
        raise ValueError("Missing SHA-256 digest.")
    print(f"Installed {current}. Latest stable {tag}.")
    return Release(tag, url, asset["digest"], asset["size"])


def download(release: Release, destination: Path) -> None:
    if shutil.disk_usage(destination.parent).free < release.size:
        raise ValueError("Insufficient free space on the portable drive.")
    digest = hashlib.sha256()
    with urlopen(release.url, timeout=300) as response, destination.open("xb") as stream:
        while chunk := response.read(1024 * 1024):
            stream.write(chunk)
            digest.update(chunk)
    if destination.stat().st_size != release.size or "sha256:" + digest.hexdigest() != release.digest:
        raise ValueError("Download failed SHA-256 verification.")


def unpack(archive: Path, stage: Path, tag: str) -> Path:
    seen: set[PurePosixPath] = set()
    with tarfile.open(archive, "r:gz") as package:
        for member in package:
            path = PurePosixPath(member.name)
            if (not path.parts or path.parts[0] != PACKAGE or ".." in path.parts or "\\" in member.name
                    or (len(path.parts) > 1 and path.parts[1] in PROFILE)
                    or not (member.isdir() or member.isfile()) or path in seen):
                raise ValueError("Unexpected entry in the release archive.")
            seen.add(path)
        if sum(item.size for item in package.getmembers()) > shutil.disk_usage(stage).free:
            raise ValueError("Insufficient free space to extract the release.")
        package.extractall(stage, filter="data")

    root = stage / PACKAGE
    check_root(root)
    if (root / "portable-version.txt").read_text(encoding="ascii").strip() != tag:
        raise ValueError("Package version mismatch.")
    if not os.access(root / "tribler", os.X_OK):
        raise ValueError("The new Tribler binary cannot run from this drive.")
    return root


def copy_item(source: Path, destination: Path) -> None:
    require_plain(source)
    if source.is_file():
        if destination.exists():
            raise ValueError(f"Conflicting package file {source.name}")
        shutil.copy2(source, destination)
        return
    destination.mkdir(mode=0o700)
    for item in source.iterdir():
        copy_item(item, destination / item.name)


def copy_profile(source: Path, destination: Path, *, updating: bool) -> None:
    for item in source.iterdir():
        if item.name == "Temp":
            continue
        target = destination / item.name
        if updating and (item.name in RUNTIME or (target.is_file() and item.is_file())):
            continue
        copy_item(item, target)
    if updating:
        ffmpeg = source / "tools/ffmpeg"
        target = destination / "tools/ffmpeg"
        if ffmpeg.exists() and not target.exists():
            require_plain(ffmpeg.parent)
            target.parent.mkdir(exist_ok=True)
            copy_item(ffmpeg, target)


def create_copy(source: Path, parent: Path, label: str, release: Release | None = None) -> None:
    target = parent / f"{PACKAGE} {label}"
    if target.exists() or target.is_symlink():
        raise ValueError(f"Move the existing {target.name} folder first.")
    with TemporaryDirectory(prefix=".tribler-maint-", dir=parent) as temp:
        stage = Path(temp)
        if release:
            archive = stage / "release.tar.gz"
            download(release, archive)
            new = unpack(archive, stage, release.tag)
        else:
            new = stage / PACKAGE
            new.mkdir()
        new.chmod(0o700)
        copy_profile(source, new, updating=release is not None)
        new.rename(target)
    print(f"Created {target}. Keep it private and run only one copy at a time.")


def clean(root: Path) -> None:
    for item in (root / "Temp").iterdir():
        if item.name != LOCK:
            require_plain(item)
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()


def run(root: Path, action: str, backup: Path | None) -> None:
    check_root(root)
    if action in ("check", "update"):
        release = latest(root)
        if action == "update" and release:
            with profile_lock(root):
                create_copy(root, root.parent, release.tag, release)
        return

    with profile_lock(root):
        if action == "clean":
            clean(root)
            return
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if action == "backup":
            create_copy(root, root.parent, f"backup {timestamp}")
            return

        if backup is None:
            raise ValueError("Specify the backup folder after restore.")
        check_root(backup)
        source = backup.resolve()
        if root.is_relative_to(source) or source.is_relative_to(root):
            raise ValueError("Select a separate backup folder.")
        with profile_lock(source):
            create_copy(source, root.parent, f"restored {timestamp}")


def main(root: Path, args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="./Maintenance.sh", description="Tribler Portable maintenance")
    parser.add_argument("action", choices=ACTIONS, help="Quit Tribler first. Copies include local downloads.")
    parser.add_argument("backup", type=Path, nargs="?", help="Linux portable backup folder for restore")
    options = parser.parse_args(args)
    if options.backup and options.action != "restore":
        parser.error("Only restore accepts a backup folder.")
    try:
        run(root, options.action, options.backup)
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError, EOFError) as error:
        print(f"Maintenance stopped. {error}", file=sys.stderr)
        return 1
    return 0
