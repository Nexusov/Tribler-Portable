"""Hand off portable launch requests to one responsive browser tab."""

from __future__ import annotations

import asyncio
import sys
from time import monotonic
from typing import TYPE_CHECKING
from uuid import uuid4

from tribler.core.restapi.rest_endpoint import HTTP_BAD_REQUEST, RESTResponse

if TYPE_CHECKING:
    from aiohttp.web_request import Request

    from tribler.core.restapi.events_endpoint import EventsEndpoint

ELECTION_SECONDS = 0.12
OFFER_SECONDS = 0.8
DELIVERY_SECONDS = 1.5
BROWSER_START_SECONDS = 10


class DownloadInbox:
    """Keep requests in memory until a tab confirms receipt. SSE only carries the wake-up signal."""

    def __init__(self, events: EventsEndpoint) -> None:
        self.events = events
        self.pending: list[tuple[str, asyncio.Future[str | None] | None]] = []
        self.opening_until = 0.0
        self.candidate: tuple[bool, int, str] | None = None
        self.offer: str | None = None
        self.offered_count = 0

    def wake(self) -> None:
        """Also checked explicitly on mount, since an SSE connection can precede the React listener."""
        if self.pending and self.events.has_connection_to_gui():
            self.events.send_event({"topic": "download_pending", "kwargs": {}})

    def enqueue(self, uri: str, *, receipt: asyncio.Future[str | None] | None = None) -> None:
        """Preserve arrival order even during a cold start."""
        self.pending.append((uri, receipt))
        self.wake()

    def browser_opening(self) -> None:
        """Allow one browser launch to serve several simultaneous requests."""
        self.opening_until = monotonic() + BROWSER_START_SECONDS

    async def submit(self, request: Request) -> RESTResponse:
        """Tell just one launcher to open a tab if no existing tab acknowledges the request."""
        data = await request.json()
        uri = data.get("uri") if isinstance(data, dict) else None
        if not isinstance(uri, str) or not uri:
            return RESTResponse({"error": "Missing download URI"}, status=HTTP_BAD_REQUEST)

        if data.get("can_open") is not True:
            self.enqueue(uri)
            return RESTResponse({"open_tab": False})

        receipt = asyncio.get_running_loop().create_future() if self.events.has_connection_to_gui() else None
        self.enqueue(uri, receipt=receipt)
        if receipt is not None:
            try:
                marker = await asyncio.wait_for(receipt, DELIVERY_SECONDS)
            except TimeoutError:
                pass
            else:
                return RESTResponse({"open_tab": False, "focus": marker})

        open_tab = monotonic() >= self.opening_until
        if open_tab:
            self.browser_opening()
        return RESTResponse({"open_tab": open_tab})

    async def claim(self, request: Request) -> RESTResponse:
        """Prefer the focused tab, then the most recently active tab among actual responders."""
        data = await request.json()
        active = data.get("last_active") if isinstance(data, dict) else None
        if not isinstance(active, int):
            return RESTResponse({"error": "Missing activity timestamp"}, status=HTTP_BAD_REQUEST)

        self.opening_until = 0
        if not self.pending or self.offer:
            return RESTResponse({})

        candidate = (data.get("focused") is True, active, uuid4().hex)
        if self.candidate and self.candidate[:2] >= candidate[:2]:
            return RESTResponse({})

        self.candidate = candidate
        try:
            await asyncio.sleep(ELECTION_SECONDS)
        except asyncio.CancelledError:
            if self.candidate == candidate:
                self.candidate = None
                self.wake()
            raise
        if self.candidate != candidate:
            return RESTResponse({})

        self.candidate = None
        self.offer = candidate[2]
        self.offered_count = len(self.pending)
        asyncio.get_running_loop().call_later(OFFER_SECONDS, self.expire, self.offer)
        return RESTResponse({"id": self.offer, "uris": [uri for uri, _ in self.pending]})

    def expire(self, offer: str) -> None:
        """A tab may disappear between receiving the offer and acknowledging it."""
        if self.offer == offer:
            self.offer = None
            self.wake()

    async def acknowledge(self, request: Request) -> RESTResponse:
        """Only release the offered prefix. Later arrivals are still waiting."""
        data = await request.json()
        if not self.offer or not isinstance(data, dict) or data.get("id") != self.offer:
            return RESTResponse({"accepted": False})

        # Only one waiting launcher should select the tab, even for a burst of requests.
        needs_focus = sys.platform in {"win32", "linux"} and data.get("needs_focus") is True
        marker = None
        for _, receipt in self.pending[:self.offered_count]:
            if receipt is None or receipt.done():
                continue
            if needs_focus and marker is None:
                marker = uuid4().hex[:16]
                receipt.set_result(marker)
            else:
                receipt.set_result(None)
        del self.pending[:self.offered_count]
        self.offer = None
        self.wake()
        return RESTResponse({"accepted": True, "focus": marker})
