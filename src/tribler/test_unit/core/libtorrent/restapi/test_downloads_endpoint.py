"""
Keep this text for the test_stream test.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call, mock_open, patch

import libtorrent
from aiohttp.web_urldispatcher import UrlMappingMatchInfo
from ipv8.test.base import TestBase
from ipv8.test.REST.rest_base import BodyCapture, MockRequest, response_to_bytes, response_to_json

from tribler.core.libtorrent.download_manager.download import Download
from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_state import DownloadStatus
from tribler.core.libtorrent.download_manager.stream import Stream
from tribler.core.libtorrent.restapi.downloads_endpoint import DownloadsEndpoint
from tribler.core.libtorrent.torrentdef import TorrentDef
from tribler.core.restapi.rest_endpoint import HTTP_BAD_REQUEST, HTTP_INTERNAL_SERVER_ERROR, HTTP_NOT_FOUND
from tribler.test_unit.core.libtorrent.mocks import TORRENT_WITH_DIRS_CONTENT, TORRENT_WITH_VIDEO, FakeTDef
from tribler.test_unit.mocks import MockTriblerConfigManager


class StreamRequest(MockRequest):
    """
    A MockRequest that mimics StreamRequests.
    """

    __slots__ = ["http_range"]

    def __init__(self, query: dict, infohash: str, fileindex: int, **kwargs) -> None:
        """
        Create a new StreamRequest.
        """
        super().__init__(f"/downloads/{infohash}/stream/{fileindex}", "GET", query)
        self._infohash = infohash
        self._fileindex = fileindex
        self._payload_writer = BodyCapture()
        self.http_range = Mock(**kwargs)

    def get_transmitted(self) -> bytes:
        """
        Get the received bytes from the writer.
        """
        return self._payload_writer.getvalue()

    @property
    def match_info(self) -> UrlMappingMatchInfo:
        """
        Get the match info (the infohash in the url).
        """
        return UrlMappingMatchInfo({"infohash": self._infohash, "fileindex": self._fileindex}, Mock())


class TestDownloadsEndpoint(TestBase):
    """
    Tests for the DownloadsEndpoint class.
    """

    def setUp(self) -> None:
        """
        Create a mocked DownloadManager and a DownloadsEndpoint.
        """
        super().setUp()
        self.download_manager = Mock()
        self.download_manager.config = MockTriblerConfigManager()
        self.endpoint = DownloadsEndpoint(self.download_manager)

    def set_loaded_downloads(self, downloads: list[Download] | None = None) -> None:
        """
        Set the status for all checkpoints being loaded.
        """
        self.download_manager.get_downloads = Mock(return_value=downloads or [])
        self.download_manager.checkpoints_count = len(downloads)
        self.download_manager.checkpoints_loaded = len(downloads)
        self.download_manager.all_checkpoints_are_loaded = True

    def test_wait_for_matching_exit_after_dht_timeout(self) -> None:
        """A running libtorrent handle does not imply a usable anonymous route."""
        download = Mock()
        download.config.get_hops.return_value = 2
        state = download.get_state.return_value
        state.get_status.return_value = DownloadStatus.DOWNLOADING
        state.lt_status.paused = False
        state.lt_status.num_peers = 0
        tunnel = Mock()
        tunnel.count_circuits.return_value = 0
        self.endpoint.tunnel_community = tunnel
        self.assertEqual(self.endpoint._get_extended_status(download), DownloadStatus.EXIT_NODES)
        tunnel.count_circuits.assert_called_with(hops=2)
        tunnel.count_circuits.return_value = 1
        self.assertEqual(self.endpoint._get_extended_status(download), DownloadStatus.DOWNLOADING)
        tunnel.count_circuits.return_value = 0
        state.lt_status.num_peers = 1
        self.assertEqual(self.endpoint._get_extended_status(download), DownloadStatus.DOWNLOADING)
        state.lt_status.paused = True
        state.get_status.return_value = DownloadStatus.STOPPED
        self.assertEqual(self.endpoint._get_extended_status(download), DownloadStatus.STOPPED)

    def create_mock_download(self) -> Download:
        """
        Create a mocked Download.
        """
        config = DownloadConfig(DownloadConfig.get_parser())
        config.set_dest_dir(Path(""))
        return Download(FakeTDef(), self.download_manager, config, hidden=False, checkpoint_disabled=True)

    def test_create_dconf_safe_default_safe(self) -> None:
        """
        Test if a default safe config can be overwritten to be safe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", True)

        dconf, _ = self.endpoint.create_dconfig_from_params({"safe_seeding": 1})

        self.assertTrue(dconf.get_safe_seeding())

    def test_create_dconf_unsafe_default_safe(self) -> None:
        """
        Test if a default safe config can be overwritten to be unsafe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", True)

        dconf, _ = self.endpoint.create_dconfig_from_params({"safe_seeding": 0})

        self.assertFalse(dconf.get_safe_seeding())

    def test_create_dconf_unset_default_safe(self) -> None:
        """
        Test if a default safe config can be overwritten to be unsafe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", True)

        dconf, _ = self.endpoint.create_dconfig_from_params({})

        self.assertTrue(dconf.get_safe_seeding())

    def test_create_dconf_safe_default_unsafe(self) -> None:
        """
        Test if a default unsafe config can be overwritten to be safe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", False)

        dconf, _ = self.endpoint.create_dconfig_from_params({"safe_seeding": 1})

        self.assertTrue(dconf.get_safe_seeding())

    def test_create_dconf_unsafe_default_unsafe(self) -> None:
        """
        Test if a default unsafe config can be overwritten to be unsafe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", False)

        dconf, _ = self.endpoint.create_dconfig_from_params({"safe_seeding": 0})

        self.assertFalse(dconf.get_safe_seeding())

    def test_create_dconf_unset_default_unsafe(self) -> None:
        """
        Test if a default unsafe config can be overwritten to be unsafe.
        """
        self.download_manager.config.set("libtorrent/download_defaults/safeseeding_enabled", False)

        dconf, _ = self.endpoint.create_dconfig_from_params({})

        self.assertFalse(dconf.get_safe_seeding())

    async def test_get_downloads_unloaded(self) -> None:
        """
        Test if a clean response is returned if the checkpoints are not loaded yet.
        """
        self.download_manager.checkpoints_count = 1
        self.download_manager.checkpoints_loaded = 0
        self.download_manager.all_checkpoints_are_loaded = False
        self.download_manager.get_downloads = Mock(return_value=[])
        request = MockRequest("/api/downloads", query={})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual([], response_body_json["downloads"])
        self.assertEqual(1, response_body_json["checkpoints"]["total"])
        self.assertEqual(0, response_body_json["checkpoints"]["loaded"])
        self.assertFalse(response_body_json["checkpoints"]["all_loaded"])

    async def test_get_downloads_no_downloads(self) -> None:
        """
        Test if an empty list is returned if there are no downloads.
        """
        self.set_loaded_downloads([])
        request = MockRequest("/api/downloads", query={})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual([], response_body_json["downloads"])
        self.assertEqual(0, response_body_json["checkpoints"]["total"])
        self.assertEqual(0, response_body_json["checkpoints"]["loaded"])
        self.assertTrue(response_body_json["checkpoints"]["all_loaded"])

    async def test_get_downloads_hidden_download(self) -> None:
        """
        Test if an empty list is returned if there are only hidden downloads.
        """
        self.set_loaded_downloads([Download(FakeTDef(), self.download_manager,
                                            Mock(), hidden=True, checkpoint_disabled=True)])
        request = MockRequest("/api/downloads", query={})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual([], response_body_json["downloads"])
        self.assertEqual(1, response_body_json["checkpoints"]["total"])
        self.assertEqual(1, response_body_json["checkpoints"]["loaded"])
        self.assertTrue(response_body_json["checkpoints"]["all_loaded"])

    async def test_get_downloads_normal_download(self) -> None:
        """
        Test if the information of a normal download is correctly presented.
        """
        self.set_loaded_downloads([self.create_mock_download()])
        request = MockRequest("/api/downloads", query={})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertFalse(response_body_json["downloads"][0]["anon_download"])
        self.assertEqual(".", response_body_json["downloads"][0]["destination"])
        self.assertEqual("", response_body_json["downloads"][0]["error"])
        self.assertEqual(0.0, response_body_json["downloads"][0]["eta"])
        self.assertEqual(0, response_body_json["downloads"][0]["hops"])
        self.assertEqual("0101010101010101010101010101010101010101", response_body_json["downloads"][0]["infohash"])
        self.assertEqual(-1, response_body_json["downloads"][0]["download_limit"])
        self.assertEqual(-1, response_body_json["downloads"][0]["upload_limit"])
        self.assertEqual("test", response_body_json["downloads"][0]["name"])
        self.assertEqual(0, response_body_json["downloads"][0]["num_connected_peers"])
        self.assertEqual(0, response_body_json["downloads"][0]["num_connected_seeds"])
        self.assertEqual(0, response_body_json["downloads"][0]["num_peers"])
        self.assertEqual(0, response_body_json["downloads"][0]["num_seeds"])
        self.assertEqual(0, response_body_json["downloads"][0]["progress"])
        self.assertEqual(0, response_body_json["downloads"][0]["all_time_ratio"])
        self.assertFalse(response_body_json["downloads"][0]["safe_seeding"])
        self.assertEqual(0, response_body_json["downloads"][0]["size"])
        self.assertEqual(0, response_body_json["downloads"][0]["speed_down"])
        self.assertEqual(0, response_body_json["downloads"][0]["speed_up"])
        self.assertEqual("STOPPED", response_body_json["downloads"][0]["status"])
        self.assertEqual(5, response_body_json["downloads"][0]["status_code"])
        self.assertEqual(0, response_body_json["downloads"][0]["time_added"])
        self.assertEqual(0, response_body_json["downloads"][0]["all_time_download"])
        self.assertEqual(0, response_body_json["downloads"][0]["total_pieces"])
        self.assertEqual(0, response_body_json["downloads"][0]["all_time_upload"])
        self.assertEqual([], response_body_json["downloads"][0]["trackers"])
        self.assertEqual(1, response_body_json["checkpoints"]["total"])
        self.assertEqual(1, response_body_json["checkpoints"]["loaded"])
        self.assertTrue(response_body_json["checkpoints"]["all_loaded"])

    async def test_transfer_fields_in_downloads(self) -> None:
        """Expose current transfer state separately from the scheduled folder and download progress."""
        job = self.create_mock_download()
        self.set_loaded_downloads([job])
        job.config.set_completed_dir(Path("Later"))
        job.completion_move_target = "Now"
        job.completion_move_status = "moving"
        job.completion_move_cross_volume = True
        request = MockRequest("/api/downloads", query={})
        response = await response_to_json(await self.endpoint.get_downloads(request))
        item = response["downloads"][0]
        self.assertEqual("Later", item["completed_dir"])
        self.assertEqual("Now", item["completion_move_target"])
        self.assertEqual("moving", item["completion_move_status"])
        self.assertTrue(item["completion_move_cross_volume"])
        self.assertEqual(0, item["completion_move_time"])
        self.assertEqual(0, item["completion_move_retry_at"])

    async def test_invalid_completion_target(self) -> None:
        """Malformed paths are rejected before changing the previously scheduled move."""
        job = self.create_mock_download()
        original = Path.cwd()
        job.config.set_completed_dir(original)
        self.download_manager.get_download.return_value = job
        for invalid in ("relative", 123, None, "path\x00"):
            request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                                  {"state": "move_after_download", "completed_dir": invalid}, {"infohash": "01" * 20})
            self.assertEqual(400, (await self.endpoint.update_download(request)).status)
            self.assertEqual(original, job.config.get_completed_dir())

    async def test_get_downloads_invalid_handle_download(self) -> None:
        """
        Test if a download with an invalid handle doesn't get its tracker info polled, which causes a RuntimeError.
        """
        dl = self.create_mock_download()
        dl.handle = Mock(is_valid = Mock(return_value=False))
        dl.get_tracker_status = Mock(side_effect=RuntimeError("invalid torrent handle used [libtorrent:20]"))
        self.set_loaded_downloads([dl])
        request = MockRequest("/api/downloads", query={})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual(1, len(response_body_json["downloads"]))


    async def test_get_downloads_filter_download_pass(self) -> None:
        """
        Test if the information of a download that passes the filter is correctly presented.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=False), status=Mock(return_value=Mock(pieces=[False])))
        self.set_loaded_downloads([download])
        request = MockRequest("/api/downloads", query={"infohash": "01" * 20, "get_peers": "1",
                                                       "get_pieces": "1", "get_availability": "1"})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual("01" * 20, response_body_json["downloads"][0]["infohash"])
        self.assertEqual([], response_body_json["downloads"][0]["peers"])
        self.assertEqual("", response_body_json["downloads"][0]["pieces"])
        self.assertEqual(0, response_body_json["downloads"][0]["availability"])

    async def test_get_downloads_filter_download_fail(self) -> None:
        """
        Test if the information of a download that does not pass the filter is correctly presented.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=False), status=Mock(return_value=Mock(pieces=[False])))
        self.set_loaded_downloads([download])
        request = MockRequest("/api/downloads", query={"infohash": "02" * 20, "get_peers": "1",
                                                       "get_pieces": "1", "get_availability": "1"})

        response = await self.endpoint.get_downloads(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual("01" * 20, response_body_json["downloads"][0]["infohash"])
        self.assertNotIn("peers", response_body_json["downloads"][0])
        self.assertNotIn("pieces", response_body_json["downloads"][0])
        self.assertNotIn("availability", response_body_json["downloads"][0])

    async def test_add_download_no_uri(self) -> None:
        """
        Test if a graceful error is returned when no uri is given.
        """
        request = MockRequest("/api/downloads", "PUT", {})

        response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("uri parameter missing", response_body_json["error"]["message"])

    async def test_add_download_unsafe_anon_error(self) -> None:
        """
        Test if a graceful error is returned when safe seeding is not enabled in anonymous mode.
        """
        download = self.create_mock_download()
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file",
                                                        "anon_hops": 1, "safe_seeding": 0})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("Cannot set anonymous download without safe seeding enabled",
                         response_body_json["error"]["message"])

    async def test_add_download_default_parameters(self) -> None:
        """
        Test if the default parameters are set when adding a download.
        """
        download = self.create_mock_download()
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file"})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["started"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(0, download.config.get_hops())
        self.assertFalse(download.config.get_safe_seeding())
        self.assertEqual(Path(""), download.config.get_dest_dir())
        self.assertEqual(None, download.config.get_selected_files())

    async def test_magnet_only_metadata(self) -> None:
        """Only an explicit request to stop after metadata may pause the download."""
        download = self.create_mock_download()
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        for option, should_stop in ((False, False), (True, True), ("false", False), ("true", True)):
            with self.subTest(option=option), patch.object(download, "stop_after_metainfo") as stop:
                request = MockRequest("/api/downloads", "PUT", {"uri": "magnet:?xt=urn:btih:" + "01" * 20,
                                                                "only_metadata": option})
                response = await self.endpoint.add_download(request)
                self.assertEqual(200, response.status)
                self.assertEqual(should_stop, stop.called)

    async def test_add_download_custom_parameters(self) -> None:
        """
        Test if the custom parameters are set when adding a download.
        """
        download = self.create_mock_download()
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file", "safe_seeding": 1,
                                                        "selected_files": [0], "destination": "foo", "anon_hops": 1})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["started"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(1, download.config.get_hops())
        self.assertTrue(download.config.get_safe_seeding())
        self.assertEqual(Path("foo"), download.config.get_dest_dir())
        self.assertEqual([0], download.config.get_selected_files())

    async def test_add_download_failed(self) -> None:
        """
        Test if a graceful error is returned when adding a download failed.
        """
        download = self.create_mock_download()
        self.download_manager.start_download_from_uri = AsyncMock(side_effect=Exception("invalid uri"))
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file"})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_INTERNAL_SERVER_ERROR, response.status)
        self.assertEqual("invalid uri", response_body_json["error"]["message"])

    async def test_add_download_with_default_trackers_bad_file(self) -> None:
        """
        Test if a bad trackers file is simply ignored.
        """
        download = self.create_mock_download()
        download.get_handle = AsyncMock(return_value=None)
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        self.download_manager.config = MockTriblerConfigManager()
        self.download_manager.config.set("libtorrent/download_defaults/trackers_file", "testpath.txt")
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file"})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["started"])

    async def test_add_download_with_default_trackers(self) -> None:
        """
        Test if the default trackers are added when adding a download.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True))
        download.get_handle = AsyncMock(return_value=download.handle)
        download.tdef = Mock(infohash=b"\x00" * 20)
        download.tdef.torrent_info.priv = Mock(return_value=False)
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        self.download_manager.config = MockTriblerConfigManager()
        self.download_manager.config.set("libtorrent/download_defaults/trackers_file", "testpath.txt")
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file"})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config), patch("builtins.open", mock_open(read_data=b"http://1\n\nudp://2/\n\n")):
            response = await self.endpoint.add_download(request)
            await download.get_task("Post-handle operations")
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["started"])
        self.assertListEqual([call({"url": b"http://1", "verified": False}),
                              call({"url": b"udp://2/", "verified": False})],
                             download.handle.add_tracker.call_args_list)

    async def test_add_download_with_default_trackers_no_private(self) -> None:
        """
        Test if the default trackers are not added to private torrents.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True))
        download.get_handle = AsyncMock(return_value=download.handle)
        download.tdef = Mock(infohash=b"\x00"*20)
        download.tdef.torrent_info.priv = Mock(return_value=True)
        self.download_manager.start_download_from_uri = AsyncMock(return_value=download)
        self.download_manager.config = MockTriblerConfigManager()
        self.download_manager.config.set("libtorrent/download_defaults/trackers_file", "testpath.txt")
        request = MockRequest("/api/downloads", "PUT", {"uri": "http://127.0.0.1/file"})

        with patch("tribler.core.libtorrent.download_manager.download_config.DownloadConfig.from_defaults",
                   lambda _: download.config), patch("builtins.open", mock_open(read_data=b"http://1\n\nudp://2/\n\n")):
            response = await self.endpoint.add_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["started"])
        self.assertIsNone(download.handle.add_tracker.call_args)

    async def test_delete_download_no_remove_data(self) -> None:
        """
        Test if a graceful error is returned when no remove data is supplied when deleting a download.
        """
        request = MockRequest("/api/downloads/" + "01" * 20, "DELETE", {}, {"infohash": "01" * 20})

        response = await self.endpoint.delete_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("remove_data parameter missing", response_body_json["error"]["message"])

    async def test_delete_download_no_download(self) -> None:
        """
        Test if a graceful error is returned when no download is found for removal.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest("/api/downloads/" + "01" * 20, "DELETE", {"remove_data": False}, {"infohash": "01" * 20})

        response = await self.endpoint.delete_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_delete_download_no_data(self) -> None:
        """
        Test if the requested download is removed without removing data on request.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        self.download_manager.remove_download = AsyncMock()
        request = MockRequest("/api/downloads/" + "01" * 20, "DELETE", {"remove_data": False}, {"infohash": "01" * 20})

        response = await self.endpoint.delete_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(call(download, remove_content=False), self.download_manager.remove_download.call_args)

    async def test_delete_download_with_data(self) -> None:
        """
        Test if the requested download and its data is removed on request.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        self.download_manager.remove_download = AsyncMock()
        request = MockRequest("/api/downloads/" + "01" * 20, "DELETE", {"remove_data": True}, {"infohash": "01" * 20})

        response = await self.endpoint.delete_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(call(download, remove_content=True), self.download_manager.remove_download.call_args)

    async def test_delete_download_delete_failed(self) -> None:
        """
        Test if a graceful error is returned when the deletion of an existing download fails.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        self.download_manager.remove_download = AsyncMock(side_effect=OSError)
        request = MockRequest("/api/downloads/" + "01" * 20, "DELETE", {"remove_data": False}, {"infohash": "01" * 20})

        response = await self.endpoint.delete_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_INTERNAL_SERVER_ERROR, response.status)
        self.assertTrue(response_body_json["error"]["handled"])
        self.assertEqual("OSError: ", response_body_json["error"]["message"])

    async def test_update_download_no_download(self) -> None:
        """
        Test if a graceful error is returned when no download is found to update.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_update_download_anon_hops_garbage(self) -> None:
        """
        Test if anon hops can only exist as the only parameter.
        """
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"anon_hops": 1, "foo": "bar"},
                              {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("anon_hops must be the only parameter in this request", response_body_json["error"]["message"])

    async def test_update_download_anon_hops_update(self) -> None:
        """
        Test if anon hops can be updated.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        self.download_manager.update_hops = AsyncMock()
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"anon_hops": 1}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])

    async def test_update_download_anon_hops_update_failed(self) -> None:
        """
        Test if a graceful error is returned when updating the anon hops failed.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        self.download_manager.update_hops = AsyncMock(side_effect=OSError)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"anon_hops": 1}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_INTERNAL_SERVER_ERROR, response.status)
        self.assertTrue(response_body_json["error"]["handled"])
        self.assertEqual("OSError: ", response_body_json["error"]["message"])

    async def test_update_download_selected_files_out_of_range(self) -> None:
        """
        Test if a graceful error is returned when the selected files are out of range.
        """
        download = self.create_mock_download()
        download.tdef.metainfo = {b"info": {b"files": [{b"path": {b"hi.txt"}, b"length": 0}]}}
        download.tdef.get_file_indices = Mock(return_value=[0])
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"selected_files": [99999999999]},
                              {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("index out of range", response_body_json["error"]["message"])

    async def test_update_download_selected_files(self) -> None:
        """
        Test if the selected files of a download can be updated.
        """
        download = self.create_mock_download()
        download.tdef.metainfo = {b"info": {b"files": [{b"path": {b"hi.txt"}, b"length": 0}]}}
        download.tdef.get_file_indices = Mock(return_value=[0])
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"selected_files": [0]}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])

    async def test_update_download_unknown_state(self) -> None:
        """
        Test if a graceful error is returned when a download is set to an unknown state.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"state": "foo"}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("unknown state parameter", response_body_json["error"]["message"])

    async def test_update_download_state_resume(self) -> None:
        """
        Test if a download can be set to the resume state.
        """
        download = self.create_mock_download()
        download.config.set_user_stopped(True)
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"state": "resume"}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertFalse(download.config.get_user_stopped())

    async def test_update_download_state_stop(self) -> None:
        """
        Test if a download can be set to the stopped state.
        """
        download = self.create_mock_download()
        download.config.set_user_stopped(False)
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"state": "stop"}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertTrue(download.config.get_user_stopped())

    async def test_update_download_state_recheck(self) -> None:
        """
        Test if a download can be set to the recheck state.
        """
        download = self.create_mock_download()
        download.tdef = Mock(infohash=b"\x01" * 20)
        download.handle = Mock(is_valid=Mock(return_value=True))
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {"state": "recheck"}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(call(), download.handle.force_recheck.call_args)

    async def test_manual_move_during_automatic_transfer(self) -> None:
        """A second transfer must not replace the target while libtorrent is still moving data."""
        download = self.create_mock_download()
        download.completion_move_status = "moving"
        download.handle = Mock()
        self.download_manager.get_download.return_value = download
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                              {"state": "move_storage", "dest_dir": str(Path(__file__).parent)},
                              {"infohash": "01" * 20})
        response = await self.endpoint.update_download(request)
        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        download.handle.move_storage.assert_not_called()

    async def test_update_download_state_move_storage_no_dest_dir(self) -> None:
        """
        Test if a graceful error is returned when no dest dir is specified when setting the move storage state.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                              {"state": "move_storage", "dest_dir": "I don't exist"}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_BAD_REQUEST, response.status)
        self.assertEqual("Target directory (I don't exist) does not exist", response_body_json["error"]["message"])

    async def test_change_completed_dir(self) -> None:
        """A planned transfer can be edited without touching active storage."""
        download = self.create_mock_download()
        self.download_manager.get_download.return_value = download
        original = download.config.get_dest_dir()
        for folder in (str(Path.cwd()), str(Path.cwd().parent), ""):
            request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                                  {"state": "move_after_download", "completed_dir": folder}, {"infohash": "01" * 20})
            response = await self.endpoint.update_download(request)
            self.assertEqual(200, response.status)
            self.assertEqual(download.config.get_dest_dir(), original)
            self.assertEqual(str(download.config.get_completed_dir() or ""), folder)

    async def test_edit_completed_transfer_only_when_pending(self) -> None:
        """Already moved jobs cannot silently trigger another automatic transfer."""
        download = self.create_mock_download()
        download.lt_status = Mock(is_finished=True)
        self.download_manager.get_download.return_value = download
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                              {"state": "move_after_download", "completed_dir": str(Path.cwd())}, {"infohash": "01" * 20})
        self.assertEqual(400, (await self.endpoint.update_download(request)).status)
        download.config.set_completed_dir(Path.cwd().parent)
        download.completion_move_status = "space"
        self.assertEqual(200, (await self.endpoint.update_download(request)).status)
        self.assertEqual(Path.cwd(), download.config.get_completed_dir())
        download.completion_move_status = "moving"
        self.assertEqual(400, (await self.endpoint.update_download(request)).status)

    async def test_update_download_state_move_storage(self) -> None:
        """A manual transfer on a partial download preserves its planned target until success."""
        download = self.create_mock_download()
        download.tdef = TorrentDef.load_from_memory(TORRENT_WITH_DIRS_CONTENT)
        self.download_manager.completion_move_lock = asyncio.Lock()
        download.lt_status = Mock(is_finished=False, moving_storage=False, total_wanted=100, total_wanted_done=15)
        download.handle = Mock(is_valid=Mock(return_value=True), status=Mock(return_value=download.lt_status))
        self.download_manager.get_download.return_value = download
        original = download.config.get_dest_dir()
        planned = Path.cwd().parent
        download.config.set_completed_dir(planned)
        destination = Path(__file__).parent
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH",
                              {"state": "move_storage", "dest_dir": str(destination)}, {"infohash": "01" * 20})
        pending = asyncio.create_task(self.endpoint.update_download(request))
        async with asyncio.timeout(3):
            while not download.handle.move_storage.called and not pending.done():
                await asyncio.sleep(0.01)
        self.assertEqual(original, download.config.get_dest_dir())
        self.assertEqual(call(str(destination), libtorrent.move_flags_t.fail_if_exist),
                         download.handle.move_storage.call_args)
        download.finish_completion_move(destination)
        response = await pending
        self.assertEqual(200, response.status)
        self.assertEqual(destination, download.config.get_dest_dir())
        self.assertEqual(planned, download.config.get_completed_dir())
        self.assertEqual(0, download.config.get_move_time())

    async def test_update_download_nothing(self) -> None:
        """
        Test if a download can be updated with nothing.
        """
        download = self.create_mock_download()
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest("/api/downloads/" + "01" * 20, "PATCH", {}, {"infohash": "01" * 20})

        response = await self.endpoint.update_download(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["modified"])
        self.assertEqual("01" * 20, response_body_json["infohash"])

    async def test_get_torrent_no_download(self) -> None:
        """
        Test if a graceful error is returned when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest(f"/api/downloads/{'01' * 20}/torrent", "GET", {}, {"infohash": "01" * 20})

        response = await self.endpoint.get_torrent(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_get_torrent_no_torrent_data(self) -> None:
        """
        Test if a graceful error is returned when no torrent data is found.
        """
        self.download_manager.get_download = Mock(return_value=Mock(get_torrent_data=AsyncMock(return_value=None)))
        request = MockRequest(f"/api/downloads/{'01' * 20}/torrent", "GET", {}, {"infohash": "01" * 20})

        response = await self.endpoint.get_torrent(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_get_torrent(self) -> None:
        """
        Test if torrent data is correctly sent over on request.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True))
        download.get_torrent_data = AsyncMock(return_value=libtorrent.bdecode(TORRENT_WITH_DIRS_CONTENT))
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest(f"/api/downloads/{'01' * 20}/torrent", "GET", {}, {"infohash": "01" * 20})

        response = await self.endpoint.get_torrent(request)
        response_body_bytes = await response_to_bytes(response)

        self.assertEqual(200, response.status)
        self.assertEqual(TORRENT_WITH_DIRS_CONTENT, response_body_bytes)

    async def test_get_files_no_download(self) -> None:
        """
        Test if a graceful error is returned when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest(f"/api/downloads/{'01' * 20}/files", "GET", {}, {"infohash": "01" * 20})

        response = await self.endpoint.get_files(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_get_files_without_path(self) -> None:
        """
        Test if the files of a download get be retrieved without specifying a starting path.
        """
        download = self.create_mock_download()
        download.tdef = TorrentDef.load_from_memory(TORRENT_WITH_DIRS_CONTENT)
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest(f"/api/downloads/{'01' * 20}/files", "GET", {}, {"infohash": "01" * 20})

        response = await self.endpoint.get_files(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertEqual("01" * 20, response_body_json["infohash"])
        self.assertEqual(6, len(response_body_json["files"]))

    async def test_stream_no_download(self) -> None:
        """
        Test if a graceful error is returned when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)

        response = await self.endpoint.stream(StreamRequest({}, "01" * 20, 0))
        response_body_json = await response_to_json(response)

        self.assertEqual(HTTP_NOT_FOUND, response.status)
        self.assertEqual("this download does not exist", response_body_json["error"]["message"])

    async def test_stream_unsatisfiable(self) -> None:
        """
        Test if a graceful error is returned when the requested stream start is unsatisfiable.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=False))
        download.stream = Stream(download)
        download.stream.infohash = b"\x01" * 20
        download.stream.fileindex = 0
        download.stream.file_size = 0
        download.tdef = TorrentDef.load_from_memory(TORRENT_WITH_VIDEO)
        self.download_manager.get_download = Mock(return_value=download)

        request = StreamRequest({}, "01" * 20, 0, start=100, stop=200)
        with patch("tribler.core.libtorrent.download_manager.stream.Stream.enable", AsyncMock()):
            response = await self.endpoint.stream(request)
            await response.prepare(request)

        self.assertEqual(416, response.status)
        self.assertEqual("Requested Range Not Satisfiable", response.reason)

    async def test_stream(self) -> None:
        """
        Test if files can be streamed from a download.

        Note: we read the first byte of this test file (").
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=False))
        download.stream = Stream(download)
        download.stream.file_index = 0
        download.stream.file_size = 1
        download.stream.file_name = Path(__file__)
        download.stream.buffer_size = 0
        download.stream.enable = AsyncMock()
        download.stream.piece_length = 1
        download.stream.byte_to_piece = lambda x: x + 1
        download.lt_status = Mock(pieces=[True])
        download.tdef = TorrentDef.load_from_memory(TORRENT_WITH_VIDEO)
        self.download_manager.get_download = Mock(return_value=download)

        request = StreamRequest({}, "01" * 20, 0, start=0, stop=1)
        with patch("tribler.core.libtorrent.download_manager.stream.Stream.enable", AsyncMock()):
            response = await self.endpoint.stream(request)
            await response.prepare(request)

        self.assertEqual(206, response.status)
        self.assertEqual(b'"', request.get_transmitted())

    async def test_add_tracker(self) -> None:
        """
        Test if trackers can be added to a download.
        """
        trackers = ["http://127.0.0.1/somethingelse"]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers),
                               add_tracker=lambda tracker_dict: trackers.append(tracker_dict["url"]))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "PUT", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.add_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["added"])
        self.assertListEqual(["http://127.0.0.1/somethingelse", url], trackers)
        self.assertEqual(call(0, 1), download.handle.force_reannounce.call_args)

    async def test_add_tracker_no_download(self) -> None:
        """
        Test if adding a tracker fails when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/trackers", "PUT", {"url": "http://127.0.0.1/announce"},
                              {"infohash": "AA" * 20})

        response = await self.endpoint.add_tracker(request)

        self.assertEqual(404, response.status)

    async def test_add_tracker_no_url(self) -> None:
        """
        Test if adding a tracker fails when no tracker url is given.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/trackers", "PUT", {"url": None}, {"infohash": "AA" * 20})

        response = await self.endpoint.add_tracker(request)

        self.assertEqual(400, response.status)

    async def test_add_tracker_handle_error(self) -> None:
        """
        Test if adding a tracker fails when a libtorrent internal error occurs.
        """
        trackers = ["http://127.0.0.1/somethingelse"]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers),
                               add_tracker=Mock(side_effect=RuntimeError("invalid torrent handle used")))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "PUT", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.add_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(500, response.status)
        self.assertEqual("invalid torrent handle used", response_body_json["error"]["message"])

    async def test_remove_tracker(self) -> None:
        """
        Test if trackers can be removed from a download.
        """
        trackers = [{"url": "http://127.0.0.1/somethingelse", "verified": True},
                    {"url": "http://127.0.0.1/announce", "verified": True}]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers),
                               replace_trackers=lambda new_trackers: (trackers.clear()
                                                                      is trackers.extend(new_trackers)))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertListEqual([{"url": "http://127.0.0.1/somethingelse", "verified": True}], trackers)

    async def test_remove_tracker_from_metainfo_announce(self) -> None:
        """
        Test if trackers can be removed from a download's metainfo with only b"announce".
        """
        download = self.create_mock_download()
        tinfo = b"d" + b"8:announce25:http://127.0.0.1/announce" + TORRENT_WITH_VIDEO[1:]
        download.tdef = TorrentDef.load_from_memory(tinfo)
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual([], download.tdef.atp.trackers)

    async def test_remove_tracker_from_metainfo_announce_list(self) -> None:
        """
        Test if trackers can be removed from a download's metainfo with only b"announce-list".
        """
        download = self.create_mock_download()
        tinfo = (b"d13:announce-listll30:http://127.0.0.1/somethingelseel25:http://127.0.0.1/announceee"
                 + TORRENT_WITH_VIDEO[1:])
        download.tdef = TorrentDef.load_from_memory(tinfo)
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual(1, len(download.tdef.atp.trackers))
        self.assertEqual("http://127.0.0.1/somethingelse", download.tdef.atp.trackers[0])

    async def test_remove_tracker_from_metainfo_announce_both_first(self) -> None:
        """
        Test if trackers can be removed from a download's metainfo where the b"announce" is first in b"announce-list".
        """
        download = self.create_mock_download()
        tinfo = (
            b"d8:announce25:http://127.0.0.1/announce"
            b"13:announce-listll25:http://127.0.0.1/announceel30:http://127.0.0.1/somethingelseee"
            + TORRENT_WITH_VIDEO[1:]
        )
        download.tdef = TorrentDef.load_from_memory(tinfo)
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual(1, len(download.tdef.atp.trackers))
        self.assertEqual("http://127.0.0.1/somethingelse", download.tdef.atp.trackers[0])

    async def test_remove_tracker_from_metainfo_announce_both_second(self) -> None:
        """
        Test if trackers can be removed from a download's metainfo where the b"announce" is second in b"announce-list".
        """
        download = self.create_mock_download()
        tinfo = (
            b"d8:announce25:http://127.0.0.1/announce"
            b"13:announce-listll30:http://127.0.0.1/somethingelseel25:http://127.0.0.1/announceee"
            + TORRENT_WITH_VIDEO[1:]
        )
        download.tdef = TorrentDef.load_from_memory(tinfo)
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["removed"])
        self.assertEqual(1, len(download.tdef.atp.trackers))
        self.assertEqual("http://127.0.0.1/somethingelse", download.tdef.atp.trackers[0])

    async def test_remove_tracker_no_download(self) -> None:
        """
        Test if removing a tracker fails when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/trackers", "DELETE", {"url": "http://127.0.0.1/announce"},
                              {"infohash": "AA" * 20})

        response = await self.endpoint.remove_tracker(request)

        self.assertEqual(404, response.status)

    async def test_remove_tracker_no_url(self) -> None:
        """
        Test if removing a tracker fails when no tracker url is given.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/trackers", "DELETE", {"url": None}, {"infohash": "AA" * 20})

        response = await self.endpoint.remove_tracker(request)

        self.assertEqual(400, response.status)

    async def test_remove_tracker_handle_error(self) -> None:
        """
        Test if removing a tracker fails when a libtorrent internal error occurs.
        """
        trackers = [{"url": "http://127.0.0.1/somethingelse", "verified": True},
                    {"url": "http://127.0.0.1/announce", "verified": True}]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers),
                               replace_trackers=Mock(side_effect=RuntimeError("invalid torrent handle used")))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/trackers", "DELETE", {"url": url}, {"infohash": "01" * 20})

        response = await self.endpoint.remove_tracker(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(500, response.status)
        self.assertEqual("invalid torrent handle used", response_body_json["error"]["message"])

    async def test_tracker_force_announce(self) -> None:
        """
        Test if trackers can be force announced.
        """
        trackers = [{"url": "http://127.0.0.1/somethingelse", "verified": True},
                    {"url": "http://127.0.0.1/announce", "verified": True}]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/tracker_force_announce", "PUT", {"url": url},
                              {"infohash": "01" * 20})

        response = await self.endpoint.tracker_force_announce(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(200, response.status)
        self.assertTrue(response_body_json["forced"])
        self.assertEqual(call(0, 1), download.handle.force_reannounce.call_args)

    async def test_tracker_force_announce_no_download(self) -> None:
        """
        Test if force-announcing a tracker fails when no download is found.
        """
        self.download_manager.get_download = Mock(return_value=None)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/tracker_force_announce", "PUT",
                              {"url": "http://127.0.0.1/announce"}, {"infohash": "AA" * 20})

        response = await self.endpoint.tracker_force_announce(request)

        self.assertEqual(404, response.status)

    async def test_tracker_force_announce_no_url(self) -> None:
        """
        Test if force-announcing a tracker fails when no tracker url is given.
        """
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=[]))
        self.download_manager.get_download = Mock(return_value=download)
        request = MockRequest(f"/api/downloads/{'AA' * 20}/tracker_force_announce", "PUT", {"url": None},
                              {"infohash": "AA" * 20})

        response = await self.endpoint.tracker_force_announce(request)

        self.assertEqual(400, response.status)

    async def test_tracker_force_announce_handle_error(self) -> None:
        """
        Test if force-announcing a tracker fails when a libtorrent internal error occurs.
        """
        trackers = [{"url": "http://127.0.0.1/somethingelse", "verified": True},
                    {"url": "http://127.0.0.1/announce", "verified": True}]
        download = self.create_mock_download()
        download.handle = Mock(is_valid=Mock(return_value=True), trackers=Mock(return_value=trackers),
                               force_reannounce=Mock(side_effect=RuntimeError("invalid torrent handle used")))
        self.download_manager.get_download = Mock(return_value=download)
        url = "http://127.0.0.1/announce"
        request = MockRequest(f"/api/downloads/{'01' * 20}/tracker_force_announce", "PUT", {"url": url},
                              {"infohash": "01" * 20})

        response = await self.endpoint.tracker_force_announce(request)
        response_body_json = await response_to_json(response)

        self.assertEqual(500, response.status)
        self.assertEqual("invalid torrent handle used", response_body_json["error"]["message"])

    def test_get_files_info_json_v1(self) -> None:
        """
        Test if files can be shown for v1 torrents.
        """
        atp = libtorrent.add_torrent_params()
        atp.ti = libtorrent.torrent_info(libtorrent.sha1_hash(b"\x01" * 20))
        atp.ti.files().add_file("d/a.txt", 16, flags=1)  # pad file
        atp.ti.files().add_file("d/b.txt", 16)
        tdef = TorrentDef(atp)
        download = self.create_mock_download()
        download.tdef = tdef
        download.config.set_selected_files([1])

        included_files = self.endpoint.get_files_info_json(download)

        self.assertEqual(1, len(included_files))
        self.assertEqual(1, included_files[0]["index"])
        self.assertEqual(Path("d/b.txt"), Path(included_files[0]["name"]))
        self.assertEqual(16, included_files[0]["size"])
        self.assertTrue(included_files[0]["included"])
        self.assertFalse(atp.ti.info_hashes().has_v2())

    def test_get_files_info_json_v2(self) -> None:
        """
        Test if files can be shown for v2 torrents.
        """
        atp = libtorrent.add_torrent_params()
        atp.ti = libtorrent.torrent_info(libtorrent.sha256_hash(b"\x01" * 32))
        atp.ti.files().add_file("d/a.txt", 16, flags=1)  # pad file
        atp.ti.files().add_file("d/b.txt", 16)
        tdef = TorrentDef(atp)
        download = self.create_mock_download()
        download.tdef = tdef
        download.config.set_selected_files([1])

        included_files = self.endpoint.get_files_info_json(download)

        self.assertEqual(1, len(included_files))
        self.assertEqual(1, included_files[0]["index"])
        self.assertEqual(Path("d/b.txt"), Path(included_files[0]["name"]))
        self.assertEqual(16, included_files[0]["size"])
        self.assertTrue(included_files[0]["included"])
        self.assertTrue(atp.ti.info_hashes().has_v2())
