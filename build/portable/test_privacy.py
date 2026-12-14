"""Verify that opt-in tunnel-only downloads do not overwrite existing direct jobs."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

import libtorrent as lt

from tribler.core.libtorrent.download_manager.download import Download
from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_manager import DownloadManager
from tribler.core.libtorrent.restapi.downloads_endpoint import DownloadsEndpoint
from tribler.core.libtorrent.restapi.torrentinfo_endpoint import TorrentInfoEndpoint
from tribler.core.libtorrent.torrentdef import TorrentDef
from tribler.core.notifier import Notifier
from tribler.tribler_config import TriblerConfigManager


class StrictDownloadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "portable.ini").touch()
        self.settings = TriblerConfigManager(self.root / "configuration.json")
        self.settings.configuration = deepcopy(self.settings.configuration)
        self.settings.set("state_dir", str(self.root / "Data"))
        self.settings.set("libtorrent/download_defaults/strict_anonymity", True)
        self.settings.set("libtorrent/download_defaults/saveas", str(self.root / "Downloads"))
        self.manager = self.make_manager()
        self.manager.socks_listen_ports = [1080]
        self.downloads = DownloadsEndpoint(self.manager)
        self.addAsyncCleanup(self.downloads.shutdown_task_manager)

    def make_manager(self) -> DownloadManager:
        manager = DownloadManager(self.settings, Notifier(), Mock(name="metadata"))
        self.addAsyncCleanup(manager.shutdown_task_manager)
        return manager

    async def test_direct_listeners_survive_session_restore(self) -> None:
        self.settings.set("libtorrent/download_defaults/strict_anonymity", False)
        for option in ("dht", "lsd", "upnp", "natpmp"):
            self.settings.set(f"libtorrent/{option}", False)
        self.settings.set("libtorrent/listen_interface", "127.0.0.1")
        self.settings.set("libtorrent/port", 49161)
        self.settings.set("libtorrent/listen_interface_v6", "::1")
        self.settings.set("libtorrent/port_v6", 49162)
        manager = self.make_manager()
        manager.state_dir.mkdir(parents=True, exist_ok=True)
        saved = lt.session({"listen_interfaces": "127.0.0.1:0", "enable_dht": False})
        (manager.state_dir / "lt.state").write_bytes(lt.bencode(saved.save_state()))
        session = manager.create_session()
        self.assertEqual("127.0.0.1:49161,[::1]:49162", session.get_settings()["listen_interfaces"])
        self.assertEqual(lt.default_settings()["peer_timeout"], session.get_settings()["peer_timeout"])

    async def test_tunnel_keepalives_preserve_proxy_only_transport(self) -> None:
        self.settings.set("libtorrent/dht", False)
        session = self.manager.create_session(1)
        settings = session.get_settings()
        self.assertEqual(80, settings["peer_timeout"])
        self.assertTrue(settings["anonymous_mode"])
        self.assertTrue(settings["proxy_peer_connections"])
        self.assertTrue(settings["proxy_tracker_connections"])
        self.assertTrue(settings["enable_outgoing_utp"])
        self.assertFalse(settings["enable_outgoing_tcp"])
        self.assertFalse(settings["enable_incoming_tcp"])

    async def test_only_retry_failed_http_announces(self) -> None:
        task = Mock()
        ok, failed, udp = "http://ok.invalid", "http://failed.invalid", "udp://other.invalid"
        task.handle.trackers.return_value = [{"url": url} for url in (ok, failed, udp, "http://new.invalid")]
        task.tracker_status = {ok: (0, "Working"), failed: (-1, "Error"), udp: (-1, "Error")}
        Download.retry_failed_trackers(task)
        task.handle.force_reannounce.assert_called_once_with(0, 1)

    async def test_setting_is_read_once_per_session(self) -> None:
        self.settings.set("libtorrent/download_defaults/strict_anonymity", False)
        self.assertTrue(self.manager.strict_anonymity)
        self.assertFalse(self.make_manager().strict_anonymity)

    async def test_direct_magnet_is_rejected(self) -> None:
        uri = "magnet:?xt=urn:btih:" + "ab" * 20
        request = Mock(json=AsyncMock(return_value={"uri": uri, "anon_hops": 0}))
        with patch.object(self.manager, "start_handle", new_callable=AsyncMock) as start:
            response = await self.downloads.add_download(request)
        self.assertEqual(response.status, 400)
        self.assertIn("Strict anonymity", json.loads(response.text)["error"]["message"])
        start.assert_not_awaited()
        self.assertFalse(self.manager.downloads)

    async def test_http_import_rejected_before_fetching_redirects(self) -> None:
        endpoint = TorrentInfoEndpoint(self.manager)
        self.addAsyncCleanup(endpoint.shutdown_task_manager)
        uri = "https://example.invalid/torrent"
        request = Mock(json=AsyncMock(return_value={"uri": uri}))
        with patch("tribler.core.libtorrent.restapi.torrentinfo_endpoint.unshorten") as unshorten:
            response = await endpoint.get_torrent_info(request)
            unshorten.assert_not_awaited()
        self.assertEqual(response.status, 400)
        with patch("tribler.core.libtorrent.download_manager.download_manager.unshorten") as unshorten:
            with self.assertRaisesRegex(ValueError, "Strict anonymity"):
                await self.manager.start_download_from_uri(uri)
            unshorten.assert_not_awaited()

    async def test_switch_to_direct_does_not_remove_active_download(self) -> None:
        download = Mock(save_resume_data=AsyncMock())
        infohash = b"x" * 20
        self.manager.downloads[infohash] = download
        request = Mock(match_info={"infohash": infohash.hex()}, json=AsyncMock(return_value={"anon_hops": 0}))
        response = await self.downloads.update_download(request)
        self.assertEqual(response.status, 400)
        self.assertIs(self.manager.get_download(infohash), download)
        download.save_resume_data.assert_not_awaited()

    async def test_direct_checkpoint_and_partial_files_remain_intact(self) -> None:
        infohash = b"x" * 20
        config = DownloadConfig.from_defaults(self.settings)
        config.set_hops(0)
        path = self.manager.get_checkpoint_dir() / f"{infohash.hex()}.conf"
        path.parent.mkdir(parents=True)
        config.write(str(path))
        original = path.read_bytes()
        parts = config.get_dest_dir() / f".{infohash.hex()}.parts"
        parts.parent.mkdir()
        parts.touch()

        with self.assertLogs(level="WARNING"):
            await self.manager.load_checkpoints()
        self.manager.clear_orphaned_parts()
        self.assertTrue(parts.is_file())
        self.assertEqual(path.read_bytes(), original)
        response = await self.downloads.get_downloads(Mock(query={}))
        counters = json.loads(response.text)["checkpoints"]
        self.assertTrue(counters["strict_anonymity"])
        self.assertEqual(counters["blocked"], 1)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            await self.manager.start_download(tdef=Mock(infohash=infohash))

    async def test_missing_socks_server_blocks_activation(self) -> None:
        self.manager.socks_listen_ports = [0]
        with self.assertRaisesRegex(ValueError, "SOCKS"):
            await self.manager.start_download()

    async def test_allowed_jobs_keep_their_session(self) -> None:
        self.settings.set("libtorrent/download_defaults/strict_anonymity", False)
        for hops in (1, -1, 0):
            with self.subTest(hops=hops):
                manager = self.manager if hops else self.make_manager()
                config = DownloadConfig.from_defaults(self.settings)
                config.set_hops(hops)
                magnet = "magnet:?xt=urn:btih:" + f"{hops + 2:02x}" * 20
                tdef = TorrentDef(lt.parse_magnet_uri(magnet))
                with patch.object(manager, "start_handle", new_callable=AsyncMock) as start:
                    job = await manager.start_download(tdef=tdef, config=config, hidden=hops == -1,
                                                       checkpoint_disabled=True)
                self.addAsyncCleanup(job.shutdown_task_manager)
                start.assert_awaited_once()
                self.assertEqual(job.config.get_hops(), hops)
