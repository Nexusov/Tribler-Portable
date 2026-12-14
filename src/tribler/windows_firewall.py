"""Offer Windows Firewall setup before the first interactive portable session binds sockets."""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
from pathlib import Path

from tribler.portable_paths import atomic_text

SKIPPED = 10
logger = logging.getLogger(__name__)


def policy_stamp() -> int | None:
    """Use the last write time only to invalidate the cache. Windows evaluates the actual rules."""
    import winreg

    key = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as rules:
            return winreg.QueryInfoKey(rules)[2]
    except OSError:
        return None


def run_offer(root: Path) -> int:
    import win32api

    shell = Path(win32api.GetSystemDirectory()) / "WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-File", str(root / "Maintenance.ps1"),
         "-Action", "FirewallOffer"],
        cwd=shell.parent, creationflags=subprocess.CREATE_NO_WINDOW, check=False,
    ).returncode


def offer(root: Path) -> None:
    """Remember a declined offer for this computer and path without storing either in the profile."""
    scope = os.environ.get("COMPUTERNAME", "") + "\0" + os.path.normcase(root)
    identity = hashlib.sha256(scope.encode("utf-8")).hexdigest()
    marker = root / "Data" / "firewall-check"
    try:
        stamp = policy_stamp()
        if marker.is_file():
            with marker.open("rb") as stream:
                last = stream.read(128)
            if last == identity.encode() or (stamp is not None and last == f"{identity} {stamp}".encode()):
                return

        result = run_offer(root)
        if result not in (0, SKIPPED):
            logger.warning("Windows Firewall setup unavailable (exit %s)", result)
            return

        marker.parent.mkdir(exist_ok=True)
        with atomic_text(marker) as output:
            output.write(identity if result == SKIPPED else f"{identity} {policy_stamp()}")
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("Windows Firewall setup unavailable: %s", error)
