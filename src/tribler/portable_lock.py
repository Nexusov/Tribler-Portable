"""Cross-process lock shared by the portable launcher and the update worker."""
from __future__ import annotations

import errno
import sys
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


@contextmanager
def instance_lock(temp: Path, timeout: float = 0) -> Iterator[bool]:
    """The worker waits for the old process to release its lock after shutdown."""
    deadline = time.monotonic() + timeout
    with (temp / "instance.lock").open("a+b") as lock:
        while True:
            lock.seek(0)
            try:
                if sys.platform == "win32":
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(0.1)
        yield True
