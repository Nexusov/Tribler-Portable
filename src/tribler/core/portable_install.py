"""Hand a verified portable package to a detached copy of the running launcher."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

from tribler.core import tor_bundle
from tribler.core.portable_release import PACKAGE, WINDOWS, stage, version
from tribler.portable_lock import instance_lock

if TYPE_CHECKING:
    from collections.abc import Callable
    from urllib.request import OpenerDirector

    from tribler.core.portable_release import Release

LAUNCHER = "Tribler.exe" if WINDOWS else "tribler"
RUNTIME_DIRS = {"lib", "tribler_source", "share", "Tor"}
RUNTIME_FILES = {LAUNCHER, "portable-version.txt", "portable.ini", "LICENSE.txt", "README.md", "frozen_application_license.txt",
                 "Maintenance.cmd", "Maintenance.ps1", "Firewall.ps1", "Maintenance.sh", "tribler.icns",
                 "libtorrent-LICENSE.txt"}
LOCK_TIMEOUT = 60
START_TIMEOUT = 90
logger = logging.getLogger(__name__)


def check_package(root: Path, incoming: Path) -> None:
    """Never replace a profile, custom folder or portable.ini with archive contents."""
    installed = (root / "portable-version.txt").read_text(encoding="ascii").strip()
    target = (incoming / "portable-version.txt").read_text(encoding="ascii").strip()
    if version(target) <= version(installed):
        raise ValueError("This update is no longer newer.")
    if not (incoming / LAUNCHER).is_file() or not (incoming / "lib/library.zip").is_file():
        raise ValueError("Incomplete portable package.")
    for item in incoming.iterdir():
        name = item.name
        directory = name in RUNTIME_DIRS
        if not directory and name not in RUNTIME_FILES and not (WINDOWS and name.endswith(".dll")):
            raise ValueError("Unexpected portable component.")
        current = root / name
        if name == "Tor":
            tor_bundle.check_layout(root)
        if (item.is_dir() != directory or item.is_symlink() or item.is_junction()
                or current.is_symlink() or current.is_junction()
                or (current.exists() and current.is_dir() != directory)):
            raise ValueError("A local item conflicts with the update.")


def prepare(root: Path, release: Release, progress: Callable[[int, int], None] | None = None,
            *, opener: OpenerDirector | None = None) -> Path:
    """Keep downloads online until verification, extraction and worker setup all succeed."""
    temp = root / "Temp"
    if temp.is_symlink() or temp.is_junction():
        raise ValueError("The update must stay in the portable folder.")
    work = Path(tempfile.mkdtemp(dir=temp, prefix="update-"))
    try:
        incoming = stage(release, work, progress, opener=opener)
        check_package(root, incoming)
        # Windows locks loaded DLLs. Run the replacement from an independent copy.
        runner = work / "runner"
        shutil.copytree(root / "lib", runner / "lib", symlinks=True)
        for path in [root / LAUNCHER, root / "portable-version.txt", *root.glob("*.dll")]:
            shutil.copy2(path, runner / path.name)
        return work
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _start(directory: Path, server: bool, *args: str) -> subprocess.Popen:
    command = [str(directory / LAUNCHER), *args]
    if server:
        command.append("--server")
    return subprocess.Popen(command, cwd=directory, start_new_session=not WINDOWS)


def handoff(work: Path) -> None:
    """Called after the database and torrent checkpoints have been closed."""
    _start(work / "runner", "--server" in sys.argv, "--finish-portable-update")


def restore(moves: list[tuple[Path, Path]]) -> None:
    """Reverse only successful renames, in reverse order."""
    try:
        for source, target in reversed(moves):
            target.rename(source)
    except OSError as error:
        raise RuntimeError("Rollback interrupted. The previous files are in Temp.") from error


def _retire(source: Path, destination: Path) -> None:
    # Windows may keep DLLs mapped briefly after the old process releases the lock.
    deadline = time.monotonic() + 3
    while True:
        try:
            source.rename(destination)
            return
        except PermissionError:
            if not WINDOWS or time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def swap(root: Path, work: Path) -> list[tuple[Path, Path]]:
    """Move program files on the same volume, publishing the launcher last."""
    incoming = work / PACKAGE
    check_package(root, incoming)
    previous = work / "previous"
    previous.mkdir()
    skip = {"portable.ini"}
    if (root / "Data/tor-removed").is_file():
        skip.add("Tor")
    names = sorted((p.name for p in incoming.iterdir() if p.name not in skip), key=lambda n: n == LAUNCHER)
    moves = []
    try:
        for name in reversed(names):
            old = root / name
            if old.exists():
                _retire(old, previous / name)
                moves.append((old, previous / name))
        for name in names:
            (incoming / name).rename(root / name)
            moves.append((incoming / name, root / name))
    except OSError:
        restore(moves)
        raise
    return moves


def _wait_for_start(process: subprocess.Popen, ready: Path) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline and process.poll() is None:
        if ready.is_file():
            return
        time.sleep(0.2)


def finish(runner: Path, *, server: bool) -> None:
    """Only the temporary worker can update its own enclosing portable installation."""
    work = runner.parent
    temp = work.parent
    root = temp.parent
    if (runner.name != "runner" or not work.name.startswith("update-") or temp.name != "Temp"
            or not (root / "portable.ini").is_file()):
        raise ValueError("Invalid portable update folder.")
    with instance_lock(temp, LOCK_TIMEOUT) as acquired:
        if not acquired or (temp / "ready").exists():
            return
        if (runner / "portable-version.txt").read_bytes() != (root / "portable-version.txt").read_bytes():
            return
        try:
            moves = swap(root, work)
        except (ValueError, OSError):
            logger.exception("Could not install update")
            moves = []

    if moves:
        try:
            process = _start(root, server)
            _wait_for_start(process, temp / "ready")
            if (temp / "ready").is_file():
                (work / "complete").touch()
                return
            if process.poll() is None:
                return  # Keep the rollback files during a slow launch.
        except OSError:
            logger.exception("Could not start new version")
        with instance_lock(temp) as acquired:
            if not acquired:
                return
            restore(moves)

    (temp / "update-failed").touch()
    (work / "complete").touch()
    _start(root, server)


def clean_completed(temp: Path) -> None:
    """The worker cannot remove its own loaded files on Windows."""
    if temp.is_symlink() or temp.is_junction():
        return
    for work in temp.glob("update-*"):
        if (not work.is_symlink() and not work.is_junction() and (work / "complete").is_file()
                and (work / "runner" / LAUNCHER).is_file()):
            shutil.rmtree(work, ignore_errors=True)
