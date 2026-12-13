from __future__ import annotations

import asyncio
import logging
import mimetypes

from aiohttp import ClientSession, web

import tribler
from tribler.core.restapi.rest_endpoint import RESTEndpoint, RESTResponse


class WebUIEndpoint(RESTEndpoint):
    """
    This endpoint serves files used by the web UI.
    """

    path = "/ui"

    def __init__(self) -> None:
        """
        Create a new webUI endpoint.
        """
        super().__init__()
        self._logger = logging.getLogger(self.__class__.__name__)
        self.app.add_routes([web.get("/{path:.*}", self.return_files)])

        self.webui_root = tribler.get_webui_root()
        self.has_dist = (self.webui_root / "dist").exists()
        self.session = ClientSession() if not self.has_dist else None

    async def return_files(self, request: web.Request) -> web.Response:
        """
        Return the file at the requested path.
        """
        path = request.match_info["path"] or "index.html"

        if self.session:
            async with self.session.get(f"http://localhost:5173/{path}") as client_response:
                return RESTResponse(body=await client_response.read(), content_type=client_response.content_type)

        dist = (self.webui_root / "dist").resolve()
        resource = (dist / path).resolve()

        if not resource.is_relative_to(dist) or not resource.is_file():
            raise web.HTTPNotFound()

        try:
            # Native sendfile can corrupt Web UI responses on Windows.
            body = await asyncio.to_thread(resource.read_bytes)
        except (FileNotFoundError, IsADirectoryError) as error:
            raise web.HTTPNotFound() from error
        except PermissionError as error:
            raise web.HTTPForbidden() from error

        content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"

        if resource.suffix in {".js", ".tsx"}:
            # https://github.com/Tribler/tribler/issues/8279
            content_type = "application/javascript"

        # Only Vite's content-hashed assets can survive an in-place update.
        cache = "public, max-age=31536000, immutable" if resource.parent == dist / "assets" else "no-store"
        return web.Response(body=body, content_type=content_type, headers={"Cache-Control": cache})

    async def shutdown_task_manager(self) -> None:
        """
        Shutdown the taskmanager.
        """
        await super().shutdown_task_manager()
        if self.session:
            await self.session.close()
