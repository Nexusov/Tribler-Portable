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
        self.overlay.bootstrappers = []
        self.overlay.get_walkable_addresses.return_value = []
        self.overlay.network.get_walkable_addresses.return_value = []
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

    def test_closed_endpoint_skips_pending_walk(self) -> None:
        self.overlay.endpoint.is_open.return_value = False
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        discovery.step()
        self.overlay.send_introduction_request.assert_not_called()

    def test_advertised_exit_does_not_stop_a_pending_search(self) -> None:
        self.overlay.get_candidates.return_value = [self.exit]
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        discovery.step()
        self.overlay.send_introduction_request.assert_called_once_with(self.relay)
        discovery.set_waiting(False)
        self.overlay.get_peers.return_value = [self.exit]
        discovery.step()
        self.overlay.send_introduction_request.assert_called_once()

    def test_no_candidates_asks_for_independent_introduction_early(self) -> None:
        """A stalled search can reach a new neighborhood before the first timeout."""
        bootstrap = Mock(initialized=True)
        self.overlay.bootstrappers = [bootstrap]
        self.overlay.get_peers.return_value = [self.relay, self.exit]
        with patch("time.monotonic", return_value=0):
            discovery = ExitDiscovery(self.overlay, None)
            discovery.set_waiting(True)
        with patch("time.monotonic", return_value=12):
            discovery.step()
            bootstrap.keep_alive.assert_called_once_with(self.overlay)
            self.overlay.send_introduction_request.assert_called_once()
            discovery.step()
            bootstrap.keep_alive.assert_called_once()
        discovery.set_waiting(False)
        with patch("time.monotonic", return_value=24):
            discovery.step()
            bootstrap.keep_alive.assert_called_once()

    def test_unanswered_hint_does_not_consume_relay_refresh_slots(self) -> None:
        """A silent hint should not be retried on every relay refresh."""
        self.overlay.get_walkable_addresses.return_value = [self.exit.address]
        self.overlay.network.get_walkable_addresses.return_value = [self.exit.address]
        self.overlay.get_peers.return_value = [self.relay]
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        with patch("time.monotonic", return_value=0):
            discovery.step()
        with patch("time.monotonic", return_value=10):
            discovery.step()
        self.overlay.walk_to.assert_called_once_with(self.exit.address)
        self.assertEqual(2, self.overlay.send_introduction_request.call_count)
        with patch("time.monotonic", return_value=31):
            discovery.step()
        self.assertEqual(2, self.overlay.walk_to.call_count)

    def test_responsive_hint_returns_to_normal_refresh(self) -> None:
        """A verified reply makes a new peer eligible for ordinary relay refreshes."""
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        self.overlay.get_walkable_addresses.return_value = [self.relay.address]
        self.overlay.network.get_walkable_addresses.return_value = [self.relay.address]
        with patch("time.monotonic", return_value=0):
            discovery.step()
            discovery.introduced(self.relay.address, self.exit.address)
        self.overlay.get_walkable_addresses.return_value = []
        self.overlay.get_peers.return_value = [self.relay]
        with patch("time.monotonic", return_value=10):
            discovery.step()
        self.overlay.send_introduction_request.assert_called_once_with(self.relay)

    def test_prefer_fresh_tunnel_introduction(self) -> None:
        """Try new addresses while the peer's introduction is still fresh."""
        old, fresh = self.relay.address, self.exit.address
        self.overlay.get_walkable_addresses.return_value = [old, fresh]
        self.overlay.network.get_walkable_addresses.return_value = [old, fresh]
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        discovery.introduced(self.relay.address, fresh)
        discovery.introduced(self.relay.address, ("10.0.0.1", 8090))
        discovery.step()
        self.overlay.walk_to.assert_called_once_with(fresh)
        discovery.step()
        self.assertEqual(old, self.overlay.walk_to.call_args.args[0])

    def test_retry_uses_one_bootstrap_slot_without_flooding(self) -> None:
        bootstrapper = Mock(initialized=True)
        self.overlay.bootstrappers = [bootstrapper]
        self.overlay.get_peers.return_value = [self.relay, self.exit]
        self.overlay.get_walkable_addresses.return_value = []
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        with patch("time.monotonic", return_value=discovery.deadline + 60):
            discovery.step()
            bootstrapper.keep_alive.assert_called_once_with(self.overlay)
            self.overlay.send_introduction_request.assert_called_once()
            discovery.step()
            bootstrapper.keep_alive.assert_called_once()

    def test_retry_rechecks_only_recent_missing_contacts_within_budget(self) -> None:
        discovery = ExitDiscovery(self.overlay, None)
        discovery.set_waiting(True)
        known = self.relay.address
        missing = self.exit.address
        expired = ("1.1.1.1", 321)
        discovery.contacts = {missing: 1000, expired: 0, known: 1000}
        self.overlay.get_peers.return_value = [self.relay]
        self.overlay.bootstrappers = [Mock(initialized=True)]
        self.overlay.get_walkable_addresses.return_value = [expired]
        self.overlay.network.get_walkable_addresses.return_value = [expired]
        retry = discovery.deadline + 60
        with patch("time.monotonic", return_value=retry), patch("time.time", return_value=HISTORY_TTL):
            discovery.step()
        self.overlay.walk_to.assert_called_once_with(missing)
        self.overlay.send_introduction_request.assert_not_called()
        self.assertFalse(self.overlay.get_candidates(PEER_FLAG_EXIT_BT))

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
