"""Check loopback transfer and resume. Run with CPython 3.12 x64 and a portable lib directory."""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import libtorrent as lt

MIB = 1024 * 1024
PIECE_SIZE = MIB // 4
TOTAL = 32 * MIB
INTERRUPT = 8 * MIB
TIMEOUT = 60
HOST = "127.0.0.1"
FILE_NAME = "transfer.bin"


def local_session() -> lt.session:
    """Only allow local TCP peers, with no external discovery or port mapping."""
    return lt.session({
        "listen_interfaces": f"{HOST}:0",
        "outgoing_interfaces": HOST,
        "enable_dht": False,
        "enable_lsd": False,
        "enable_upnp": False,
        "enable_natpmp": False,
        "enable_outgoing_utp": False,
        "enable_incoming_utp": False,
        # Match the disk settings for normal transfers in DownloadManager.create_session.
        "disk_write_mode": 1,
        "disk_io_write_mode": 2,
        "mmap_file_size_cutoff": 0,
        "alert_mask": lt.alert.category_t.storage_notification | lt.alert.category_t.status_notification,
    })


def make_seed(root: Path) -> lt.torrent_info:
    """Use distinct pieces so reordered or repeated writes cannot pass the comparison."""
    source = root / FILE_NAME
    with source.open("wb") as stream:
        for index in range(TOTAL // PIECE_SIZE):
            stream.write(hashlib.shake_256(str(index).encode()).digest(PIECE_SIZE))
    storage = lt.file_storage()
    storage.add_file(FILE_NAME, TOTAL)
    torrent = lt.create_torrent(storage, PIECE_SIZE)
    torrent.set_priv(True)
    lt.set_piece_hashes(torrent, str(root))
    return lt.torrent_info(torrent.generate())


def add(session: lt.session, params: lt.add_torrent_params, root: Path) -> lt.torrent_handle:
    params.save_path = str(root)
    params.flags &= ~(lt.torrent_flags.paused | lt.torrent_flags.auto_managed | lt.torrent_flags.no_verify_files)
    return session.add_torrent(params)


def wait_for_bytes(handle: lt.torrent_handle, target: int) -> None:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        status = handle.status()
        if status.errc.value():
            raise RuntimeError(status.errc.message())
        if status.total_done == target and status.state in (status.downloading, status.finished, status.seeding):
            return
        time.sleep(0.01)
    raise TimeoutError(f"{status.state}, expected {target} verified bytes, got {status.total_done}")


def checkpoint(session: lt.session, handle: lt.torrent_handle) -> bytes:
    # A pause request is asynchronous. A premature checkpoint may omit recent pieces.
    handle.pause()
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        session.wait_for_alert(100)
        for alert in session.pop_alerts():
            if isinstance(alert, lt.torrent_paused_alert):
                handle.save_resume_data(lt.save_resume_flags_t.flush_disk_cache | lt.save_resume_flags_t.save_info_dict)
            if isinstance(alert, lt.save_resume_data_failed_alert):
                raise RuntimeError(alert.message())
            if isinstance(alert, lt.save_resume_data_alert):
                return lt.write_resume_data_buf(alert.params)
    raise TimeoutError("No resume data received")


def partial_download(root: Path, torrent: lt.torrent_info, peer: tuple[str, int]) -> bytes:
    session = local_session()
    params = lt.add_torrent_params()
    params.ti = torrent
    # Stop at an exact piece boundary regardless of local disk and network speed.
    params.piece_priorities = [4 if offset < INTERRUPT else 0 for offset in range(0, TOTAL, PIECE_SIZE)]
    handle = add(session, params, root)
    wait_for_bytes(handle, 0)
    handle.connect_peer(peer)
    wait_for_bytes(handle, INTERRUPT)
    return checkpoint(session, handle)


def resume_download(root: Path, saved: bytes, peer: tuple[str, int]) -> float:
    session = local_session()
    params = lt.read_resume_data(saved)
    if sum(params.have_pieces) * PIECE_SIZE != INTERRUPT:
        raise AssertionError("Incomplete checkpoint")
    params.peers = []
    params.piece_priorities = [4] * (TOTAL // PIECE_SIZE)
    handle = add(session, params, root)
    wait_for_bytes(handle, INTERRUPT)
    started = time.monotonic()
    handle.connect_peer(peer)
    wait_for_bytes(handle, TOTAL)
    elapsed = time.monotonic() - started
    checkpoint(session, handle)
    return elapsed


def run(root: Path) -> None:
    session = local_session()
    params = lt.add_torrent_params()
    params.ti = make_seed(root)
    seeder = add(session, params, root)
    wait_for_bytes(seeder, TOTAL)
    peer = (HOST, session.listen_port())
    target = root / "Downloads"
    target.mkdir()
    saved = partial_download(target, params.ti, peer)
    with (target / FILE_NAME).open("rb") as partial, (root / FILE_NAME).open("rb") as source:
        if partial.read(INTERRUPT) != source.read(INTERRUPT):
            raise AssertionError("Partial download differs from original")
    moved = target.rename(root / "Moved 100%")
    elapsed = resume_download(moved, saved, peer)
    if not filecmp.cmp(root / FILE_NAME, moved / FILE_NAME, shallow=False):
        raise AssertionError("Resumed download differs from original")
    print(f"libtorrent {lt.__version__}: restored {INTERRUPT // MIB} MiB, verified {TOTAL // MIB} MiB, "
          f"resumed loopback transfer {(TOTAL - INTERRUPT) / MIB / elapsed:.2f} MiB/s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lib", type=Path, help="Path to the extracted package's lib directory")
    lib = parser.parse_args().lib.resolve()
    if not (lib / "libtorrent").is_dir():
        parser.error("Expected a lib directory containing libtorrent")
    sys.path.insert(0, str(lib))
    import libtorrent as lt

    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
