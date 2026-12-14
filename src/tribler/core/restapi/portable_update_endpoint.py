"""One background release check per portable session and a user-confirmed install."""
from __future__ import annotations

import asyncio
from http.client import HTTPException
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar
from urllib.error import HTTPError, URLError

from aiohttp import web

from tribler.core import tor_bundle
from tribler.core.portable_install import clean_completed, handoff, prepare
from tribler.core.portable_release import IncompleteDownload, latest
from tribler.core.restapi.rest_endpoint import RESTEndpoint, RESTResponse
from tribler.core.update_tor import tor_opener

if TYPE_CHECKING:
    from collections.abc import Callable
    from urllib.request import OpenerDirector

    from tribler.core.portable_release import Release

T = TypeVar("T")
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
    if isinstance(error, (ConnectionError, HTTPException, IncompleteDownload)):
        return "network"
    if isinstance(error, OSError):
        return "storage"
    return "invalid"


def retryable(error: Exception) -> bool:
    if isinstance(error, HTTPError) and error.code not in {403, 408, 451} and error.code < 500:
        return False
    return failure_reason(error) in {"timeout", "network"}


def confirmed(request: web.Request) -> bool:
    # The API key middleware checks the value. Require the header for local mutations.
    return request.remote in ("127.0.0.1", "127.0.0.2", "::1") and bool(request.headers.get("X-Api-Key"))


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
        self.via_tor = False
        self.tor_state = "idle"
        self.tor_error: str | None = None
        self.app.add_routes([web.get("", self.status), web.put("", self.install),
                             web.get("/tor", self.tor_status), web.put("/tor", self.change_tor)])
        self.app.on_startup.append(self.start_check)

    async def start_check(self, app: web.Application) -> None:
        if self.root:
            self.start_lookup(self.root)
            self.register_task("Clean previous update", asyncio.to_thread, clean_completed, self.root / "Temp", delay=15)

    def start_lookup(self, root: Path) -> None:
        self.state = "checking"
        self.error = None
        self.register_anonymous_task("Portable version check", self.check, root)

    async def fetch(self, root: Path, operation: Callable[[OpenerDirector | None], T]) -> T:
        def through_tor() -> T:
            with tor_opener(root, self.shutdown.is_set) as opener:
                return operation(opener)

        try:
            return await asyncio.to_thread(operation, None)
        except Exception as error:
            if not retryable(error) or self.shutdown.is_set() or not tor_bundle.enabled(root):
                raise
        self.via_tor = True
        self.progress = None
        try:
            return await asyncio.to_thread(through_tor)
        finally:
            self.via_tor = False

    async def check(self, root: Path) -> None:
        try:
            self.release = await self.fetch(root, lambda opener: latest(root, opener=opener))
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
        body: dict[str, object] = {"state": self.state, "version": self.version}
        if self.via_tor:
            body["viaTor"] = True
        if self.error:
            body["error"] = self.error
        if self.state == "downloading" and self.progress:
            return RESTResponse({**body, "received": self.progress[0], "total": self.progress[1]})
        return RESTResponse(body)

    @property
    def busy(self) -> bool:
        return (self.shutdown.is_set() or self.state in {"checking", "downloading", "restarting"}
                or self.tor_state in {"installing", "removing"})

    async def tor_status(self, request: web.Request) -> RESTResponse:
        state = "busy" if self.tor_state not in {"installing", "removing"} and self.busy else self.tor_state
        body = {"installed": bool(self.root and tor_bundle.enabled(self.root)), "state": state}
        if state == "error":
            body["error"] = self.tor_error
        return RESTResponse(body)

    async def change_tor(self, request: web.Request) -> RESTResponse:
        if not confirmed(request):
            return RESTResponse({"error": "Local confirmation required"}, status=403)
        try:
            data = await request.json()
        except ValueError:
            data = None
        if not isinstance(data, dict) or set(data) != {"installed"} or not isinstance(data["installed"], bool):
            return RESTResponse({"error": "Invalid confirmation"}, status=400)
        if not self.root or self.busy:
            return RESTResponse({"error": "Updater busy"}, status=409)
        self.tor_state = "installing" if data["installed"] else "removing"
        self.tor_error = None
        self.register_anonymous_task("Change Tor installation", self.manage_tor, self.root, data["installed"])
        return await self.tor_status(request)

    async def manage_tor(self, root: Path, install: bool) -> None:
        try:
            await asyncio.to_thread(tor_bundle.set_enabled, root, install, self.shutdown.is_set)
            self.tor_state = "idle"
        except Exception as error:
            self._logger.info("Could not change Tor installation", exc_info=True)
            self.tor_state = "error"
            self.tor_error = failure_reason(error)

    async def install(self, request: web.Request) -> RESTResponse:
        if not confirmed(request):
            return RESTResponse({"error": "Local confirmation required"}, status=403)
        try:
            data = await request.json()
        except ValueError:
            return RESTResponse({"error": "Invalid confirmation"}, status=400)
        if not self.root or self.busy or self.state not in ("available", "error"):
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
            work = await self.fetch(root, lambda opener: prepare(root, release, progress, opener=opener))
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
