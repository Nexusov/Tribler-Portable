"""Manage a Linux portable installation without an external Python interpreter."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tarfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from tribler.core import portable_release, tor_bundle
from tribler.core.portable_release import PACKAGE, Release

if TYPE_CHECKING:
    from collections.abc import Iterator

LOCK = "instance.lock"
ACTIONS = ("check", "update", "backup", "restore", "clean")
RUNTIME = {"lib", "share", "tribler_source", "tools", "Tor"}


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
    with open(temp / LOCK, "a+b", opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW)) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Quit Tribler and close other maintenance windows first.") from error
        yield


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
            tor_bundle.check_layout(source)
            new = portable_release.stage(release, stage)
            if (source / "Data/tor-removed").is_file() and (new / "Tor").is_dir():
                shutil.rmtree(new / "Tor")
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
        release = portable_release.latest(root)
        current = (root / "portable-version.txt").read_text(encoding="ascii").strip()
        status = f"Latest stable {release.tag}." if release else "No newer stable release."
        print(f"Installed {current}. {status}")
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
