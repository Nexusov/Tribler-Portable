from __future__ import annotations

import time
from io import BytesIO
from typing import TYPE_CHECKING
from unittest.mock import Mock, call, patch

from ipv8.messaging.serialization import ADDRESS_TYPE_IPV4, default_serializer
from ipv8.peer import Peer
from ipv8.test.base import TestBase
from ipv8.test.mocking.ipv8 import MockIPv8
from ipv8.util import succeed
from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT

from tribler.core.libtorrent.download_manager.download_state import DownloadStatus
from tribler.core.notifier import Notifier
from tribler.core.tunnel.community import TriblerTunnelCommunity, TriblerTunnelSettings

if TYPE_CHECKING:
    from ipv8.community import CommunitySettings


class MockTriblerTunnelCommunity(TriblerTunnelCommunity):
    """
    A mocked TriblerTunnelCommunity without the TunnelEngine.
    """

    def __init__(self, settings: TriblerTunnelSettings) -> None:
        """
        Create a new MockTriblerTunnelCommunity.
        """
        super().__init__(settings)
        self.exit_walk = Mock()
        self.engine = Mock(
            get_peers_for_circuit=Mock(return_value=[]),
            count_circuits=Mock(return_value=0),
            has_intro_point=Mock(return_value=False),
            set_e2e_callback=Mock(return_value=None),
        )


class TestTriblerTunnelCommunity(TestBase[MockTriblerTunnelCommunity]):
    """
    Tests for the TriblerTunnelCommunity class.
    """

    MAX_TEST_TIME = 100000

    async def setUp(self) -> None:
        """
        Create a new TriblerTunnelCommunity.
        """
        super().setUp()
        self.fake_cache_file = BytesIO()
        self.fake_cache_file.read = self.fake_cache_file.getvalue
        self.initialize(MockTriblerTunnelCommunity, 1)

    def create_node(self, settings: CommunitySettings | None = None, create_dht: bool = False,
                    enable_statistics: bool = False) -> MockIPv8:
        """
        Set up a fake dht provider.
        """
        exit_cache = Mock(read_bytes=self.fake_cache_file.getvalue, write_bytes=self.fake_cache_file.write)
        exit_cache.stat.return_value.st_mtime = time.time()
        config = TriblerTunnelSettings(remove_tunnel_delay=0, max_circuits=1, socks_servers=[], notifier=Notifier(),
                                       exitnode_cache=exit_cache, download_manager=Mock(socks_listen_ports=[]))
        mock_ipv8 = MockIPv8("curve25519", MockTriblerTunnelCommunity, config)
        mock_ipv8.overlay.cancel_all_pending_tasks()
        return mock_ipv8

    async def create_intro(self, i: int, service: bytes) -> None:
        """
        Create an 1 hop introduction point for some node for some service.
        """
        self.overlay(i).join_swarm(service, 1, seeding=True)
        self.overlay(i).create_introduction_point(service)

        await self.deliver_messages()

    async def assign_exit_node(self, i: int) -> None:
        """
        Give a node a dedicated exit node to play with.
        """
        exit_node = self.create_node()
        self.nodes.append(exit_node)  # So it could be properly removed on exit
        exit_node.overlay.settings.peer_flags = {PEER_FLAG_EXIT_BT}
        public_peer = Peer(exit_node.my_peer.public_key, exit_node.my_peer.address)
        self.network(i).add_verified_peer(public_peer)
        self.network(i).discover_services(public_peer, exit_node.overlay.community_id)
        self.overlay(i).candidates[public_peer] = exit_node.overlay.settings.peer_flags
        self.overlay(i).build_tunnels(1)
        await self.deliver_messages()

    async def test_backup_exitnodes(self) -> None:
        """
        Check if exitnodes are serialized and deserialized to and from disk properly.
        """
        # 1. Add and exit node
        exit_node = self.create_node()
        exit_node.overlay.settings.peer_flags.add(PEER_FLAG_EXIT_BT)
        self.add_node_to_experiment(exit_node)
        self.assertNotIn(PEER_FLAG_EXIT_BT, self.overlay(0).settings.peer_flags)
        self.overlay(0).candidates[exit_node.my_peer] = exit_node.overlay.settings.peer_flags
        self.assertGreaterEqual(len(self.nodes[0].overlay.get_candidates(PEER_FLAG_EXIT_BT)), 1)

        # 2. Unload
        self.overlay(0).cache_exitnodes_to_disk()
        self.network(0).verified_peers = set()
        self.overlay(0).candidates.clear()

        # 3. Load again
        self.overlay(0).restore_exitnodes_from_disk()

        # 4. Check if exit node was contacted
        await self.deliver_messages(timeout=0.1)

        self.assertGreaterEqual(len(self.overlay(0).get_candidates(PEER_FLAG_EXIT_BT)), 1)

    def test_readd_bittorrent_peers(self) -> None:
        """
        Test the readd bittorrent peers method.
        """
        mock_torrent = Mock(add_peer=Mock(return_value=succeed(None)),
                            tdef=Mock(infohash=b"a" * 20))
        mock_torrent.config.get_hops.return_value = 2
        overlay = self.overlay(0)
        peer = ("192.0.2.3", 1234)
        overlay.bittorrent_peers = {mock_torrent: {peer}}
        overlay.engine.count_circuits.side_effect = lambda hops: int(hops == 1)
        overlay.on_circuit_state_changed(1, "Ready")
        mock_torrent.add_peer.assert_not_called()

        overlay.engine.count_circuits.side_effect = lambda hops: int(hops == 2)
        overlay.on_circuit_state_changed(2, "Ready")
        mock_torrent.add_peer.assert_called_once_with(peer)

        self.assertNotIn(mock_torrent, self.overlay(0).bittorrent_peers)

    async def test_rediscovered_exit_uses_current_address(self) -> None:
        """A rejoining exit may have the same key but a different UDP port."""
        overlay = self.overlay(0)
        old = Peer(b"LibNaCLPK:" + b"\x00" * 64, ("192.0.2.1", 1029))
        new = Peer(old.public_key, ("192.0.2.1", 1030))
        overlay.network.add_verified_peer(old)
        overlay.candidates[old] = [PEER_FLAG_EXIT_BT]
        overlay.network.remove_peer(old)
        overlay.network.add_verified_peer(new)
        overlay.candidates[new] = [PEER_FLAG_EXIT_BT]
        await overlay.set_tunnel_peers()
        candidates, = overlay.engine.set_peers.call_args.args
        self.assertEqual([peer.address for peer in candidates], [new.address])
        overlay.cache_exitnodes_to_disk()
        self.assertEqual(self.fake_cache_file.getvalue(), default_serializer.pack("address", new.address))

    def test_exit_search_during_dht_startup(self) -> None:
        """A missing libtorrent status can also mean the download is waiting for DHT."""
        overlay = self.overlay(0)
        state = Mock(lt_status=None, get_status=Mock(return_value=DownloadStatus.STOPPED))
        download = state.get_download.return_value
        download.hidden = False
        download.get_def.return_value.infohash = b"s" * 20
        download.config.get_hops.return_value = 1
        download.config.get_user_stopped.return_value = False
        overlay.monitor_downloads([state])
        self.assertTrue(overlay.discovery.waiting)
        overlay.engine.count_circuits.return_value = 1
        overlay.monitor_downloads([state])
        self.assertFalse(overlay.discovery.waiting)
        download.retry_failed_trackers.assert_not_called()
        overlay.engine.count_circuits.return_value = 0
        download.config.get_user_stopped.return_value = True
        overlay.monitor_downloads([state])
        self.assertFalse(overlay.discovery.waiting)

    def test_recover_after_missing_exit(self) -> None:
        """Retry failed trackers while waiting, at most once per announce interval."""
        overlay = self.overlay(0)
        overlay.get_peers = Mock(return_value=[Mock()] * 23)
        state = Mock()
        download = state.get_download.return_value
        download.get_def.return_value.infohash = b"x" * 20
        download.config.get_hops.return_value = 2
        download.hidden = False
        download.get_state.return_value = state
        state.get_status.return_value = DownloadStatus.DOWNLOADING
        state.lt_status.num_peers = 0
        overlay.monitor_downloads([state])
        overlay.exit_walk.take_step.assert_called_once()
        download.retry_failed_trackers.assert_not_called()
        overlay.engine.count_circuits.return_value = 1
        overlay.candidates = {Peer(b"LibNaCLPK:" + b"\x00" * 64): [PEER_FLAG_EXIT_BT]}
        overlay.monitor_downloads([state])
        self.assertEqual(overlay.exit_walk.take_step.call_count, 2)
        self.assertTrue(overlay.discovery.waiting)
        state.lt_status.num_peers = 1
        overlay.monitor_downloads([state])
        self.assertEqual(overlay.exit_walk.take_step.call_count, 2)
        self.assertFalse(overlay.discovery.waiting)
        state.lt_status.num_peers = 0
        overlay.candidates[Peer(b"LibNaCLPK:" + b"\x01" * 64)] = [PEER_FLAG_EXIT_BT]
        overlay.last_forced_announce[b"x" * 20] -= 61
        overlay.monitor_downloads([state])
        self.assertEqual(download.force_dht_announce.call_count, 2)
        self.assertEqual(overlay.exit_walk.take_step.call_count, 2)
        self.assertEqual(download.retry_failed_trackers.call_count, 2)
        overlay.monitor_downloads([])
        self.assertFalse(overlay.last_forced_announce)

    def test_stalled_peers(self) -> None:
        """Idle peers must not prevent recovery, and a slow transfer must stay untouched."""
        overlay = self.overlay(0)
        overlay.engine.count_circuits.return_value = 1
        state = Mock()
        download = state.get_download.return_value
        download.get_def.return_value.infohash = b"s" * 20
        download.config.get_hops.return_value = 1
        download.hidden = True
        state.get_status.return_value = DownloadStatus.DOWNLOADING
        state.lt_status.num_peers = 5
        state.lt_status.total_payload_download = 0
        with patch("tribler.core.tunnel.community.time.monotonic", return_value=100) as clock:
            overlay.monitor_downloads([state])
            download.force_dht_announce.assert_not_called()
            clock.return_value += 61
            overlay.monitor_downloads([state])
            overlay.monitor_downloads([state])
            download.force_dht_announce.assert_called_once()
            download.retry_failed_trackers.assert_called_once()
            clock.return_value += 61
            state.lt_status.total_payload_download = 1
            overlay.monitor_downloads([state])
            download.force_dht_announce.assert_called_once()
            overlay.monitor_downloads([])
            overlay.monitor_downloads([state])
            download.force_dht_announce.assert_called_once()

    def test_monitor_downloads_ignore_hidden(self) -> None:
        """
        Test if hidden downloads get ignored by monitor_downloads.
        """
        mock_state = Mock()
        mock_download = Mock(hidden=True, get_state=Mock(return_value=mock_state))
        mock_download.config.get_hops.return_value = -1
        mock_state.get_download = lambda: mock_download
        self.overlay(0).engine.count_circuits.return_value = 0

        self.overlay(0).monitor_downloads([mock_state])

        self.assertFalse(self.overlay(0).download_states)

    async def test_monitor_downloads_stop_ip(self) -> None:
        """
        Test if we stop building IPs when a download doesn't exist anymore.
        """
        self.overlay(0).engine.count_circuits.return_value = 1
        self.overlay(0).download_states[b"a"] = DownloadStatus.SEEDING

        self.overlay(0).monitor_downloads([])

        self.overlay(0).engine.leave_swarm.assert_called_once_with(b"a")

    def test_monitor_downloads_recreate_ip(self) -> None:
        """
        Test if an old introduction point is recreated.
        """
        mock_state = Mock(get_status=Mock(return_value=DownloadStatus.SEEDING))
        mock_tdef = Mock(infohash=b"a")
        mock_download = Mock(get_def=Mock(return_value=mock_tdef), add_peer=Mock(return_value=succeed(None)),
                             get_state=Mock(return_value=mock_state), config=Mock(get_hops=Mock(return_value=1)))
        mock_state.get_download = Mock(return_value=mock_download)
        self.overlay(0).engine.count_circuits.return_value = 0
        self.overlay(0).engine.has_intro_point.return_value = False
        self.overlay(0).create_introduction_point = Mock()
        self.overlay(0).download_states[b"a"] = DownloadStatus.DOWNLOADING

        self.overlay(0).monitor_downloads([mock_state])

        self.assertEqual(call(self.overlay(0).get_lookup_info_hash(b"a")),
                         self.overlay(0).create_introduction_point.call_args)

    def test_monitor_downloads_leave_swarm(self) -> None:
        """
        Test if we leave the swarm when a download is stopped.
        """
        self.overlay(0).engine.count_circuits.return_value = 1
        self.overlay(0).download_states[b"a"] = 3

        self.overlay(0).monitor_downloads([])

        self.overlay(0).engine.leave_swarm.assert_called_once_with(b"a")

    def test_update_torrent(self) -> None:
        """
        Test updating a torrent when a circuit breaks.
        """
        self.overlay(0).find_circuits = Mock(return_value=True)
        self.overlay(0).readd_bittorrent_peers = Mock(return_value=None)
        download = Mock(handle=Mock(get_peer_info=Mock(return_value={Mock(ip=("2.2.2.2", 2)), Mock(ip=("3.3.3.3", 3))}),
                                    is_valid=Mock(return_value=True)))
        peers = {("1.1.1.1", 1), ("2.2.2.2", 2)}
        self.overlay(0).update_torrent(peers, download)
        self.assertIn(download, self.nodes[0].overlay.bittorrent_peers)

        # Test adding peers
        self.overlay(0).bittorrent_peers[download] = {("4.4.4.4", 4)}
        self.overlay(0).update_torrent(peers, download)

    def test_cache_exitnodes_to_disk(self) -> None:
        """
        Test if we can cache exit nodes to disk.
        """
        self.overlay(0).candidates = {Peer(b"LibNaCLPK:" + b"\x00" * 64, ("0.1.2.3", 1029)): {PEER_FLAG_EXIT_BT}}
        self.overlay(0).cache_exitnodes_to_disk()

        self.assertEqual(bytes([ADDRESS_TYPE_IPV4]) + bytes(range(6)), self.fake_cache_file.read())

    def test_wait_for_seeder_port(self) -> None:
        """A missing listen alert must not interrupt tunnel monitoring."""
        overlay = self.overlay(0)
        overlay.get_download = Mock()
        overlay.get_download.return_value.config.get_hops.return_value = 2
        manager = overlay.settings.download_manager
        manager.listen_ports = {}
        manager.get_session.return_value.done.return_value = False
        overlay.create_introduction_point(b"x" * 20)
        overlay.engine.create_introduction_point.assert_not_called()
        manager.listen_ports[2] = {"0.0.0.0": 1234}
        overlay.create_introduction_point(b"x" * 20)
        overlay.engine.set_udp_associate_default_remote.assert_called_once_with(("127.0.0.1", 1234), 2)

    def test_only_retry_unknown_cached_exits(self) -> None:
        """Stop contacting a cached address once it has responded as an exit."""
        overlay = self.overlay(0)
        overlay.settings.exitnode_cache = Mock()
        overlay.settings.exitnode_cache.stat.return_value.st_mtime = time.time()
        overlay.settings.exitnode_cache.read_bytes.return_value = bytes([ADDRESS_TYPE_IPV4]) + bytes(range(6))
        overlay.endpoint.send = Mock()
        overlay.restore_exitnodes_from_disk()
        peer = Peer(b"LibNaCLPK:" + b"\x00" * 64, ("0.1.2.3", 1029))
        overlay.candidates = {peer: {PEER_FLAG_EXIT_BT}}
        overlay.restore_exitnodes_from_disk()
        overlay.endpoint.send.assert_called_once()

    def test_expired_snapshot_is_ignored(self) -> None:
        """A contact saved by an older build must also expire."""
        overlay = self.overlay(0)
        overlay.settings.exitnode_cache.stat.return_value.st_mtime = 0
        self.fake_cache_file.write(bytes([ADDRESS_TYPE_IPV4]) + bytes(range(6)))
        overlay.endpoint.send = Mock()
        overlay.restore_exitnodes_from_disk()
        overlay.endpoint.send.assert_not_called()

    def test_no_exits_preserves_previous_cache(self) -> None:
        """A short run with no exits must not erase the next launch's bootstrap contacts."""
        self.overlay(0).settings.exitnode_cache = Mock()
        self.overlay(0).candidates = {}
        self.overlay(0).cache_exitnodes_to_disk()
        self.overlay(0).settings.exitnode_cache.write_bytes.assert_not_called()

    def test_cache_exitnodes_to_disk_os_error(self) -> None:
        """
        Test if we can handle an OSError when caching exit nodes to disk and raise no errors.
        """
        self.overlay(0).candidates = {Peer(b"LibNaCLPK:" + b"\x00" * 64, ("0.1.2.3", 1029)): {PEER_FLAG_EXIT_BT}}
        self.overlay(0).settings.exitnode_cache = Mock(write_bytes=Mock(side_effect=FileNotFoundError))
        self.overlay(0).cache_exitnodes_to_disk()

        self.assertTrue(self.overlay(0).settings.exitnode_cache.write_bytes.called)
