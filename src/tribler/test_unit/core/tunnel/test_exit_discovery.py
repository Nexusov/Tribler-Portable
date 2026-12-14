from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from ipv8_rust_tunnels import PEER_FLAG_EXIT_BT, PEER_FLAG_RELAY

from tribler.core.tunnel.exit_discovery import CONTACT_LIMIT, HISTORY_TTL, ExitDiscovery


class TestExitDiscovery(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "exit-history.json"
        self.overlay = Mock()
        self.overlay.get_candidates.return_value = []
        self.overlay.get_peers.return_value = []
        self.overlay.candidates = {}
        self.exit = Mock(address=("8.8.8.8", 1234), mid=b"exit")
        self.relay = Mock(address=("9.9.9.9", 4321), mid=b"relay")
        self.overlay.candidates = {self.exit: [PEER_FLAG_EXIT_BT], self.relay: [PEER_FLAG_RELAY]}
        self.overlay.network.get_introductions_from.return_value = [self.exit.address]
        self.overlay.engine.get_tunnel_statistics.return_value = {
            "circuits": [Mock(circuit_id=1, circuit_type="Data", state="Ready",
                              hops=[Mock(mid=b"exit", is_verified=True)])]
        }

    def test_only_ready_data_routes_seed_next_run(self) -> None:
        discovery = ExitDiscovery(self.overlay, self.path)
        discovery.remember(2)
        self.assertFalse(self.path.exists())
        discovery.remember(1)
        self.assertNotIn("exit", self.path.read_text())
        self.overlay.candidates.clear()
        restarted = ExitDiscovery(self.overlay, self.path)
        self.assertEqual({self.relay.address, self.exit.address}, set(restarted.contacts))
        self.assertEqual({}, self.overlay.candidates)

    def test_history_is_bounded_and_expires(self) -> None:
        with patch("time.time", return_value=1000):
            discovery = ExitDiscovery(self.overlay, self.path)
            for port in range(1, CONTACT_LIMIT + 10):
                self.exit.address = ("8.8.8.8", port)
                discovery.remember(1)
            self.assertLessEqual(len(ExitDiscovery(self.overlay, self.path).contacts), CONTACT_LIMIT)
        with patch("time.time", return_value=1001 + HISTORY_TTL):
            self.assertFalse(ExitDiscovery(self.overlay, self.path).contacts)

    def test_damaged_and_non_public_contacts_ignored(self) -> None:
        for data in ("{", "null", json.dumps([[1000, "127.0.0.1", 43], [1000, "10.0.0.1", 50],
                                               [1000, "8.8.8.8", 0], ["invalid"]])):
            with patch("time.time", return_value=1000):
                self.path.write_text(data)
                self.assertFalse(ExitDiscovery(self.overlay, self.path).contacts)

    def test_parallel_introductions_stop_when_ready(self) -> None:
        other = Mock(address=("1.1.1.1", 321))
        self.overlay.get_peers.return_value = [self.relay, other]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.step()
        self.assertEqual({self.relay, other}, {args[0][0] for args in self.overlay.send_introduction_request.call_args_list})
        self.overlay.get_candidates.return_value = [self.exit]
        discovery.step()
        self.assertEqual(2, self.overlay.send_introduction_request.call_count)

    def test_pending_download_walks_orphan_within_budget(self) -> None:
        orphan = ("1.1.1.1", 4321)
        self.overlay.get_peers.return_value = [self.relay, Mock(address=("8.8.4.4", 1234))]
        self.overlay.get_walkable_addresses.return_value = [orphan]
        self.overlay.network.get_walkable_addresses.return_value = [orphan]
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        discovery.step()
        self.overlay.walk_to.assert_called_once_with(orphan)
        self.overlay.send_introduction_request.assert_called_once()
        discovery.step()
        self.overlay.walk_to.assert_called_once_with(orphan)

    def test_pending_walk_only_uses_public_unverified_tunnel_addresses(self) -> None:
        public = ("1.1.1.1", 4321)
        other_service = ("8.8.4.4", 1234)
        private = ("10.0.0.1", 1234)
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.get_walkable_addresses.return_value = [public, private, self.exit.address]
        self.overlay.network.get_walkable_addresses.return_value = [public, private, other_service]
        self.overlay.network.get_introductions_from.return_value = [public, other_service, self.exit.address, private]
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        discovery.step()
        discovery.step()
        self.overlay.walk_to.assert_called_once_with(public)

    def test_orphan_walk_requires_pending_download(self) -> None:
        orphan = ("1.1.1.1", 4321)
        self.overlay.get_walkable_addresses.return_value = [orphan]
        self.overlay.network.get_walkable_addresses.return_value = [orphan]
        discovery = ExitDiscovery(self.overlay, None)
        discovery.step()
        self.overlay.walk_to.assert_not_called()
        discovery.set_waiting(True)
        discovery.step()
        self.overlay.walk_to.assert_called_once_with(orphan)

    def test_pending_download_retries_in_short_intervals(self) -> None:
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        with patch("time.monotonic", return_value=discovery.deadline + 1):
            discovery.step()
            self.overlay.send_introduction_request.assert_not_called()
        with patch("time.monotonic", return_value=discovery.deadline + 60):
            discovery.step()
            self.overlay.send_introduction_request.assert_called_once_with(self.relay)
        discovery.set_waiting(False)
        with patch("time.monotonic", return_value=discovery.deadline + 60):
            discovery.step()
            self.overlay.send_introduction_request.assert_called_once()

    def test_idle_search_has_deadline_and_can_restart(self) -> None:
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.deadline = 0
        discovery.step()
        self.overlay.send_introduction_request.assert_not_called()
        discovery.set_waiting(True)
        discovery.step()
        self.overlay.send_introduction_request.assert_called_once_with(self.relay)
