from __future__ import annotations

from asyncio import Event, Queue, get_running_loop, sleep, timeout, wait_for
from copy import deepcopy
from ipaddress import IPv4Address
from socket import AF_INET, SOCK_DGRAM, socket
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import libtorrent as lt
from aiohttp import ClientSession, web
from ipv8.community import Community, CommunitySettings
from ipv8.keyvault.crypto import default_eccrypto
from ipv8.peer import Peer
from ipv8.peerdiscovery.network import Network
from ipv8.test.base import TestBase
from ipv8.test.mocking.discovery import MockWalk
from ipv8.test.mocking.ipv8 import MockIPv8
from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT, PEER_FLAG_EXIT_HTTP, PEER_FLAG_RELAY
from ipv8_rust_tunnels import Endpoint as RustEndpoint

from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_manager import DownloadManager, StrictAnonymityError
from tribler.core.libtorrent.download_manager.download_state import DownloadStatus
from tribler.core.libtorrent.torrentdef import TorrentDef
from tribler.core.libtorrent.torrents import create_torrent_file
from tribler.core.notifier import Notifier
from tribler.core.socks5.aiohttp_connector import Socks5Connector
from tribler.core.socks5.client import Socks5Client
from tribler.core.tunnel.community import TriblerTunnelCommunity, TriblerTunnelSettings
from tribler.test_unit.core.libtorrent.mocks import FakeTDef
from tribler.test_unit.mocks import MockTriblerConfigManager

if TYPE_CHECKING:
    from tribler.core.libtorrent.download_manager.download import Download

DOWNLOADER = 0  # Node 0 tries to download through the tunnels.
RELAY = 1  # Node 1 acts as a tunnel relay.
EXIT = 2  # Node 2 acts as an exit node.


class GlobalTestSettings(CommunitySettings):
    """
    Keep track of a global node identifier.
    """

    node_id: int = 0


class MockDownloadManager(DownloadManager):
    """
    Mocked manager that always allows shutdown (regardless of the libtorrent state).
    """

    def is_shutdown_ready(self) -> bool:
        """
        Always ready.
        """
        return True


class MockTunnelsWithRust(MockIPv8):
    """
    Mock the tunnel community, but with a real localhost endpoint.
    """

    def __init__(self,
                 crypto_curve_or_peer: str | Peer,
                 overlay_class: type[Community],
                 settings: CommunitySettings | None = None) -> None:
        """
        Create a new MockIPv8 instance.
        """
        self.endpoint = RustEndpoint(ip="127.0.0.1")
        self.endpoint.inner.open(self.endpoint.datagram_received)
        self.endpoint.wan_address = self.endpoint.lan_address = self.endpoint.get_address()

        self.network = Network()
        self.my_peer = crypto_curve_or_peer
        self.my_peer.address = self.endpoint.wan_address

        fwd_settings = overlay_class.settings_class(my_peer=self.my_peer, endpoint=self.endpoint, network=self.network)
        if settings is not None:
            settings.__dict__.update(fwd_settings.__dict__)
            fwd_settings = settings

        self.overlay = overlay_class(fwd_settings)
        self.discovery = MockWalk(self.overlay)

        self.overlay.my_estimated_wan = self.endpoint.wan_address
        self.overlay.my_estimated_lan = self.endpoint.lan_address

        self.overlays = []
        self.strategies = []
        self.dht = None

    async def stop(self) -> None:
        """Match IPv8 shutdown order so discovery cannot race the Rust endpoint's close."""
        try:
            await self.overlay.unload()
        finally:
            await self.endpoint.close()


async def start_http_server(port: int, response: str) -> web.AppRunner:
    """
    Start an HTTP server using the given port and response.
    """
    async def hello_handler(request: str) -> web.Response:
        return web.Response(text=response)

    app = web.Application()
    app.router.add_get("/", hello_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="127.0.0.1", port=port)
    await site.start()
    return runner


class TestAnonymousDownload(TestBase[TriblerTunnelCommunity]):
    """
    An integration test for anonymous downloads.
    """

    MAX_TEST_TIME = 30

    async def setUp(self) -> None:
        """
        Create the necessary tunnel communities.
        """
        super().setUp()

        downloader_config = MockTriblerConfigManager()
        downloader_config.configuration = deepcopy(downloader_config.configuration)
        downloader_config.set("libtorrent/dht", False)
        downloader_config.set("libtorrent/download_defaults/strict_anonymity", True)
        self.download_manager_downloader = MockDownloadManager(downloader_config, Notifier())

        seeder_config = MockTriblerConfigManager()
        seeder_config.configuration = deepcopy(seeder_config.configuration)
        seeder_config.set("libtorrent/listen_interface", "127.0.0.1")
        seeder_config.set("libtorrent/port", 0)
        seeder_config.set("libtorrent/dht", False)
        seeder_config.set("libtorrent/upnp", False)
        seeder_config.set("libtorrent/natpmp", False)
        seeder_config.set("libtorrent/lsd", False)
        self.download_manager_seeder = MockDownloadManager(seeder_config, Notifier())

        self.initialize(TriblerTunnelCommunity, 3, GlobalTestSettings())

        for n in self.nodes:
            n.overlay.on_endpoint_open()
            n.overlay.engine.set_exit_address(("127.0.0.1", 0))

    async def tearDown(self) -> None:
        """
        Tear down all communities and the download managers.
        """
        await self.download_manager_downloader.shutdown()
        await self.download_manager_seeder.shutdown()
        await super().tearDown()

    def create_node(self, settings: CommunitySettings | None = None, create_dht: bool = False,
                    enable_statistics: bool = False) -> MockIPv8:
        """
        Create a downloader, relay, or exit node.

        The seeder does not have an overlay!
        """
        global_settings = cast("GlobalTestSettings", settings)
        my_node_id = global_settings.node_id
        global_settings.node_id += 1
        node_peer = Peer(default_eccrypto.generate_key("curve25519"))

        tunnel_settings = TriblerTunnelSettings(remove_tunnel_delay=0, download_manager=None, notifier=Notifier())

        if my_node_id == DOWNLOADER:
            self.download_manager_downloader.peer_mid = node_peer.mid
            tunnel_settings.download_manager = self.download_manager_downloader
            tunnel_settings.notifier = self.download_manager_downloader.notifier
        elif my_node_id == RELAY:
            tunnel_settings.download_manager = MockDownloadManager(MockTriblerConfigManager(), tunnel_settings.notifier)
            tunnel_settings.download_manager.checkpoint_directory = Mock()
        elif my_node_id == EXIT:
            tunnel_settings.exitnode_enabled = True
            tunnel_settings.peer_flags = {PEER_FLAG_RELAY, PEER_FLAG_EXIT_BT, PEER_FLAG_EXIT_HTTP}
            tunnel_settings.download_manager = MockDownloadManager(MockTriblerConfigManager(), tunnel_settings.notifier)
            tunnel_settings.download_manager.checkpoint_directory = Mock()

        return MockTunnelsWithRust(node_peer, TriblerTunnelCommunity, tunnel_settings)

    async def add_mock_download_config(self, manager: DownloadManager, hops: int) -> DownloadConfig:
        """
        Create a mocked DownloadConfig.
        """
        dest_dir = self.temporary_directory()
        defaults = MockTriblerConfigManager()
        defaults.configuration = deepcopy(defaults.configuration)
        defaults.set("libtorrent/download_defaults/saveas", dest_dir)
        defaults.set("state_dir", dest_dir)
        config = DownloadConfig.from_defaults(defaults)
        config.set_hops(hops)

        manager.state_dir = config.get_dest_dir()
        manager.metadata_tmpdir = Mock(name=config.get_dest_dir())
        manager.checkpoint_directory = config.get_dest_dir()
        manager.peer_mid = b"0000"
        await manager.initialize()
        manager.start()
        await sleep(0)

        return config

    async def start_seeding(self) -> bytes:
        """
        Create a file and start the seeding.
        """
        config = await self.add_mock_download_config(self.download_manager_seeder, 0)
        config.set_safe_seeding(False)

        with open(config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso", "wb") as f:  # noqa: ASYNC230
            f.write(bytes([1] * 524288))

        atp = create_torrent_file(str(config.get_dest_dir()),
                                  [config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso"])["atp"]
        tdef = TorrentDef(atp)

        download = await self.download_manager_seeder.start_download(tdef=tdef, config=config)
        await download.wait_for_status(DownloadStatus.SEEDING)

        return tdef.infohash

    async def seeder_port(self) -> int:
        """Read the listening port even if the manager missed the startup alert."""
        seeder = await self.download_manager_seeder.get_session(0)
        if not seeder.listen_port():
            # Retry a failed ephemeral loopback bind without enabling port mapping.
            seeder.reopen_network_sockets(0)
        async with timeout(3):
            while not (port := seeder.listen_port()):
                await sleep(0.1)
        return port

    async def start_anon_download(self, infohash: bytes) -> Download:
        """
        Start an anonymous download in the main Tribler session.
        """
        config = await self.add_mock_download_config(self.download_manager_downloader, 2)

        download = await self.download_manager_downloader.start_download(tdef=FakeTDef(info_hash=infohash),
                                                                         config=config)

        await download.get_handle()
        node = self.overlay(DOWNLOADER)
        node.bittorrent_peers[download] = {("127.0.0.1", await self.seeder_port())}
        # The circuit can be ready before libtorrent returns the seeder port.
        node.readd_bittorrent_peers()
        return download

    def isolate_nodes(self) -> None:
        """Remove the test harness's automatic introductions until the test supplies a route."""
        for node in self.nodes:
            for peer in node.overlay.get_peers():
                node.network.remove_peer(peer)

    async def test_first_exit_wakes_circuit_planner(self) -> None:
        """A newly discovered exit must not wait for the ten-second planning timer."""
        self.isolate_nodes()
        manager = self.download_manager_downloader
        config = await self.add_mock_download_config(manager, 2)
        download = await manager.start_download(tdef=FakeTDef(info_hash=b"x" * 20), config=config)
        await download.get_handle()
        node = self.overlay(DOWNLOADER)
        node.walk_to(self.nodes[RELAY].endpoint.wan_address)
        await sleep(1.5)
        self.assertEqual(0, node.count_circuits(hops=2))

        node.walk_to(self.nodes[EXIT].endpoint.wan_address)
        async with timeout(5):
            while node.count_circuits(hops=2) < 2:
                await sleep(0.05)
        self.assertFalse(manager.has_session(0))

    async def test_no_direct_transfer_without_circuits(self) -> None:
        """
        The reachable seeder must remain unused until the tunnel can be built.
        """
        self.isolate_nodes()
        infohash = await self.start_seeding()
        download = await self.start_anon_download(infohash)
        handle = await download.get_handle()
        node = self.overlay(DOWNLOADER)
        self.assertTrue(self.download_manager_downloader.strict_anonymity)
        self.assertEqual(node.count_circuits(hops=2), 0)
        # Attempt an explicit peer connection before the relay and exit are known.
        handle.connect_peer(next(iter(node.bittorrent_peers[download])))
        await sleep(2)
        self.assertFalse(handle.status().has_metadata)
        self.assertEqual(handle.status().total_payload_download, 0)
        self.assertFalse(self.download_manager_downloader.has_session(0))

    async def test_anon_download(self) -> None:
        """
        A failed SOCKS check must leave the same download available for a two-hop retry.
        """
        await self.introduce_nodes()
        infohash = await self.start_seeding()
        manager = self.download_manager_downloader
        ports = manager.socks_listen_ports
        manager.socks_listen_ports = []
        config = DownloadConfig.from_defaults(manager.config)
        config.set_hops(2)
        with self.assertRaises(StrictAnonymityError):
            await manager.start_download(tdef=FakeTDef(info_hash=infohash), config=config)
        self.assertIsNone(manager.get_download(infohash))
        self.assertFalse(manager.has_session(0))

        manager.socks_listen_ports = ports
        download = await self.start_anon_download(infohash)
        await download.wait_for_status(DownloadStatus.SEEDING)
        self.assertEqual(download.config.get_hops(), 2)
        self.assertFalse(manager.has_session(0))
        session = await manager.get_session(2)
        settings = session.get_settings()
        for key in ("anonymous_mode", "proxy_peer_connections", "proxy_tracker_connections"):
            self.assertTrue(settings[key], key)
        for key in ("enable_lsd", "enable_upnp", "enable_natpmp"):
            self.assertFalse(settings[key], key)
        target = download.config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso"
        self.assertEqual(target.read_bytes(), bytes([1] * 524288))

    async def test_stop_drains_overlay_tasks_before_endpoint_close(self) -> None:
        """A discovery timer must not poll the Rust endpoint while it is closing."""
        node = self.nodes.pop()
        endpoint_states: list[bool] = []
        node.overlay.register_shutdown_task(lambda: endpoint_states.append(node.endpoint.is_open()))
        await node.stop()
        self.assertEqual(endpoint_states, [True])

    async def test_switch_to_direct_without_pause(self) -> None:
        """A stalled one-hop transfer can resume on an explicitly selected direct session."""
        self.isolate_nodes()
        infohash = await self.start_seeding()
        manager = self.download_manager_downloader
        manager.strict_anonymity = False
        manager.config.set("libtorrent/listen_interface", "127.0.0.1")
        for setting in ("upnp", "natpmp", "lsd"):
            manager.config.set(f"libtorrent/{setting}", False)
        config = await self.add_mock_download_config(manager, 1)
        config.set_auto_managed(False)
        download = await manager.start_download(tdef=FakeTDef(info_hash=infohash), config=config)
        handle = await download.get_handle()
        handle.set_flags(lt.torrent_flags.upload_mode)
        async with timeout(5):
            while not download.lt_status or not download.lt_status.upload_mode:
                await sleep(0.1)
        self.assertFalse(manager.has_session(0))

        await manager.update_hops(download, 0)
        direct = manager.get_download(infohash)
        assert direct is not None
        new_handle = await direct.get_handle()
        self.assertFalse(new_handle.status().upload_mode)
        new_handle.connect_peer(("127.0.0.1", await self.seeder_port()))
        await wait_for(direct.wait_for_status(DownloadStatus.SEEDING), timeout=12)
        target = config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso"
        self.assertEqual(target.read_bytes(), bytes([1] * 524288))

    async def test_two_hop_tracker_download(self) -> None:
        """Discover the only seeder through an HTTP announce over a two-hop Rust circuit."""
        await self.introduce_nodes()
        await self.overlay(DOWNLOADER).set_tunnel_peers()
        infohash = await self.start_seeding()
        manager = self.download_manager_downloader
        config = await self.add_mock_download_config(manager, 2)
        port = await self.seeder_port()
        peer = IPv4Address("127.0.0.1").packed + port.to_bytes(2, "big")
        announced = Event()

        async def announce(request: web.Request) -> web.Response:
            if "info_hash" in request.query:
                announced.set()
            response = web.Response(body=lt.bencode({b"interval": 60, b"peers": peer}))
            response.enable_compression()
            return response

        tracker = web.Application()
        tracker.router.add_get("/announce", announce)
        runner = web.AppRunner(tracker)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        torrent = FakeTDef(info_hash=infohash)
        torrent.atp.trackers = [f"http://localhost:{runner.addresses[0][1]}/announce"]
        download = await manager.start_download(tdef=torrent, config=config)
        await wait_for(announced.wait(), timeout=12)
        await wait_for(download.wait_for_status(DownloadStatus.SEEDING), timeout=12)
        self.assertFalse(manager.has_session(0))
        self.assertEqual(download.config.get_hops(), 2)
        self.assertEqual((config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso").read_bytes(), bytes([1] * 524288))

    async def test_http_after_udp_on_same_circuit(self) -> None:
        """A DHT packet must not block a tracker request on the same one-hop circuit."""
        node = self.overlay(DOWNLOADER)
        assert node.engine is not None
        settings = node.engine.get_settings()
        settings.min_circuits = settings.max_circuits = 1
        node.engine.set_settings(settings)
        await self.introduce_nodes()
        await node.set_tunnel_peers()
        proxy = ("127.0.0.1", self.download_manager_downloader.socks_listen_ports[0])
        replies: Queue[bytes] = Queue()
        client = Socks5Client(proxy, lambda data, _: replies.put_nowait(data))
        await client.associate_udp()
        assert client.transport is not None
        self.addCleanup(client.transport.close)
        assert client.connection is not None and client.connection.transport is not None
        self.addCleanup(client.connection.transport.close)

        loop = get_running_loop()
        async with timeout(5):
            while not node.count_circuits(hops=1):
                await sleep(0.05)
            circuits = node.engine.get_tunnel_statistics()["circuits"]
            self.assertEqual(len(circuits), 1)
            ping = lt.bencode({b"t": b"aa", b"y": b"q", b"q": b"ping", b"a": {b"id": b"a" * 20}})
            pong = lt.bencode({b"t": b"aa", b"y": b"r", b"r": {b"id": b"b" * 20}})
            with socket(AF_INET, SOCK_DGRAM) as dht:
                dht.setblocking(False)
                dht.bind(("127.0.0.1", 0))
                client.sendto(ping, dht.getsockname())
                packet, addr = await loop.sock_recvfrom(dht, 1024)
                self.assertEqual(packet, ping)
                await loop.sock_sendto(dht, pong, addr)
                self.assertEqual(await replies.get(), pong)

        body = "d6:status2:oke"
        runner = await start_http_server(0, body)
        self.addAsyncCleanup(runner.cleanup)
        async with (
            ClientSession(connector=Socks5Connector(proxy)) as session,
            session.get(f"http://127.0.0.1:{runner.addresses[0][1]}") as response,
        ):
            self.assertEqual(await response.text(), body)
        remaining = node.engine.get_tunnel_statistics()["circuits"]
        self.assertEqual([c.circuit_id for c in remaining], [circuits[0].circuit_id])

    async def test_http_request(self) -> None:
        """
        Test an anonymous HTTP request.
        """
        await self.introduce_nodes()
        await self.overlay(DOWNLOADER).set_tunnel_peers()

        bencoded = "d6:status2:oke"
        runner = await start_http_server(0, bencoded)
        http_port = runner.addresses[-1][1]
        socks_port = self.download_manager_downloader.socks_listen_ports[0]
        async with (
            ClientSession(connector=Socks5Connector(("127.0.0.1", socks_port))) as session,
            session.get(f"http://localhost:{http_port}") as response,
        ):
            body = await response.text()

        self.assertEqual(bencoded, body)
        await runner.cleanup()

    async def test_http_request_split(self) -> None:
        """
        Test an anonymous HTTP request when the response is large enough to require sending multiple packets.
        """
        await self.introduce_nodes()
        await self.overlay(DOWNLOADER).set_tunnel_peers()

        bencoded = "d4:data2000:" + ("0" * 2000) + "e"
        runner = await start_http_server(0, bencoded)
        http_port = runner.addresses[-1][1]
        socks_port = self.download_manager_downloader.socks_listen_ports[0]
        async with (
            ClientSession(connector=Socks5Connector(("127.0.0.1", socks_port))) as session,
            session.get(f"http://localhost:{http_port}") as response,
        ):
            body = await response.text()

        self.assertEqual(bencoded, body)
        await runner.cleanup()
