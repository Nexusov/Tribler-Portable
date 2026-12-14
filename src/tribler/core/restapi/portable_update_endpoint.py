"""One background release check per portable session and a user-confirmed install."""
from __future__ import annotations

import asyncio
from http.client import HTTPException
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.error import HTTPError, URLError

from aiohttp import web

from tribler.core.portable_install import clean_completed, handoff, prepare
from tribler.core.portable_release import latest
from tribler.core.restapi.rest_endpoint import RESTEndpoint, RESTResponse

if TYPE_CHECKING:
    from tribler.core.portable_release import Release

NOTICE_TIME = 2


def failure_reason(error: Exception) -> str:
    """Keep local paths, proxy details and server responses out of the web UI."""
    if isinstance(error, HTTPError):
        if error.code == 429 or (error.code == 403 and error.headers.get("X-RateLimit-Remaining") == "0"):
            return "limited"
        return "network"
    if isinstance(error, URLError):
        return "timeout" if isinstance(error.reason, TimeoutError) else "network"
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, (ConnectionError, HTTPException)):
        return "network"
    if isinstance(error, OSError):
        return "storage"
    return "invalid"


class PortableUpdateEndpoint(RESTEndpoint):
    path = "/api/portable-update"

    def __init__(self, root: Path | None, shutdown: asyncio.Event) -> None:
        super().__init__()
        self.root = root
        self.shutdown = shutdown
        self.state = "checking" if root else "current"
        self.release: Release | None = None
        self.pending: Path | None = None
        self.error: str | None = None
        self.progress: tuple[int, int] | None = None
        self.app.add_routes([web.get("", self.status), web.put("", self.install)])
        self.app.on_startup.append(self.start_check)

    async def start_check(self, app: web.Application) -> None:
        if self.root:
            self.start_lookup(self.root)
            self.register_task("Clean previous update", asyncio.to_thread, clean_completed, self.root / "Temp", delay=15)

    def start_lookup(self, root: Path) -> None:
        self.state = "checking"
        self.error = None
        self.register_anonymous_task("Portable version check", self.check, root)

    async def check(self, root: Path) -> None:
        try:
            self.release = await asyncio.to_thread(latest, root)
            self.state = "available" if self.release else "current"
            failed = root / "Temp/update-failed"
            if failed.is_file() and self.release:
                failed.unlink()
                self.state = "error"
                self.error = "install"
        except Exception as error:
            self._logger.info("Portable release check failed", exc_info=True)
            self.error = failure_reason(error)
            self.state = "error"

    @property
    def version(self) -> str | None:
        return self.release.tag.removeprefix("v") if self.release else None

    async def status(self, request: web.Request) -> RESTResponse:
        body = {"state": self.state, "version": self.version}
        if self.error:
            body["error"] = self.error
        if self.state == "downloading" and self.progress:
            return RESTResponse({**body, "received": self.progress[0], "total": self.progress[1]})
        return RESTResponse(body)

    async def install(self, request: web.Request) -> RESTResponse:
        # The API key middleware checks the header. Require it explicitly for installation.
        if request.remote not in ("127.0.0.1", "127.0.0.2", "::1") or not request.headers.get("X-Api-Key"):
            return RESTResponse({"error": "Local confirmation required"}, status=403)
        try:
            data = await request.json()
        except ValueError:
            return RESTResponse({"error": "Invalid confirmation"}, status=400)
        if not self.root or self.shutdown.is_set() or self.state not in ("available", "error"):
            return RESTResponse({"error": "Update unavailable"}, status=409)
        if not self.release and data == {}:
            self.start_lookup(self.root)
            return await self.status(request)
        if not self.release or data != {"version": self.version}:
            return RESTResponse({"error": "Update unavailable"}, status=409)
        self.state = "downloading"
        self.error = None
        self.progress = None
        self.register_anonymous_task("Prepare portable update", self.download, self.root, self.release)
        return await self.status(request)

    async def download(self, root: Path, release: Release) -> None:
        loop = asyncio.get_running_loop()

        def progress(received: int, total: int) -> None:
            if self.shutdown.is_set():
                raise InterruptedError("Tribler is closing")
            loop.call_soon_threadsafe(setattr, self, "progress", (received, total))

        try:
            work = await asyncio.to_thread(prepare, root, release, progress)
        except Exception as error:
            self._logger.info("Could not prepare portable update", exc_info=True)
            self.error = failure_reason(error)
            self.state = "error"
            return
        self.state = "restarting"
        await asyncio.sleep(NOTICE_TIME)
        if not self.shutdown.is_set():
            self.pending = work
            self.shutdown.set()

    def after_shutdown(self) -> None:
        if self.pending:
            handoff(self.pending)
