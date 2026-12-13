"""File controls with real libtorrent metadata and disposable local paths."""
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock

import libtorrent as lt

from tribler.core.libtorrent.download_manager.download import Download
from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_state import DownloadStatus
from tribler.core.libtorrent.download_manager.stream import StreamReader
from tribler.core.libtorrent.restapi.downloads_endpoint import DownloadsEndpoint
from tribler.core.libtorrent.torrentdef import TorrentDef
from tribler.tribler_config import TriblerConfigManager


class FileControlsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = DownloadConfig.from_defaults(TriblerConfigManager(self.root / "configuration.json"))
        self.config.set_dest_dir(self.root)
        params = lt.add_torrent_params()
        params.save_path = str(self.root)
        params.ti = lt.torrent_info({b"info": {
            b"name": b"data", b"private": 1, b"piece length": 16384, b"pieces": hashlib.sha1(b"abcdef").digest(),
            b"files": [{b"length": 3, b"path": [b"sub", name]} for name in (b"a.txt", b"b.txt")],
        }})
        self.manager = Mock()
        self.manager.config.get.return_value = False
        self.download = self.make_download(params)
        self.manager.get_download.return_value = self.download
        self.endpoint = DownloadsEndpoint(self.manager)
        self.addAsyncCleanup(self.endpoint.shutdown_task_manager)

    def make_download(self, params: lt.add_torrent_params) -> Download:
        download = Download(TorrentDef(params), self.manager, self.config, checkpoint_disabled=True)
        download.handle = Mock(is_valid=Mock(return_value=True), flags=Mock(return_value=0))
        self.addAsyncCleanup(download.shutdown)
        return download

    def request(self, **body):
        return Mock(match_info={"infohash": self.download.tdef.infohash.hex(), "fileindex": "0"},
                    json=AsyncMock(return_value=body))

    async def test_invalid_priorities(self) -> None:
        for value in (None, {}, [1], [True, 4], [-1, 7], [2, 1], [0, "4"], [0, 0], [1, 8]):
            response = await self.endpoint.update_download(self.request(file_priority=value))
            self.assertEqual(400, response.status, value)
        self.download.handle.file_priority.assert_not_called()

    async def start_preview(self, index: int) -> StreamReader:
        download = self.download
        download.set_selected_files([0])
        download.change_file_priority(0, 6)
        download.get_state = Mock()
        download.get_state.return_value.get_status.return_value = DownloadStatus.DOWNLOADING
        download.handle.file_priorities.return_value = [6, 0]
        download.handle.piece_priorities.return_value = [6]
        download.add_stream()
        await download.stream.enable(index, header_size=0, footer_size=0)
        return StreamReader(download.stream)

    async def test_preview_restores_skipped_file_and_allows_selection(self) -> None:
        reader = await self.start_preview(1)
        self.download.handle.prioritize_files.assert_called_with([6, 7])
        blocked = await self.endpoint.update_download(self.request(selected_files=[0, 1]))
        self.assertEqual(400, blocked.status)
        self.assertEqual([0], self.download.config.get_selected_files())
        self.download.stream.cursor_pieces[0] = []
        reader.close()
        self.download.handle.prioritize_files.assert_called_with([6, 0])
        self.download.handle.prioritize_pieces.assert_called_with([6])
        self.download.handle.clear_piece_deadlines.assert_called_once()
        response = await self.endpoint.update_download(self.request(selected_files=[0, 1]))
        self.assertEqual(200, response.status)
        self.download.handle.prioritize_files.assert_called_with([6, 4])

    async def test_old_reader_cannot_close_a_new_seek(self) -> None:
        reader = await self.start_preview(0)
        replacement = StreamReader(self.download.stream)
        self.download.stream.cursor_pieces[0] = [0]
        reader.close()
        self.assertEqual({0: [0]}, self.download.stream.cursor_pieces)
        replacement.close()
        self.download.handle.prioritize_files.assert_called_with([6, 0])

    async def test_preview_priority_is_not_checkpointed(self) -> None:
        reader = await self.start_preview(1)
        download = self.download
        download.checkpoint_disabled = False
        self.manager.get_checkpoint_dir.return_value = self.root
        handle = download.handle
        handle.get_file_priorities.return_value = [6, 7]
        handle.get_piece_priorities.return_value = [7]
        handle.download_limit.return_value = handle.upload_limit.return_value = 0
        handle.http_seeds.return_value = handle.url_seeds.return_value = handle.trackers.return_value = []
        download.on_save_resume_data_alert(Mock(params=download.tdef.atp))
        restored = self.config.get_engineresumedata()
        self.assertEqual([6, 0], restored.file_priorities)
        self.assertNotIn(7, restored.piece_priorities)
        reader.close()

    async def test_priority_survives_selection_and_resume(self) -> None:
        response = await self.endpoint.update_download(self.request(file_priority=[0, 7]))
        self.assertEqual(200, response.status)
        self.download.handle.file_priority.assert_called_once_with(0, 7)
        self.download.set_selected_files([0])
        self.download.handle.prioritize_files.assert_called_with([7, 0])
        self.config.set_engineresumedata(self.download.tdef.atp)
        restored = self.make_download(self.config.get_engineresumedata())
        restored.set_selected_files()
        restored.handle.prioritize_files.assert_called_with([7, 0])
        response = await self.endpoint.get_files(self.request())
        self.assertEqual(7, json.loads(response.text)["files"][0]["priority"])

    async def test_invalid_names_and_collisions(self) -> None:
        (self.root / "data/sub").mkdir(parents=True)
        occupied = self.root / "data/sub/existing.txt"
        occupied.write_text("test")
        for value in (None, 42, ".", "..", "aux.txt", "a/b", "a\\b", "C:test", "test.", "test ", "b.txt", "existing.txt"):
            response = await self.endpoint.rename_file(self.request(name=value))
            self.assertEqual(400, response.status, value)
        self.download.handle.rename_file.assert_not_called()
        self.assertEqual("test", occupied.read_text())

    async def test_rename_retains_parent_after_resume(self) -> None:
        def renamed(index: int, name: str) -> None:
            self.download.post_alert("file_renamed_alert", {"index": index, "new_name": name})

        self.download.handle.rename_file.side_effect = renamed
        response = await self.endpoint.rename_file(self.request(name="new.txt"))
        self.assertEqual(200, response.status)
        params = self.download.tdef.atp
        self.assertEqual(Path("data/sub/new.txt"), Path(params.renamed_files[0]))
        self.config.set_engineresumedata(params)
        restored = self.make_download(self.config.get_engineresumedata())
        restored.on_add_torrent_alert(Mock(error=lt.error_code(), handle=restored.handle, params=restored.tdef.atp))
        files = self.endpoint.get_files_info_json(restored)
        self.assertEqual("sub/new.txt", files[0]["name"])

    async def test_failed_rename_keeps_old_name(self) -> None:
        def failed(index: int, name: str) -> None:
            self.download.post_alert("file_rename_failed_alert", {"index": index, "error": lt.error_code()})

        self.download.handle.rename_file.side_effect = failed
        response = await self.endpoint.rename_file(self.request(name="new.txt"))
        self.assertEqual(400, response.status)
        self.assertFalse(self.download.tdef.atp.renamed_files)
