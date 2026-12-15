from __future__ import annotations

import asyncio
import hashlib
import time
from binascii import hexlify, unhexlify
from typing import TYPE_CHECKING

import ipv8_rust_tunnels
from ipv8.messaging.anonymization.community import TunnelCommunity, TunnelSettings
from ipv8.peerdiscovery.discovery import RandomWalk
from ipv8.peerdiscovery.network import Network, PeerObserver
from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT, PEER_FLAG_EXIT_IPV8

from tribler.core.components import DEFAULT_PEER_TARGET
from tribler.core.libtorrent.download_manager.download_state import DownloadState, DownloadStatus
from tribler.core.tunnel.exit_discovery import HISTORY_TTL, STEP_INTERVAL, ExitDiscovery

if TYPE_CHECKING:
    from pathlib import Path

    from ipv8.messaging.interfaces.udp.endpoint import Address
    from ipv8.messaging.payload import (
        IntroductionRequestPayload,
        IntroductionResponsePayload,
        NewIntroductionRequestPayload,
        NewIntroductionResponsePayload,
    )
    from ipv8.messaging.payload_headers import GlobalTimeDistributionPayload
    from ipv8.peer import Peer

    from tribler.core.libtorrent.download_manager.download import Download
    from tribler.core.libtorrent.download_manager.download_manager import DownloadManager
    from tribler.core.notifier import Notifier

DESTROY_REASON_BALANCE = 65535
PEER_FLAG_EXIT_HTTP = 32768
PEER_FLAG_EXIT_BACKUP = 16384
MAX_HTTP_PACKET_SIZE = 1400
ANNOUNCE_INTERVAL = 60
EXIT_CACHE_DELAYS = (0.5, 5, 20)
MIN_EXIT_CANDIDATES = 2
ACTIVE_STATES = (DownloadStatus.DOWNLOADING, DownloadStatus.SEEDING, DownloadStatus.METADATA)


class TriblerTunnelSettings(TunnelSettings):
    """
    Settings for Tribler's tunnel community.
    """

    exitnode_cache: Path | None = None
    exit_history: Path | None = None
    notifier: Notifier
    download_manager: DownloadManager
    exitnode_enabled: bool = False
    default_hops: int = 0
    max_intro_points: int = 10


class TriblerTunnelCommunity(TunnelCommunity, PeerObserver):
    """
    This community is built upon the anonymous messaging layer in IPv8.
    It adds support for libtorrent anonymous downloads.
    """

    community_id = unhexlify("a3591a6bd89bbaca0974062a1287afcfbc6fd6bc")
    settings_class = TriblerTunnelSettings

    def __init__(self, settings: TriblerTunnelSettings) -> None:
        """
        Create a new tunnel community.
        """
        super().__init__(settings)

        # IPv8 declares the default flag set on the settings class.
        self.settings.peer_flags = set(settings.peer_flags)
        if settings.exitnode_enabled:
            self.settings.peer_flags |= {PEER_FLAG_EXIT_BT, PEER_FLAG_EXIT_IPV8, PEER_FLAG_EXIT_HTTP}

        self.logger.info("Using %s with flags %s", self.endpoint.__class__.__name__, self.settings.peer_flags)

        self.bittorrent_peers: dict[Download, set[tuple[str, int]]] = {}
        self.download_states: dict[bytes, DownloadStatus] = {}
        self.last_forced_announce: dict[bytes, float] = {}
        self.payload_progress: dict[bytes, tuple[int, float]] = {}
        self.exit_walk = RandomWalk(self, target_interval=1)
        self.discovery = ExitDiscovery(self, settings.exit_history)
        self.register_task("Explore independent tunnel introductions", self.discovery.step, interval=STEP_INTERVAL)
        self.network.add_peer_observer(self)
        self._loop = asyncio.get_running_loop()

        if settings.exitnode_cache is not None:
            # A single UDP introduction can be lost during startup.
            for delay in EXIT_CACHE_DELAYS:
                self.register_task(f"Load cached exits after {delay}s", self.restore_exitnodes_from_disk, delay=delay)

        self.register_task("Poll download manager for new or changed downloads", self._poll_download_manager,
                           interval=1.0)

    def on_peer_added(self, peer: Peer) -> None:
        """Wait for an introduction advertising the peer's tunnel flags."""

    def on_peer_removed(self, peer: Peer) -> None:
        """Drop the old address before a peer with the same public key returns."""
        self.candidates.pop(peer, None)

    def on_endpoint_open(self) -> None:
        """
        Create the TunnelEngine once the RustEndpoint has been opened.
        """
        super().on_endpoint_open()
        if self.engine is not None:
            try:
                self.settings.download_manager.socks_listen_ports = [
                    self.engine.create_socks5_server(port, index+1)
                    for index, port in enumerate(self.settings.download_manager.socks_listen_ports)
                ]
            except ipv8_rust_tunnels.NotOpenError:
                self.logger.warning("Failed to start SOCKS5 servers")

            self.engine.set_e2e_callback(self.on_e2e_finished)
            self.engine.set_circuit_state_callback(
                lambda cid, state: self._loop.call_soon_threadsafe(self.on_circuit_state_changed, cid, state)
            )

    def on_circuit_state_changed(self, circuit_id: int, state: str) -> None:
        """
        Callback for circuit state change.
        """
        self.logger.info("Circuit %d state changed to %s", circuit_id, state)
        if state == "Ready":
            self.readd_bittorrent_peers()
            self.discovery.remember(circuit_id)
        elif state == "Closing" and self.engine and self.settings.download_manager:
            affected_peers = set(self.engine.get_peers_for_circuit(circuit_id))
            if affected_peers:
                for download in self.settings.download_manager.get_downloads():
                    self.update_torrent(affected_peers, download)

    async def _poll_download_manager(self) -> None:
        """
        Get the latest download states from the download manager.
        """
        # This must run in all circumstances, so catch all exceptions
        try:
            dl_states = self.settings.download_manager.get_last_download_states()
            self.monitor_downloads(dl_states)
        except Exception as e:
            self.logger.exception("Error on polling Download Manager: %s", e)

    def cache_exitnodes_to_disk(self) -> None:
        """
        Write a copy of the exit_candidates to the file self.settings.exitnode_cache.
        """
        exit_nodes = Network()
        for peer in self.get_candidates(PEER_FLAG_EXIT_BT):
            exit_nodes.add_verified_peer(peer)
        snapshot = exit_nodes.snapshot()
        if not snapshot:
            return
        self.logger.info("Writing exit nodes to cache file: %s", str(self.settings.exitnode_cache))
        try:
            self.settings.exitnode_cache.write_bytes(snapshot)
        except OSError as e:
            self.logger.warning("%s: %s", e.__class__.__name__, str(e))

    def restore_exitnodes_from_disk(self) -> None:
        """
        Send introduction requests to peers stored in the file self.settings.exitnode_cache.
        """
        cache = self.settings.exitnode_cache
        if cache is None:
            return
        exit_nodes = Network()
        try:
            if cache.is_file() and time.time() - cache.stat().st_mtime < HISTORY_TTL:
                exit_nodes.load_snapshot(cache.read_bytes())
        except OSError as exc:
            self.logger.warning("Could not read the exit cache: %s", exc)

        known = {peer.address for peer in self.get_candidates(PEER_FLAG_EXIT_BT)}
        contacts = set(exit_nodes.get_walkable_addresses()).union(self.discovery.contacts)
        for address in contacts - known:
            self.walk_to(address)

    def readd_bittorrent_peers(self) -> None:
        """
        Add the special IPs that belong to circuits to a download.
        """
        for torrent, peers in list(self.bittorrent_peers.items()):
            hops = torrent.config.get_hops()
            if hops <= 0 or not torrent.handle or not torrent.handle.is_valid():
                del self.bittorrent_peers[torrent]
                continue
            if not self.count_circuits(hops=hops):
                continue
            infohash = hexlify(torrent.tdef.infohash)
            for peer in peers:
                self.logger.info("Re-adding peer %s to torrent %s", peer, infohash)
                torrent.add_peer(peer)
            del self.bittorrent_peers[torrent]

    def update_torrent(self, peers: set[tuple[str, int]], download: Download) -> None:
        """
        Ensure that the given peers are registered in the given download.
        """
        if not download.handle or not download.handle.is_valid():
            return

        peers = peers.intersection({pi.ip for pi in download.handle.get_peer_info()})
        if peers:
            self.bittorrent_peers.setdefault(download, set()).update(peers)
            self.readd_bittorrent_peers()

    def monitor_downloads(self, dslist: list[DownloadState]) -> None:
        """
        Periodically check the Tribler downloads for state changes.
        """
        # Monitor downloads with anonymous flag set, and build rendezvous/introduction points when needed.
        new_states = {}
        hops = {}
        ready: dict[int, bool] = {}
        active_hashes: set[bytes] = set()
        waiting_for_peers = False
        now = time.monotonic()

        for ds in dslist:
            download = ds.get_download()
            hop_count = download.config.get_hops()
            if hop_count <= 0:
                continue

            real_info_hash = download.get_def().infohash
            status = ds.get_status()
            if download.hidden is not True:
                info_hash = self.get_lookup_info_hash(real_info_hash)
                hops[info_hash] = hop_count
                new_states[info_hash] = status

            # The manager may still be waiting for DHT before adding the handle.
            pending = (status == DownloadStatus.STOPPED and ds.lt_status is None
                       and not download.config.get_user_stopped())
            if not pending and status not in ACTIVE_STATES:
                continue
            if hop_count not in ready:
                ready[hop_count] = bool(self.count_circuits(hops=hop_count))
            if pending or not ready[hop_count]:
                continue

            active_hashes.add(real_info_hash)
            if ds.lt_status and ds.lt_status.num_peers:
                if status == DownloadStatus.SEEDING:
                    continue
                received = ds.lt_status.total_payload_download
                previous = self.payload_progress.get(real_info_hash)
                if previous is None or previous[0] != received:
                    self.payload_progress[real_info_hash] = (received, now)
                    continue
                if now - previous[1] < ANNOUNCE_INTERVAL:
                    continue
            if status != DownloadStatus.SEEDING:
                waiting_for_peers = True

            # libtorrent may have tried to announce before the first circuit was ready.
            last = self.last_forced_announce.get(real_info_hash)
            if last is not None and now - last < ANNOUNCE_INTERVAL:
                continue
            if self.settings.download_manager.has_session(hop_count):
                download.force_dht_announce()
                if last is None or status != DownloadStatus.SEEDING:
                    download.retry_failed_trackers()
                self.last_forced_announce[real_info_hash] = now

        for inactive in self.last_forced_announce.keys() - active_hashes:
            del self.last_forced_announce[inactive]
        for inactive in self.payload_progress.keys() - active_hashes:
            del self.payload_progress[inactive]

        # A ready circuit can still be unusable if its exit cannot reach the swarm.
        need_alternative = waiting_for_peers and len(self.get_candidates(PEER_FLAG_EXIT_BT)) < MIN_EXIT_CANDIDATES
        searching = not all(ready.values()) or need_alternative
        self.discovery.set_waiting(searching)
        if searching and len(self.get_peers()) >= DEFAULT_PEER_TARGET:
            self.exit_walk.take_step()

        self.monitor_hidden_swarms(new_states, hops)
        self.download_states = new_states

    def count_circuits(self, hops: int | None = None) -> int:
        """
        Return the number of circuits that are ready and have the correct hop count.
        """
        if self.engine:
            return self.engine.count_circuits(hops=hops)
        return 0

    def monitor_hidden_swarms(self, new_states: dict[bytes, DownloadStatus], hops: dict[bytes, int]) -> None:
        """
        Update the known swarms based on the changed states.
        """
        if (engine := self.engine) is None:
            return

        intro_points_todo = self.settings.max_intro_points - engine.count_circuits(ctype="IP_SEEDER", state=None)

        for info_hash in set(new_states) | set(self.download_states):
            new_state = new_states.get(info_hash)
            old_state = self.download_states.get(info_hash)
            state_changed = new_state != old_state

            # Join/leave hidden swarm as needed.
            if state_changed and new_state in ACTIVE_STATES:
                if (new_state == DownloadStatus.SEEDING and intro_points_todo <= 0
                        and not engine.has_intro_point(info_hash)):
                    engine.leave_swarm(info_hash)
                elif old_state != DownloadStatus.METADATA or new_state != DownloadStatus.DOWNLOADING:
                    engine.join_swarm(
                        info_hash,
                        hops[info_hash],
                        seeding=(new_state == DownloadStatus.SEEDING),
                    )
            elif state_changed and new_state in {DownloadStatus.STOPPED, None}:
                engine.leave_swarm(info_hash)

            # Ensure we have enough introduction points for this infohash. Currently, we only create 1.
            if new_state == DownloadStatus.SEEDING and intro_points_todo > 0 and not engine.has_intro_point(info_hash):
                self.logger.info("Create introducing circuit for %s", hexlify(info_hash))
                self.create_introduction_point(info_hash)
                intro_points_todo -= 1
                if intro_points_todo <= 0:
                    return

    def on_e2e_finished(self, info_hash: bytes, address: Address) -> None:
        """
        Callback for when an end-to-end connection has been established.
        """
        def _add_peer() -> None:
            dl = self.get_download(info_hash)
            if dl:
                dl.add_peer(address)
            else:
                self.logger.error("Could not find download for adding hidden services peer %s:%d!", *address)

        self._loop.call_soon_threadsafe(_add_peer)

    def get_download(self, lookup_info_hash: bytes) -> Download | None:
        """
        Match the given infohash to a download (or None if it cannot be found).
        """
        if not self.settings.download_manager:
            return None

        for download in self.settings.download_manager.get_downloads():
            if lookup_info_hash == self.get_lookup_info_hash(download.get_def().infohash):
                return download
        return None

    def _publish_candidate(self, peer: Peer) -> None:
        """Wake the planner as soon as the exit and the first relays are available."""
        if not self.engine or not self.get_candidates(PEER_FLAG_EXIT_BT):
            return
        if PEER_FLAG_EXIT_BT in self.candidates[peer] or len(self.get_peers()) <= DEFAULT_PEER_TARGET:
            self.engine.set_peers(self.candidates)

    def introduction_request_callback(self, peer: Peer, dist: GlobalTimeDistributionPayload,
                                      payload: IntroductionRequestPayload | NewIntroductionRequestPayload) -> None:
        super().introduction_request_callback(peer, dist, payload)
        self._publish_candidate(peer)

    def introduction_response_callback(self, peer: Peer, dist: GlobalTimeDistributionPayload,
                                       payload: IntroductionResponsePayload | NewIntroductionResponsePayload) -> None:
        """
        Try to discover peers that are behind a different port.
        """
        if (payload.wan_introduction_address != ("0.0.0.0", 0)
                and payload.lan_introduction_address != ("0.0.0.0", 0)
                and payload.wan_introduction_address[0] != self.my_estimated_wan[0]):
            addr = (payload.wan_introduction_address[0], payload.lan_introduction_address[1])
            self.network.discover_address(peer, addr, self.community_id, payload.intro_supports_new_style)

        super().introduction_response_callback(peer, dist, payload)
        self.discovery.introduced(peer.address, payload.wan_introduction_address)
        self._publish_candidate(peer)

    def create_introduction_point(self, info_hash: bytes) -> None:
        """
        Start creating an introduction point.
        """
        if self.engine and (download := self.get_download(info_hash)):
            # We now have to associate the SOCKS5 UDP connection with the libtorrent listen port ourselves.
            # The reason for this is that libtorrent does not include the source IP/port in an SOCKS5 ASSOCIATE message.
            # Starting from libtorrent 1.2.4 on Windows, listen_port() returns 0 if used in combination with a
            # SOCKS5 proxy. Therefore, on Windows, we resort to using ports received through listen_succeeded_alert.
            hops = download.config.get_hops()
            manager = self.settings.download_manager
            ports = manager.listen_ports.get(hops, {})
            lt_listen_port = next((port for ip, port in ports.items() if ip != "127.0.0.1" and port), None)
            if not lt_listen_port:
                session = manager.get_session(hops)
                if not session.done() or session.cancelled() or session.exception():
                    return
                lt_listen_port = session.result().listen_port()
                if not lt_listen_port:
                    return
            self.engine.set_udp_associate_default_remote(("127.0.0.1", lt_listen_port), hops)
            self.engine.create_introduction_point(info_hash)

    async def unload(self) -> None:
        """
        Cache known exit nodes.
        """
        self.network.remove_peer_observer(self)
        if self.settings.exitnode_cache is not None:
            self.cache_exitnodes_to_disk()

        await super().unload()

    def get_lookup_info_hash(self, info_hash: bytes) -> bytes:
        """
        Get the SHA-1 hash to lookup for a given torrent info hash.
        """
        return hashlib.sha1(b"tribler anonymous download" + hexlify(info_hash)).digest()
