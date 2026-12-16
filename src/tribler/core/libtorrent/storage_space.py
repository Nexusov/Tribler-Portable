"""Estimate demand separately from free space reported by the filesystem."""
from __future__ import annotations

import errno
import shutil
import stat
import sys
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from tribler.core.libtorrent.download_manager.download import Download


class Reservation(NamedTuple):
    """Snapshot taken on the event loop before querying disks in a worker."""

    source: Path
    target: Path | None
    size: int
    remaining: int


def download_sizes(download: Download) -> tuple[int, int]:
    """Return wanted and outstanding bytes, including before libtorrent starts."""
    status = download.lt_status
    if status and status.total_wanted:
        return status.total_wanted, max(0, status.total_wanted - status.total_wanted_done)

    info = download.tdef.torrent_info
    if info is None:
        return 0, 0
    files = info.files()
    selected = download.config.get_selected_files()
    indices = download.tdef.get_file_indices()
    if selected is not None:
        wanted = set(selected)
        indices = [index for index in indices if index in wanted]
    size = sum(files.file_size(index) for index in indices)
    return size, size


def reservations(downloads: list[Download]) -> list[Reservation]:
    """Include paused downloads and completed files still waiting for a move."""
    result = []
    for download in downloads:
        if download.hidden:
            continue
        size, remaining = download_sizes(download)
        source = download.config.get_dest_dir()
        target = download.config.get_completed_dir()
        if remaining or not size or (target and target != source):
            result.append(Reservation(source, target, size, remaining))
    return result


def volume(path: Path, *, report_denied: bool = False) -> tuple[int, int] | None:
    """Find the device and available bytes without creating the directory."""
    try:
        for folder in (path, *path.parents):
            try:
                entry = folder.stat()
            except FileNotFoundError:
                if folder.is_symlink():
                    return None
                continue
            if not stat.S_ISDIR(entry.st_mode):
                return None
            if sys.platform == "linux":
                # Never fall back to the system disk below an absent removable mount.
                for root in (Path("/media"), Path("/run/media"), Path("/mnt")):
                    if path.is_relative_to(root) and entry.st_dev == root.stat().st_dev:
                        return None
            return entry.st_dev, shutil.disk_usage(folder).free
    except PermissionError:
        if report_denied:
            raise
    except (OSError, ValueError):
        return None
    return None


class MoveCheck(NamedTuple):
    """Result of the final disk check before dispatching a move."""

    status: str = ""
    cross_volume: bool = False
    shortfall: int = 0


def unavailable_status(path: Path, *, source: bool = False) -> str:
    """Distinguish a missing UNC share from a missing local drive."""
    if PureWindowsPath(path).drive.startswith("\\\\"):
        return "network"
    return "source_unavailable" if source else "unavailable"


def check_move(source: Path, target: Path, required: int) -> MoveCheck:
    """Check current capacity just before moving, without charging for renames."""
    origin = volume(source, report_denied=True)
    if origin is None:
        return MoveCheck(unavailable_status(source, source=True))
    destination = volume(target, report_denied=True)
    if destination is None:
        return MoveCheck(unavailable_status(target))
    if origin[0] == destination[0]:
        return MoveCheck()
    shortfall = max(0, required - destination[1])
    return MoveCheck("space" if shortfall else "", True, shortfall)


def move_error_status(code: int, category: str, target: Path) -> str:
    """Classify native Win32 errors separately from portable errno values."""
    if category == "system" and sys.platform == "win32":
        # ERROR_ACCESS_DENIED, WRITE_PROTECT, NETWORK_ACCESS_DENIED
        if code in (5, 19, 65):
            return "denied"
        if code in (80, 183):  # FILE_EXISTS, ALREADY_EXISTS
            return "exists"
        if code in (39, 112):  # HANDLE_DISK_FULL, DISK_FULL
            return "space"
        if code in (53, 64, 67, 1231):  # missing or unreachable network path
            return "network"
        if code in (3, 15, 21, 1167):  # PATH_NOT_FOUND, INVALID_DRIVE, NOT_READY, DEVICE_NOT_CONNECTED
            return unavailable_status(target)
        return "failed"
    if category not in ("generic", "system"):
        return "failed"
    if code in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "denied"
    if code == errno.EEXIST:
        return "exists"
    if code == errno.ENOSPC:
        return "space"
    if code in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
        return "network"
    if code in (errno.ENOENT, errno.ENODEV):
        return unavailable_status(target)
    return "failed"


def space_plan(source: Path, target: Path | None, pending: list[Reservation]) -> dict:
    """Count remaining bytes at the source and full cross-device copies at the target."""
    paths = {source}
    if target:
        paths.add(target)
    for item in pending:
        paths.add(item.source)
        if item.target:
            paths.add(item.target)
    disks = {path: volume(path) for path in paths}
    planned: Counter[int] = Counter()
    incomplete = False
    for item in pending:
        origin = disks[item.source]
        destination = disks.get(item.target) if item.target else None
        if origin:
            planned[origin[0]] += item.remaining
        if destination and (not origin or destination[0] != origin[0]):
            planned[destination[0]] += item.size
        if not item.size:
            incomplete = True

    def summary(disk: tuple[int, int] | None) -> dict[str, int] | None:
        if disk is None:
            return None
        device, free = disk
        return {"free": free, "planned": planned[device]}

    origin = disks[source]
    destination = disks.get(target) if target else None
    return {"destination": summary(origin), "completion": summary(destination),
            "same_volume": bool(origin and destination and origin[0] == destination[0]), "incomplete": incomplete}
