"""Verify that the first browser request waits on the actual portable API socket."""
import asyncio
import socket
import sys
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from tribler.core.restapi.rest_manager import RESTManager
from tribler.tribler_config import TriblerConfigManager

if find_spec("tribler.run"):
    from tribler import run
else:
    import run_tribler as run


class StartupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "Temp").mkdir()
        self.config = TriblerConfigManager(self.root / "configuration.json")
        self.config.configuration = deepcopy(self.config.configuration)
        self.config.set("api/http_host", "127.0.0.2")
        self.config.set("api/http_port", 0)
        self.config.set("api/key", "test")
        self.config.set("state_dir", str(self.root / "Data"))
        self.args = {"server": False, "torrent": ""}
        self.enterContext(patch.object(run, "parse_args", return_value=self.args))
        self.enterContext(patch.object(run, "init_config", return_value=self.config))
        self.open = self.enterContext(patch.object(run, "open_webbrowser_tab"))
        self.tray = self.enterContext(patch.object(run, "spawn_tray_icon"))
        self.firewall = self.enterContext(patch("tribler.windows_firewall.offer"))
        self.enterContext(patch.object(run, "show_error", side_effect=RuntimeError))
        self.manager = RESTManager(self.config)
        self.addAsyncCleanup(self.manager.stop)
        self.session = Mock(rest_manager=self.manager, shutdown=AsyncMock(), restart_requested=False)
        self.session.shutdown_event.wait = AsyncMock()
        self.session.find_api_server = AsyncMock(return_value=(None, None))
        self.session.start = self.manager.start
        self.enterContext(patch("tribler.core.session.Session", return_value=self.session))

    async def test_first_request_is_queued_until_api_start(self) -> None:
        client = socket.socket()
        self.addCleanup(client.close)
        client.settimeout(2)

        def navigate(url: str) -> None:
            target = urlsplit(url)
            self.assertEqual(target.hostname, "127.0.0.2")
            self.assertEqual(target.fragment, "/downloads/all?key=test")
            self.assertIsNone(self.manager.site)
            client.connect((target.hostname, target.port))
            client.sendall(b"GET /api/events/info HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")

        self.open.side_effect = navigate
        await run.main(self.root)
        self.open.assert_called_once()
        if sys.platform == "win32":
            self.firewall.assert_called_once_with(self.root)
        else:
            self.firewall.assert_not_called()
        if sys.platform == "linux":
            self.tray.assert_not_called()
        else:
            self.tray.assert_called_once_with(self.session, self.config, open_ui=False)
        self.assertEqual(client.getpeername()[1], self.manager.get_api_port())
        response = await asyncio.to_thread(client.recv, 1024)
        self.assertTrue(response.startswith(b"HTTP/1.1 401"), response[:40])

    async def test_minimized_start_keeps_controls_accessible(self) -> None:
        self.config.set("start_minimized", True)
        await run.main(self.root)
        self.firewall.assert_not_called()
        if sys.platform == "linux":
            self.open.assert_called_once()
            self.tray.assert_not_called()
        else:
            self.open.assert_not_called()
            self.tray.assert_called_once()

    async def test_server_skips_browser_and_tray(self) -> None:
        self.args["server"] = True
        await run.main(self.root)
        self.firewall.assert_not_called()
        self.open.assert_not_called()
        self.tray.assert_not_called()

    async def test_configured_headless_skips_firewall(self) -> None:
        self.config.set("headless", True)
        await run.main(self.root)
        self.firewall.assert_not_called()
        self.open.assert_not_called()

    async def test_failed_start_releases_port(self) -> None:
        for error in (RuntimeError, asyncio.CancelledError):
            with self.subTest(error=error):
                self.open.reset_mock()
                self.session.start = AsyncMock(side_effect=error)
                with self.assertRaises(error):
                    await run.main(self.root)
                self.open.assert_called_once()
                target = urlsplit(self.open.call_args.args[0])
                with socket.socket() as check:
                    check.bind((target.hostname, target.port))
