"""Short parallel introduction walks and recent contacts for tunnel discovery."""
from __future__ import annotations

import json
import logging
import time
from ipaddress import IPv4Address
from random import choice, shuffle
from typing import TYPE_CHECKING

from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT, PEER_FLAG_RELAY

from tribler.portable_paths import atomic_text

if TYPE_CHECKING:
    from pathlib import Path

    from tribler.core.tunnel.community import TriblerTunnelCommunity

CONTACT_LIMIT = 12
HISTORY_TTL = 6 * 60 * 60
SEARCH_SECONDS = 60
RETRY_PAUSE = 45
RETRY_BURST = 15
STEP_INTERVAL = 0.5
PARALLEL_WALKS = 2
RETRY_INTERVAL = 8
MAX_HISTORY_BYTES = 4096

Address = tuple[str, int]
logger = logging.getLogger(__name__)


def public_address(host: str, port: int) -> bool:
    """Only keep numeric, public IPv4 endpoints as hints between sessions."""
    if not isinstance(host, str) or not isinstance(port, int) or not 0 < port <= 65535:
        return False
    try:
        ip = IPv4Address(host)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast


class ExitDiscovery:
    """Contacts can suggest an introduction, never a trusted route."""

    def __init__(self, overlay: TriblerTunnelCommunity, path: Path | None) -> None:
        self.overlay = overlay
        self.path = path
        self.contacts: dict[Address, int] = {}
        self.deadline = time.monotonic() + SEARCH_SECONDS
        self.waiting = False
        self.recent: dict[Address, float] = {}
        if path is not None:
            self._load(path)

    def _load(self, path: Path) -> None:
        try:
            if not path.is_file() or path.stat().st_size > MAX_HISTORY_BYTES:
                return
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return
        if not isinstance(rows, list):
            return
        now = int(time.time())
        for row in rows[-CONTACT_LIMIT:]:
            if not isinstance(row, list) or len(row) != 3:
                continue
            seen, host, port = row
            if isinstance(seen, int) and 0 <= now - seen < HISTORY_TTL and public_address(host, port):
                self.contacts[host, port] = seen
        if len(self.contacts) != len(rows):
            self._save()

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            with atomic_text(self.path) as output:
                json.dump([[seen, *addr] for addr, seen in self.contacts.items()], output)
        except OSError as error:
            logger.warning("Cannot save recent tunnel contacts: %s", error)

    def remember(self, circuit_id: int) -> None:
        """Save the confirmed exit and the relay which introduced it, without keys or circuit IDs."""
        if self.path is None or not self.overlay.engine:
            return
        circuits = self.overlay.engine.get_tunnel_statistics()["circuits"]
        for circuit in circuits:
            if circuit.circuit_id == circuit_id and circuit.circuit_type == "Data" and circuit.state == "Ready":
                if circuit.hops and circuit.hops[-1].is_verified:
                    self._remember_exit(bytes(circuit.hops[-1].mid))
                return

    def _remember_exit(self, mid: bytes) -> None:
        overlay = self.overlay
        exit_peer = next((p for p, flags in overlay.candidates.items()
                          if PEER_FLAG_EXIT_BT in flags and p.mid == mid), None)
        if not exit_peer:
            return
        contacts = [p.address for p, flags in overlay.candidates.items()
                    if PEER_FLAG_RELAY in flags and exit_peer.address in overlay.network.get_introductions_from(p)]
        now = int(time.time())
        for address in [*contacts[:1], exit_peer.address]:
            if public_address(*address):
                self.contacts.pop(address, None)
                self.contacts[address] = now
        recent = list(self.contacts.items())[-CONTACT_LIMIT:]
        self.contacts = {addr: seen for addr, seen in recent if now - seen < HISTORY_TTL}
        self._save()

    def set_waiting(self, waiting: bool) -> None:
        if waiting and not self.waiting:
            self.deadline = time.monotonic() + SEARCH_SECONDS
        self.waiting = waiting

    def _retry_contact(self, known: set[Address]) -> Address | None:
        """Recheck a recent route after the startup probes, without assuming it still works."""
        now = time.time()
        missing = [addr for addr, seen in self.contacts.items()
                   if addr not in known and addr not in self.recent and 0 <= now - seen < HISTORY_TTL]
        return choice(missing) if missing else None

    def step(self) -> None:
        """Explore two independent sets of introductions, then fall back to the normal walk."""
        if not self.overlay.endpoint.is_open():
            return
        now = time.monotonic()
        retry = now >= self.deadline
        if retry:
            if not self.waiting or now < self.deadline + RETRY_PAUSE:
                return
            self.deadline = now + RETRY_BURST
        # A peer advertising exit support may never finish building a circuit.
        if not self.waiting and self.overlay.get_candidates(PEER_FLAG_EXIT_BT):
            return
        self.recent = {addr: until for addr, until in self.recent.items() if until > now}
        peers = list(self.overlay.get_peers())
        shuffle(peers)
        available = set(self.overlay.get_walkable_addresses()).difference(self.recent)
        remaining = PARALLEL_WALKS
        if retry:
            # Try one independent introduction per retry burst, within the normal walk budget.
            sources = [source for source in self.overlay.bootstrappers if source.initialized]
            if sources:
                choice(sources).keep_alive(self.overlay)
                remaining -= 1
        if self.waiting:
            # The tunnel overlay can still list peers already verified for another service.
            available.intersection_update(self.overlay.network.get_walkable_addresses())
            available = {addr for addr in available if len(addr) == 2 and public_address(*addr)}
            hint = self._retry_contact({peer.address for peer in peers}) if retry else None
            if hint is None and available:
                # Spend one slot on a hint even if its introducing peer is gone.
                hint = choice(tuple(available))
            if hint is not None:
                self.overlay.walk_to(hint)
                available.discard(hint)
                self.recent[hint] = now + RETRY_INTERVAL
                remaining -= 1

        for peer in peers:
            if not remaining:
                break
            suggestions = self.overlay.network.get_introductions_from(peer)
            target = next((addr for addr in reversed(suggestions) if addr in available), None)
            if target:
                self.overlay.walk_to(target)
                available.remove(target)
            elif peer.address not in self.recent:
                self.overlay.send_introduction_request(peer)
                target = peer.address
            else:
                continue
            self.recent[target] = now + RETRY_INTERVAL
            remaining -= 1
