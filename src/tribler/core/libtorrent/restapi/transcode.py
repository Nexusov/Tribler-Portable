"""Optional local video playback for the portable package."""
from __future__ import annotations

import asyncio
import subprocess
import sys
from io import BufferedReader
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING

from aiohttp import web

if TYPE_CHECKING:
    from tribler.core.libtorrent.download_manager.download import Download

READ_BYTES = 64 * 1024
READ_TIMEOUT = 30
DEMUXERS = {".mp4": "mov", ".mov": "mov", ".m4v": "mov", ".mkv": "matroska"}


def local_video(download: Download, index: int) -> Path:
    """Resolve a complete local file from registered torrent metadata only."""
    info = download.tdef.torrent_info
    if info is None or index not in download.tdef.get_file_indices():
        raise web.HTTPNotFound
    item = info.file_at(index)
    relative = PureWindowsPath(item.path)
    if (relative.anchor or ".." in relative.parts or ":" in item.path
            or relative.suffix.lower() not in DEMUXERS):
        raise web.HTTPBadRequest

    root = download.config.get_dest_dir().resolve()
    source = (root / Path(item.path)).resolve()
    if (root.drive.startswith("\\\\") or not source.is_relative_to(root)
            or source.suffix.lower() not in DEMUXERS):
        raise web.HTTPBadRequest
    handle = download.handle
    progress = handle.file_progress(flags=1) if handle and handle.is_valid() else []
    if (index >= len(progress) or progress[index] != item.size or not item.size
            or not source.is_file() or source.stat().st_size != item.size):
        raise web.HTTPConflict
    return source


class Transcoder:
    """Serve one fragmented MP4 at a time without writing a converted file."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        executable = "ffmpeg" if sys.platform == "linux" else "ffmpeg.exe"
        self.ffmpeg = self.root / "tools" / executable
        self.busy = asyncio.Lock()

    async def play(self, request: web.Request, download: Download, index: int) -> web.StreamResponse:
        if (not (self.root / "portable.ini").is_file() or not self.ffmpeg.is_file()
                or self.ffmpeg.resolve() != self.ffmpeg):
            raise web.HTTPServiceUnavailable
        try:
            source = await asyncio.to_thread(local_video, download, index)
        except (OSError, RuntimeError) as error:
            raise web.HTTPConflict from error
        if request.method == "HEAD":
            return web.Response(content_type="video/mp4")
        if self.busy.locked():
            raise web.HTTPConflict

        async with self.busy:
            return await self.stream(request, source)

    async def stream(self, request: web.Request, source: Path) -> web.StreamResponse:
        """Windows selector loops cannot use asyncio subprocess pipes."""
        command = [
            str(self.ffmpeg), "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file",
            "-f", DEMUXERS[source.suffix.lower()], "-threads", "2", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-g", "48",
            "-c:a", "aac", "-ac", "2", "-movflags", "frag_keyframe+empty_moov+default_base_moof",
            "-f", "mp4", "pipe:1",
        ]
        try:
            process = subprocess.Popen(command, cwd=self.ffmpeg.parent, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            raise web.HTTPServiceUnavailable from error

        response = web.StreamResponse(headers={"Content-Type": "video/mp4", "Cache-Control": "no-store",
                                               "Accept-Ranges": "none"})
        try:
            assert isinstance(process.stdout, BufferedReader)
            while request.transport and not request.transport.is_closing():
                chunk = await asyncio.wait_for(asyncio.to_thread(process.stdout.read1, READ_BYTES), READ_TIMEOUT)
                if not chunk:
                    break
                if not response.prepared:
                    await response.prepare(request)
                await response.write(chunk)
            if not response.prepared:
                raise web.HTTPUnprocessableEntity
            await response.write_eof()
        except (ConnectionError, TimeoutError):
            if not response.prepared:
                raise web.HTTPGatewayTimeout from None
        finally:
            if process.poll() is None:
                process.kill()
            await asyncio.to_thread(process.wait)
            if process.stdout:
                process.stdout.close()
        return response
