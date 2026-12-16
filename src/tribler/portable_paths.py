"""Path handling for a movable Windows installation."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import IO

    from tribler.tribler_config import TriblerConfigManager


@contextmanager
def atomic_text(path: Path, *, sync: bool = False) -> Iterator[IO[str]]:
    """Keep the last good copy if writing fails or the drive fills up."""
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            yield stream
            if sync:
                stream.flush()
                os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def portable_root(settings: TriblerConfigManager) -> Path | None:
    """Only enable relative checkpoints for the portable Data directory."""
    state = Path(settings.get("state_dir"))
    if state.name == "Data" and (state.parent / "portable.ini").is_file():
        return state.parent
    return None


def portable_path(path: Path | str, root: Path | None) -> str:
    """Keep external destinations absolute, including those on another drive."""
    if root is None or not path:
        return str(path)

    destination = Path(path)
    if destination.is_relative_to(root) and ".." not in destination.parts:
        return str(destination.relative_to(root))
    return str(path)


def configure_portable_paths(config: TriblerConfigManager, root: Path) -> None:
    """Rebase settings before the caller updates state_dir and the IPv8 key paths."""
    if not config.config_file.exists():
        downloads = root / "Downloads"
        downloads.mkdir(exist_ok=True)
        config.set("libtorrent/download_defaults/saveas", str(downloads))
        return

    previous_state = Path(config.get("state_dir"))
    if previous_state.name != "Data" or not previous_state.is_absolute():
        raise ValueError(f"Invalid portable profile. Restore a backup of {config.config_file}")

    def relocate(value: str) -> str:
        if not Path(value).is_absolute():
            return value
        return str(root / portable_path(value, previous_state.parent))

    defaults = config.get("libtorrent/download_defaults")
    config.set("libtorrent/download_defaults/saveas", relocate(defaults.get("saveas", str(root / "Downloads"))))
    config.set("libtorrent/download_defaults/completed_dir", relocate(defaults.get("completed_dir", "")))
    config.set("libtorrent/download_defaults/remembered_completed_dir",
               relocate(defaults.get("remembered_completed_dir", "")))
    config.set("libtorrent/download_defaults/torrent_folder", relocate(defaults.get("torrent_folder", "")))
    config.set("libtorrent/download_defaults/trackers_file", relocate(defaults.get("trackers_file", "")))
    config.set("watch_folder/directory", relocate(config.get("watch_folder/directory")))
    config.set("api/https_certfile", relocate(config.get("api/https_certfile")))
