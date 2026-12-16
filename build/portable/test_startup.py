"""Exercise portable startup and browser handoff on the loopback API."""
import asyncio
import runpy
import socket
import subprocess
import sys
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

import entry
from aiohttp import ClientSession

from tribler.core.notifier import Notifier
from tribler.core.restapi.events_endpoint import EventsEndpoint
from tribler.core.restapi.rest_manager import RESTManager
from tribler.tribler_config import VERSION_SUBDIR, TriblerConfigManager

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
        state = self.root / "Data" / VERSION_SUBDIR
        state.mkdir(parents=True)
        self.config = TriblerConfigManager(state / "configuration.json")
        self.config.configuration = deepcopy(self.config.configuration)
        self.config.set("api/http_host", "127.0.0.2")
        self.config.set("api/http_port", 0)
        self.config.set("api/key", "test")
        self.config.set("state_dir", str(self.root / "Data"))
        self.args = {"server": False, "torrent": ""}
        self.parse_args = run.parse_args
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

    async def start_inbox(self, torrent: str = "") -> None:
        self.config.set("libtorrent/ask_download_settings", True)
        self.args["torrent"] = torrent
        self.events = self.manager.add_endpoint(EventsEndpoint(Notifier()))
        self.session.events_endpoint = self.events
        self.addCleanup(self.events.shutdown_event.set)
        await run.main(self.root)
        self.client = await self.enterAsyncContext(ClientSession(headers={"X-Api-Key": "test"}))
        self.base = f"http://127.0.0.2:{self.manager.get_api_port()}/api/events"
        self.browser = self.enterContext(patch.object(entry.webbrowser, "open_new_tab"))
        self.enterContext(patch.dict(sys.modules, {"tribler.run": run}))

    async def forward(self, torrent: str, *, server: bool = False) -> None:
        argv = ["Tribler", "--server", torrent] if server else ["Tribler", torrent]
        with patch.object(sys, "argv", argv), patch.object(run, "parse_args", self.parse_args):
            await asyncio.to_thread(entry.forward, self.root, self.root / "Temp" / "ready")

    async def post(self, action: str, **data) -> dict:
        async with self.client.post(f"{self.base}/downloads/{action}", json=data) as response:
            self.assertEqual(response.status, 200)
            return await response.json()

    async def test_cold_start_queues_magnet_and_file_before_tab_mounts(self) -> None:
        magnet = "magnet:?xt=urn:btih:" + "a" * 40
        await self.start_inbox(magnet)
        self.open.assert_called_once()
        self.session.download_manager.register_task.assert_not_called()
        path = self.root / "test #1.TORRENT"
        path.touch()
        await self.forward(str(path))
        self.browser.assert_not_called()
        offer = await self.post("claim", last_active=1)
        self.assertEqual([magnet, path.as_uri()], offer["uris"])
        self.assertTrue((await self.post("ack", id=offer["id"]))["accepted"])
        self.assertEqual({}, await self.post("claim", last_active=2))

    async def test_without_tabs_one_browser_launch_per_burst(self) -> None:
        await self.start_inbox()
        self.assertEqual({}, await self.post("claim", last_active=0))
        path = self.root / "file.torrent"
        path.touch()
        await self.forward(str(path))
        await self.forward("magnet:?dn=second")
        self.browser.assert_called_once()
        offer = await self.post("claim", last_active=0)
        self.assertEqual(offer["uris"], [path.as_uri(), "magnet:?dn=second"])
        await self.post("ack", id=offer["id"])
        await self.forward("magnet:?dn=third")
        self.assertEqual(2, self.browser.call_count)

    async def test_live_tab_gets_wakeup_and_acknowledges(self) -> None:
        await self.start_inbox()
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            forward = asyncio.create_task(self.forward("magnet:?dn=private"))
            signal = await asyncio.wait_for(stream.content.readuntil(b"\n\n"), 3)
            self.assertIn(b"event: download_pending", signal)
            self.assertNotIn(b"private", signal)
            offer = await self.post("claim", last_active=1)
            self.assertEqual(["magnet:?dn=private"], offer["uris"])
            await self.post("ack", id=offer["id"])
            await forward
            self.browser.assert_not_called()

    async def test_only_one_launcher_selects_the_receiving_tab(self) -> None:
        await self.start_inbox()
        select = self.enterContext(patch.object(entry, "select_download_tab"))
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            launches = []
            url = self.base.removesuffix("/api/events")
            for name in ("one", "two"):
                prompt = entry.forward_prompt(url, "test", f"magnet:?dn={name}", can_open=True)
                launches.append(asyncio.create_task(prompt))
                await asyncio.wait_for(stream.content.readuntil(b"\n\n"), 3)
            offer = await self.post("claim", last_active=2)
            self.assertEqual(len(offer["uris"]), 2)
            receipt = await self.post("ack", id=offer["id"], needs_focus=True)
            self.assertEqual(await asyncio.gather(*launches), [False, False])
            if sys.platform in {"win32", "linux"}:
                self.assertRegex(receipt["focus"], r"^[0-9a-f]{16}$")
                select.assert_called_once_with(receipt["focus"])
            else:
                self.assertIsNone(receipt["focus"])
                select.assert_not_called()

    async def test_active_tab_does_not_trigger_native_selection(self) -> None:
        await self.start_inbox()
        select = self.enterContext(patch.object(entry, "select_download_tab"))
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            forward = asyncio.create_task(self.forward("magnet:?dn=active"))
            await asyncio.wait_for(stream.content.readuntil(b"\n\n"), 3)
            offer = await self.post("claim", last_active=1, focused=True)
            receipt = await self.post("ack", id=offer["id"], needs_focus=False)
            await forward
            self.assertIsNone(receipt["focus"])
            select.assert_not_called()
            self.browser.assert_not_called()

    @unittest.skipUnless(sys.platform in {"win32", "linux"}, "Desktop tab selection")
    async def test_selection_failure_does_not_duplicate_a_download(self) -> None:
        await self.start_inbox()
        timeout = subprocess.TimeoutExpired("select_tab", 3)
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            with patch("subprocess.run", side_effect=timeout) as select:
                path = self.root / "file.torrent"
                path.touch()
                forward = asyncio.create_task(self.forward(str(path)))
                await asyncio.wait_for(stream.content.readuntil(b"\n\n"), 3)
                offer = await self.post("claim", last_active=1)
                receipt = await self.post("ack", id=offer["id"], needs_focus=True)
                await forward
                select.assert_called_once()
                self.assertEqual(select.call_args.kwargs["env"]["TRIBLER_TAB_MARKER"], receipt["focus"])
            self.browser.assert_not_called()
            self.assertEqual({}, await self.post("claim", last_active=1))

    def test_linux_helper_uses_system_libraries_and_keeps_desktop_session(self) -> None:
        env = {"WAYLAND_DISPLAY": "wayland-0", "LD_LIBRARY_PATH": "/portable/lib", "PYTHONHOME": "/portable"}
        with patch.object(sys, "platform", "linux"), patch.dict("os.environ", env), patch("subprocess.run") as run:
            entry.select_download_tab("1234567890abcdef")
            command = run.call_args.args[0]
            self.assertEqual(command[:3], ["/usr/bin/python3", "-I", "-B"])
            self.assertTrue(Path(command[3]).is_file())
            child = run.call_args.kwargs["env"]
            self.assertEqual(child["WAYLAND_DISPLAY"], "wayland-0")
            self.assertNotIn("LD_LIBRARY_PATH", child)
            self.assertNotIn("PYTHONHOME", child)

    def test_invalid_marker_never_starts_an_external_process(self) -> None:
        with patch("subprocess.run") as run:
            for marker in (None, "Tribler", "a" * 17, "1234567890abcdef\n"):
                entry.select_download_tab(marker)
            run.assert_not_called()

    async def test_only_most_recent_responder_wins(self) -> None:
        await self.start_inbox("magnet:?dn=one")
        old, recent, other = await asyncio.gather(
            self.post("claim", last_active=1), self.post("claim", last_active=3), self.post("claim", last_active=2)
        )
        self.assertEqual((old, other), ({}, {}))
        self.assertEqual(["magnet:?dn=one"], recent["uris"])
        self.events.downloads.enqueue("magnet:?dn=two")
        self.assertEqual({}, await self.post("claim", last_active=4))
        self.assertTrue((await self.post("ack", id=recent["id"]))["accepted"])
        self.assertFalse((await self.post("ack", id=recent["id"]))["accepted"])
        focused, other = await asyncio.gather(
            self.post("claim", last_active=1, focused=True), self.post("claim", last_active=3)
        )
        self.assertEqual({}, other)
        self.assertEqual(["magnet:?dn=two"], focused["uris"])

    async def test_frozen_tab_triggers_fallback_and_late_ack_is_ignored(self) -> None:
        await self.start_inbox()
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            forward = asyncio.create_task(self.forward("magnet:?dn=one"))
            await asyncio.wait_for(stream.content.readuntil(b"\n\n"), 3)
            lost = await self.post("claim", last_active=1)
            await forward
            self.browser.assert_called_once()
            recovered = await self.post("claim", last_active=2)
            self.assertFalse((await self.post("ack", id=lost["id"]))["accepted"])
            self.assertEqual(recovered["uris"], lost["uris"])
            receipt = await self.post("ack", id=recovered["id"], needs_focus=True)
            self.assertTrue(receipt["accepted"])
            self.assertIsNone(receipt["focus"])

    async def test_server_and_no_prompt_never_open_browser(self) -> None:
        await self.start_inbox()
        await self.forward("magnet:?dn=one", server=True)
        self.assertEqual(["magnet:?dn=one"], (await self.post("claim", last_active=1))["uris"])
        self.config.set("libtorrent/ask_download_settings", False)
        self.config.write()
        with patch.object(run, "start_download", new_callable=AsyncMock) as start:
            await self.forward("magnet:?dn=two")
            start.assert_awaited_once()
            self.assertEqual("magnet:?dn=two", start.await_args.args[2])
        self.browser.assert_not_called()

    async def test_shortcut_already_opening_browser(self) -> None:
        await self.start_inbox()
        await self.forward("magnet:?dn=first")
        self.open.assert_called_once()
        self.browser.assert_not_called()
        self.assertEqual(["magnet:?dn=first"], (await self.post("claim", last_active=0))["uris"])

    async def test_server_request_does_not_reserve_a_browser_launch(self) -> None:
        await self.start_inbox()
        await self.post("claim", last_active=0)
        await self.forward("magnet:?dn=first", server=True)
        self.browser.assert_not_called()
        await self.forward("magnet:?dn=second")
        self.browser.assert_called_once()
        offer = await self.post("claim", last_active=1)
        self.assertEqual(["magnet:?dn=first", "magnet:?dn=second"], offer["uris"])

    async def test_restart_does_not_replay_launch_argument(self) -> None:
        self.args["torrent"] = "magnet:?dn=previous"
        await run.main(self.root, restarting=True)
        self.session.events_endpoint.downloads.enqueue.assert_not_called()
        self.session.download_manager.register_task.assert_not_called()

    async def test_cold_file_and_plain_shortcut(self) -> None:
        path = self.root / "Тест #2.torrent"
        path.touch()
        await self.start_inbox(str(path))
        self.open.assert_called_once()
        offer = await self.post("claim", last_active=0)
        self.assertEqual(offer["uris"], [path.as_uri()])
        await self.post("ack", id=offer["id"])
        with patch.object(sys, "argv", ["Tribler"]):
            entry.forward(self.root, self.root / "Temp" / "ready")
        self.browser.assert_called_once()
        self.assertEqual({}, await self.post("claim", last_active=0))

    async def test_stale_stream_cannot_swallow_a_file(self) -> None:
        await self.start_inbox()
        async with self.client.get(self.base) as stream:
            await stream.content.readuntil(b"\n\n")
            await self.post("claim", last_active=0)
        path = self.root / "file.torrent"
        path.touch()
        await self.forward(str(path))
        self.browser.assert_called_once()
        self.assertEqual([path.as_uri()], (await self.post("claim", last_active=2))["uris"])


class LinuxTabTests(unittest.TestCase):
    def setUp(self) -> None:
        repository = Mock()
        repository.GLib.Error = RuntimeError
        self.roles = repository.Atspi.Role
        with patch.dict(sys.modules, {"gi": Mock(), "gi.repository": repository}):
            helper = runpy.run_path(str(Path(__file__).parent / "linux" / "select_tab.py"))
        self.find_tab = helper["find_tab"]
        self.marker = "Tribler [1234567890abcdef]"
        self.tab = Mock()
        self.tab.get_role.return_value = self.roles.PAGE_TAB
        self.tab.get_name.return_value = f"New download · {self.marker} - Group"
        self.tab.get_index_in_parent.return_value = 2
        self.strip = self.tab.get_parent.return_value
        self.strip.get_interfaces.return_value = ["Selection"]

    def test_selects_only_the_marked_browser_tab(self) -> None:
        page = Mock()
        page.get_role.return_value = self.roles.DOCUMENT_WEB
        other = Mock()
        other.get_role.return_value = self.roles.PAGE_TAB
        other.get_name.return_value = "New download · Tribler"
        self.strip.get_child_count.return_value = 3
        self.strip.get_child_at_index.side_effect = [page, other, self.tab]
        self.assertTrue(self.find_tab(self.strip, self.marker))
        self.strip.select_child.assert_called_once_with(2)
        page.get_child_count.assert_not_called()
        other.get_parent.assert_not_called()
        self.tab.do_action.assert_not_called()

    def test_chromium_uses_the_default_action_when_selection_fails(self) -> None:
        self.strip.select_child.return_value = False
        self.tab.get_interfaces.return_value = ["Action"]
        self.tab.get_n_actions.return_value = 2
        self.tab.get_action_name.side_effect = ["showContextMenu", "doDefault"]
        self.assertTrue(self.find_tab(self.tab, self.marker))
        self.tab.do_action.assert_called_once_with(1)
