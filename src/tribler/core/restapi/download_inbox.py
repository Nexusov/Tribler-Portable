"""Hand off portable launch requests to one responsive browser tab."""

from __future__ import annotations

import asyncio
from contextlib import suppress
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
        self.pending: list[tuple[str, asyncio.Event]] = []
        self.opening_until = 0.0
        self.candidate: tuple[bool, int, str] | None = None
        self.offer: str | None = None
        self.offered_count = 0

    def wake(self) -> None:
        """Also checked explicitly on mount, since an SSE connection can precede the React listener."""
        if self.pending and self.events.has_connection_to_gui():
            self.events.send_event({"topic": "download_pending", "kwargs": {}})

    def enqueue(self, uri: str) -> asyncio.Event:
        """Preserve arrival order even during a cold start."""
        received = asyncio.Event()
        self.pending.append((uri, received))
        self.wake()
        return received

    def browser_opening(self) -> None:
        """Allow one browser launch to serve several simultaneous requests."""
        self.opening_until = monotonic() + BROWSER_START_SECONDS

    async def submit(self, request: Request) -> RESTResponse:
        """Tell just one launcher to open a tab if no existing tab acknowledges the request."""
        data = await request.json()
        uri = data.get("uri") if isinstance(data, dict) else None
        if not isinstance(uri, str) or not uri:
            return RESTResponse({"error": "Missing download URI"}, status=HTTP_BAD_REQUEST)

        received = self.enqueue(uri)
        if data.get("can_open") is not True:
            return RESTResponse({"open_tab": False})

        if self.events.has_connection_to_gui():
            with suppress(TimeoutError):
                await asyncio.wait_for(received.wait(), DELIVERY_SECONDS)
        open_tab = not received.is_set() and monotonic() >= self.opening_until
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

        for _, received in self.pending[:self.offered_count]:
            received.set()
        del self.pending[:self.offered_count]
        self.offer = None
        self.wake()
        return RESTResponse({"accepted": True})
