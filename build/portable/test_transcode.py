"""Tests for optional playback without bundling or downloading FFmpeg."""
import sys
import tempfile
import unittest
from io import BufferedReader
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

from tribler.core.libtorrent.restapi.transcode import Transcoder, local_video


class VideoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "portable.ini").touch()
        self.file = self.root / "Downloads/clip.mkv"
        self.file.parent.mkdir()
        self.file.write_bytes(b"test")
        self.ffmpeg = self.root / ("tools/ffmpeg" if sys.platform == "linux" else "tools/ffmpeg.exe")
        self.ffmpeg.parent.mkdir()
        self.download = Mock()
        self.download.config.get_dest_dir.return_value = self.file.parent
        self.download.tdef.get_file_indices.return_value = [0]
        self.download.tdef.torrent_info.file_at.return_value = Mock(path=self.file.name, size=4)
        self.download.handle.file_progress.return_value = [4]

    def test_only_complete_local_video_files(self) -> None:
        self.assertEqual(self.file, local_video(self.download, 0))
        with self.assertRaises(web.HTTPNotFound):
            local_video(self.download, 1)
        self.download.handle.file_progress.return_value = [3]
        with self.assertRaises(web.HTTPConflict):
            local_video(self.download, 0)
        self.download.handle.file_progress.return_value = [4]
        self.file.write_bytes(b"")
        with self.assertRaises(web.HTTPConflict):
            local_video(self.download, 0)

    def test_no_external_sources(self) -> None:
        for path in ("../outside.mp4", "https://example.invalid/a.mp4", "file.m3u8", "//host/dir/test.mkv"):
            self.download.tdef.torrent_info.file_at.return_value = Mock(path=path, size=4)
            with self.assertRaises(web.HTTPBadRequest):
                local_video(self.download, 0)

    async def test_unavailable_and_probe_do_not_launch(self) -> None:
        transcoder = Transcoder(self.root)
        request = Mock(method="HEAD")
        with patch("subprocess.Popen") as start:
            with self.assertRaises(web.HTTPServiceUnavailable):
                await transcoder.play(request, self.download, 0)
            self.ffmpeg.touch()
            response = await transcoder.play(request, self.download, 0)
            self.assertEqual(200, response.status)
            start.assert_not_called()

    async def test_disconnect_stops_encoder(self) -> None:
        transcoder = Transcoder(self.root)
        self.ffmpeg.touch()
        request = Mock(method="GET")
        request.transport.is_closing.return_value = False
        response = Mock(prepared=True, write=AsyncMock(side_effect=ConnectionResetError))
        with patch("subprocess.Popen") as start, patch("aiohttp.web.StreamResponse", return_value=response):
            process = start.return_value
            process.poll.return_value = None
            process.stdout = Mock(spec=BufferedReader)
            process.stdout.read1.return_value = b"fragment"
            await transcoder.play(request, self.download, 0)
        process.kill.assert_called_once()
        process.wait.assert_called_once()
        process.stdout.close.assert_called_once()
        self.assertFalse(transcoder.busy.locked())
