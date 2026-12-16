from pathlib import Path
from unittest.mock import Mock

from ipv8.test.base import TestBase
from ipv8.test.REST.rest_base import MockRequest, response_to_json
from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT

from tribler.core.restapi.statistics_endpoint import StatisticsEndpoint


class TestStatisticsEndpoint(TestBase):
    """
    Tests for the StatisticsEndpoint class.
    """

    async def test_space_plan(self) -> None:
        """A transfer within the volume needs no second copy."""
        endpoint = StatisticsEndpoint()
        endpoint.session = Mock()
        source = Path.cwd()
        job = Mock(hidden=False)
        job.config.get_dest_dir.return_value = source
        job.config.get_completed_dir.return_value = source / "Done"
        job.lt_status = Mock(total_wanted=40, total_wanted_done=10)
        endpoint.session.download_manager.get_downloads.return_value = [job]
        request = MockRequest("/api/statistics/space-plan", "PUT",
                              {"directory": str(source), "completed_dir": str(source / "Final")})
        plan = await response_to_json(await endpoint.get_space_plan(request))
        self.assertTrue(plan["same_volume"])
        self.assertEqual(30, plan["destination"]["planned"])
        self.assertFalse(plan["incomplete"])

    async def test_space_plan_invalid_path(self) -> None:
        """Malformed paths should not reach the filesystem."""
        endpoint = StatisticsEndpoint()
        endpoint.session = Mock()
        request = MockRequest("/api/statistics/space-plan", "PUT", {"directory": "test", "completed_dir": 123})
        self.assertEqual(400, (await endpoint.get_space_plan(request)).status)

    async def test_tunnel_counts(self) -> None:
        """Report only BitTorrent exit candidates and no peer identities."""
        endpoint = StatisticsEndpoint()
        tunnels = Mock()
        endpoint.tunnel_community = tunnels
        tunnels.engine.get_socks5_statistics.return_value = []
        tunnels.get_peers.return_value = [Mock(), Mock()]

        tunnels.count_circuits.side_effect = lambda hops: 2 if hops == 2 else 0
        for exits in ([], [Mock()]):
            tunnels.get_candidates.return_value = exits
            body = await response_to_json(endpoint.get_tribler_stats(MockRequest("/api/statistics/tribler")))
            stats = body["tribler_statistics"]
            self.assertEqual(2, stats["tunnel_peers"])
            self.assertEqual(len(exits), stats["tunnel_exits"])
            self.assertEqual([2], stats["tunnel_ready_hops"])
            tunnels.get_candidates.assert_called_with(PEER_FLAG_EXIT_BT)

    async def test_get_tribler_stats_no_mds(self) -> None:
        """
        Test if getting Tribler stats without a MetadataStore gives empty Tribler statistics.
        """
        endpoint = StatisticsEndpoint()
        request = MockRequest("/api/statistics/tribler")

        response = endpoint.get_tribler_stats(request)
        response_body_json = await response_to_json(response)
        response_body_json["tribler_statistics"].pop("endpoint_version")

        self.assertEqual({}, response_body_json["tribler_statistics"])

    async def test_get_tribler_stats_with_mds(self) -> None:
        """
        Test if getting Tribler stats forwards MetadataStore statistics.
        """
        endpoint = StatisticsEndpoint()
        endpoint.session = Mock(download_manager=None)
        endpoint.session.mds = Mock(get_db_file_size=Mock(return_value=42), get_num_torrents=Mock(return_value=7))
        endpoint.session.socks_servers = []
        endpoint.session.rust_endpoint = Mock(get_socks5_statistics=Mock(return_value=[]))
        request = MockRequest("/api/statistics/tribler")

        response = endpoint.get_tribler_stats(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(42, response_body_json["tribler_statistics"]["db_size"])
        self.assertEqual(7, response_body_json["tribler_statistics"]["num_torrents"])

    async def test_get_ipv8_stats_no_ipv8(self) -> None:
        """
        Test if getting IPv8 stats without IPv8 gives empty IPv8 statistics.
        """
        endpoint = StatisticsEndpoint()
        request = MockRequest("/api/statistics/ipv8")

        response = endpoint.get_ipv8_stats(request)
        response_body_json = await response_to_json(response)

        self.assertEqual({}, response_body_json["ipv8_statistics"])

    async def test_get_ipv8_stats_with_ipv8(self) -> None:
        """
        Test if getting IPv8 stats forwards the known IPv8 endpoint statistics.
        """
        endpoint = StatisticsEndpoint()
        endpoint.session = Mock(
            ipv8=Mock(),
            rust_endpoint=Mock(get_socket_statistics=Mock(return_value=(0, 7, 0, 42, 0))),
        )
        request = MockRequest("/api/statistics/ipv8")

        response = endpoint.get_ipv8_stats(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(42, response_body_json["ipv8_statistics"]["total_down"])
        self.assertEqual(7, response_body_json["ipv8_statistics"]["total_up"])
