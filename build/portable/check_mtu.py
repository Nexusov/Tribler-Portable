"""Exercise uTP recovery on a two-hop loopback path with a 1500-byte IPv4 MTU."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

# IPv4/UDP, IPv8 prefix, data cell header and two encryption layers.
PAYLOAD_LIMIT = 1500 - 28 - 22 - 22 - 2 * 24
RETRY_WINDOW = 1300
RETRY_DEADLINE = 60


class DatagramLink(asyncio.DatagramProtocol):
    """Emulate a route that drops oversized replies without an ICMP response."""

    def __init__(self, port: int) -> None:
        self.seed = ("127.0.0.1", port)
        self.client: tuple[str, int] | None = None
        self.windows: list[int] = []
        self.missing_sequence: bytes | None = None
        self.saw_loss = asyncio.Event()
        self.retried = asyncio.Event()

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:
        self.transport = transport

    def datagram_received(self, packet: bytes, address: tuple[str, int]) -> None:
        if address == self.seed:
            # Some hosts never probe the MTU. Leave one gap on the first connection
            # so recovery is exercised even when all packets fit.
            if len(self.windows) == 1 and packet[0] == 0x01 and len(packet) > 1000:
                sequence = packet[16:18]
                if self.missing_sequence is None:
                    self.missing_sequence = sequence
                if sequence == self.missing_sequence:
                    return
            if len(packet) > PAYLOAD_LIMIT:
                return
            if self.client:
                self.transport.sendto(packet, self.client)
            return

        self.client = address
        if packet[0] == 0x41:  # uTP SYN
            if self.saw_loss.is_set():
                self.retried.set()
            self.windows.append(0)
        elif packet[0] in (0x01, 0x21) and self.windows:
            window = int.from_bytes(packet[12:16], "big")
            self.windows[-1] = max(window, self.windows[-1])
        if self.missing_sequence and packet[:2] == b"\x21\x01":  # STATE with a selective acknowledgement
            self.saw_loss.set()
        self.transport.sendto(packet, self.seed)


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[2]
    lib = Path(sys.argv.pop()).resolve()
    sys.path[:0] = [str(repo / "src"), str(repo / "pyipv8"), str(lib), str(lib / "library.zip")]
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    from tribler.test_integration import test_anon_download as tunnels

    class PathMtu(tunnels.TestAnonymousDownload):
        MAX_TEST_TIME = 130

        async def test_retry_after_loss(self) -> None:
            await self.introduce_nodes()
            node = self.overlay(tunnels.DOWNLOADER)
            await node.set_tunnel_peers()
            infohash = await self.start_seeding()
            manager = self.download_manager_downloader
            config = await self.add_mock_download_config(manager, 2)
            link = DatagramLink(await self.seeder_port())
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: link, local_addr=("127.0.0.1", 0)
            )
            self.addCleanup(transport.close)
            download = await manager.start_download(tdef=tunnels.FakeTDef(info_hash=infohash), config=config)
            handle = await download.get_handle()
            async with asyncio.timeout(10):
                while not node.count_circuits(hops=2):
                    await asyncio.sleep(0.1)
            handle.connect_peer(transport.get_extra_info("sockname"))
            await asyncio.wait_for(link.saw_loss.wait(), timeout=10)
            # Let libtorrent reconnect on its own without pausing or re-adding the peer.
            await asyncio.wait_for(link.retried.wait(), timeout=RETRY_DEADLINE)
            await asyncio.wait_for(download.wait_for_status(tunnels.DownloadStatus.SEEDING), timeout=45)
            self.assertGreaterEqual(len(link.windows), 2)
            self.assertGreater(link.windows[0], RETRY_WINDOW)
            self.assertGreater(link.windows[-1], 0)
            self.assertLessEqual(link.windows[-1], RETRY_WINDOW)
            self.assertFalse(manager.has_session(0))
            target = config.get_dest_dir() / "ubuntu-15.04-desktop-amd64.iso"
            self.assertEqual(target.read_bytes(), bytes([1] * 524288))

    unittest.main(argv=["check_mtu", "-v", "PathMtu.test_retry_after_loss"])
