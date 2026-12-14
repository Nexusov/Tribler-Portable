"""Exercise in-place updates without touching an installed copy."""
from __future__ import annotations

import asyncio
import io
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from aiohttp import ClientSession, web

from tribler.core import portable_install as install
from tribler.core.restapi import portable_update_endpoint as api
from test_tor_bundle import fixture


def package(path: Path, tag: str) -> None:
    (path / "lib").mkdir(parents=True)
    (path / "lib/library.zip").write_text(tag)
    (path / install.LAUNCHER).write_text(tag)
    (path / "portable-version.txt").write_text(tag)
    (path / "portable.ini").write_text("[Tribler]")


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Portable тест"
        self.work = self.root / "Temp/update-test"
        self.new = self.work / "Tribler Portable"
        package(self.root, "v1.1.2")
        package(self.new, "v1.1.3")
        self.profile = ["Data/8.0/configuration.json", "Data/8.0/sqlite/history.db", "Data/dlcheckpoints/t.conf",
                        "Data/private.pem", "Downloads/large.mkv", "tools/ffmpeg", "My downloads/trackers.txt"]
        for name in self.profile:
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(name)
        self.identities = [(self.root / name).stat().st_ino for name in self.profile]

    def assert_install(self, tag: str) -> None:
        for name in ("portable-version.txt", "lib/library.zip", install.LAUNCHER):
            self.assertEqual((self.root / name).read_text(), tag)
        for name, identity in zip(self.profile, self.identities, strict=True):
            self.assertEqual((self.root / name).read_text(), name)
            self.assertEqual((self.root / name).stat().st_ino, identity)

    def test_in_place_and_rollback(self) -> None:
        moves = install.swap(self.root, self.work)
        self.assert_install("v1.1.3")
        install.restore(moves)
        self.assert_install("v1.1.2")

    def test_tor_upgrade_respects_removal_and_custom_files(self) -> None:
        (self.new / "Tor").mkdir()
        (self.root / "Tor").mkdir()
        custom = self.root / "Tor/my-files"
        custom.touch()
        with self.assertRaises(ValueError):
            install.swap(self.root, self.work)
        self.assertTrue(custom.is_file())
        custom.unlink()
        (self.root / "Tor").rmdir()
        (self.root / "Data/tor-removed").touch()
        install.swap(self.root, self.work)
        self.assertFalse((self.root / "Tor").exists())
        self.assert_install("v1.1.3")

    def test_partial_install(self) -> None:
        original = Path.rename

        def fail(source: Path, target: Path) -> Path:
            if source == self.new / install.LAUNCHER:
                raise OSError("disk error")
            return original(source, target)

        with patch.object(Path, "rename", fail), self.assertRaises(OSError):
            install.swap(self.root, self.work)
        self.assert_install("v1.1.2")

    def test_failed_restart_relaunches_previous_version(self) -> None:
        runner = self.work / "runner"
        package(runner, "v1.1.2")
        with patch.object(install, "_start", side_effect=[OSError("bad launcher"), Mock()]) as start:
            with self.assertLogs(install.logger, "ERROR"):
                install.finish(runner, server=True)
            self.assertEqual(start.call_count, 2)
        self.assert_install("v1.1.2")
        self.assertTrue((self.root / "Temp/update-failed").is_file())
        install.clean_completed(self.root / "Temp")
        self.assertFalse(self.work.exists())

    def test_version_changed_under_worker(self) -> None:
        runner = self.work / "runner"
        package(runner, "v1.1.1")
        with patch.object(install, "_start") as start:
            install.finish(runner, server=True)
            start.assert_not_called()
        self.assert_install("v1.1.2")

    def test_reject_profile_collision(self) -> None:
        for name in ("Data", "Downloads", "tools", "My downloads"):
            destination = self.new / name
            destination.mkdir()
            with self.assertRaises(ValueError):
                install.swap(self.root, self.work)
            destination.rmdir()
            self.assert_install("v1.1.2")


class UpdateEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, latest: Mock) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "Data").mkdir()
        self.root = root
        self.enterContext(patch.object(api, "latest", latest))
        self.event = asyncio.Event()
        self.endpoint = api.PortableUpdateEndpoint(root, self.event)
        runner = web.AppRunner(self.endpoint.app)
        self.addAsyncCleanup(self.endpoint.shutdown_task_manager)
        self.addAsyncCleanup(runner.cleanup)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        self.client = await self.enterAsyncContext(ClientSession(
            base_url=f"http://127.0.0.1:{runner.addresses[0][1]}", headers={"X-Api-Key": "local"}))
        await self.wait_state("checking", leave=True)

    async def wait_state(self, state: str, *, leave: bool = False) -> dict:
        async with asyncio.timeout(4):
            while True:
                result = await (await self.client.get("/")).json()
                if (result["state"] == state) != leave:
                    return result
                await asyncio.sleep(.01)

    async def test_manage_tor(self) -> None:
        await self.start(Mock(return_value=None))
        bundle, archive = fixture(api.tor_bundle.BUNDLE)
        self.enterContext(patch.object(api.tor_bundle, "BUNDLE", bundle))
        self.enterContext(patch.object(api.tor_bundle, "urlopen", side_effect=[URLError("offline"), io.BytesIO(archive)]))
        self.assertEqual((await self.client.put("/tor", json={"installed": 1})).status, 400)
        denied = await self.client.put("/tor", json={"installed": True}, headers={"X-Api-Key": ""})
        self.assertEqual(denied.status, 403)
        for enable, expected in [(True, "error"), (True, "idle"), (False, "idle")]:
            response = await self.client.put("/tor", json={"installed": enable})
            self.assertEqual((await response.json())["state"], "installing" if enable else "removing")
            async with asyncio.timeout(4):
                while (status := await (await self.client.get("/tor")).json())["state"] in {"installing", "removing"}:
                    await asyncio.sleep(.01)
            self.assertEqual(status["state"], expected)
            self.assertEqual(status["installed"], enable and expected == "idle")
        self.assertFalse((self.root / "Tor").exists())
        self.assertTrue((self.root / "Data/tor-removed").is_file())

    async def test_direct_first_then_one_retry(self) -> None:
        self.enterContext(patch.object(api.tor_bundle, "enabled", return_value=True))
        opener = Mock()
        tunnel = self.enterContext(patch.object(api, "tor_opener", return_value=nullcontext(opener)))
        latest = Mock(side_effect=[URLError("blocked"), Mock(tag="v1.1.3")])
        await self.start(latest)
        self.assertEqual([call.kwargs["opener"] for call in latest.call_args_list], [None, opener])
        self.assertEqual(tunnel.call_count, 1)
        self.assertEqual((await self.wait_state("available"))["version"], "1.1.3")
        with patch.object(api, "prepare", side_effect=[api.IncompleteDownload(), TimeoutError()]) as prepare:
            await self.client.put("/", json={"version": "1.1.3"})
            self.assertEqual((await self.wait_state("error"))["error"], "timeout")
            self.assertEqual([call.kwargs["opener"] for call in prepare.call_args_list], [None, opener])
        self.assertFalse(self.event.is_set())
        self.assertFalse(self.endpoint.via_tor)

    async def test_cannot_remove_tor_during_retry(self) -> None:
        await self.start(Mock(return_value=Mock(tag="v1.1.3")))
        self.enterContext(patch.object(api.tor_bundle, "enabled", return_value=True))
        self.enterContext(patch.object(api, "tor_opener", return_value=nullcontext(Mock())))
        started = asyncio.Event()
        loop = asyncio.get_running_loop()

        def download(root, release, progress, *, opener):
            if not opener:
                progress(1, 2)
                raise TimeoutError
            loop.call_soon_threadsafe(started.set)
            asyncio.run_coroutine_threadsafe(self.event.wait(), loop).result(timeout=4)
            raise InterruptedError

        with patch.object(api, "prepare", download):
            await self.client.put("/", json={"version": "1.1.3"})
            await asyncio.wait_for(started.wait(), 4)
            try:
                status = await self.wait_state("downloading")
                self.assertTrue(status["viaTor"])
                self.assertNotIn("received", status)
                self.assertEqual((await (await self.client.get("/tor")).json())["state"], "busy")
                self.assertEqual((await self.client.put("/tor", json={"installed": False})).status, 409)
            finally:
                self.event.set()
            await self.wait_state("error")

    async def test_no_tor_for_success_or_validation_failure(self) -> None:
        self.enterContext(patch.object(api.tor_bundle, "enabled", return_value=True))
        tunnel = self.enterContext(patch.object(api, "tor_opener"))
        await self.start(Mock(return_value=Mock(tag="v1.1.3")))
        for error in [ValueError("digest"), OSError("disk"), HTTPError("", 404, "", {}, None),
                      HTTPError("", 429, "", {}, None), HTTPError("", 403, "", {"X-RateLimit-Remaining": "0"}, None)]:
            with patch.object(api, "prepare", side_effect=error):
                await self.client.put("/", json={"version": "1.1.3"})
                await self.wait_state("error")
        tunnel.assert_not_called()

    async def test_no_update(self) -> None:
        latest = Mock(return_value=None)
        await self.start(latest)
        self.assertEqual(await self.wait_state("current"), {"state": "current", "version": None})
        latest.assert_called_once()
        self.assertEqual((await self.client.put("/", json={"version": "2.0.0"})).status, 409)

    async def test_local_confirmation_required(self) -> None:
        await self.start(Mock(return_value=Mock(tag="v1.1.3")))
        result = await self.client.put("/", json={"version": "1.1.3"}, headers={"X-Api-Key": ""})
        self.assertEqual(result.status, 403)
        self.assertFalse(self.event.is_set())

    async def test_offline(self) -> None:
        await self.start(Mock(side_effect=[URLError("offline"), Mock(tag="v1.1.3")]))
        self.assertEqual(await self.wait_state("error"), {"state": "error", "version": None, "error": "network"})
        self.assertEqual((await self.client.put("/", json={})).status, 200)
        self.assertEqual((await self.wait_state("available"))["version"], "1.1.3")
        self.assertFalse(self.event.is_set())

    async def test_blocked_or_slow_download(self) -> None:
        await self.start(Mock(return_value=Mock(tag="v1.1.3")))
        for error, reason in [(TimeoutError(), "timeout"), (URLError(TimeoutError()), "timeout"),
                              (HTTPError("", 451, "Blocked", {}, None), "network"),
                              (HTTPError("", 429, "Limit", {}, None), "limited"),
                              (OSError("disk full"), "storage"), (ValueError("digest"), "invalid")]:
            with self.subTest(reason=reason), patch.object(api, "prepare", side_effect=error):
                result = await self.client.put("/", json={"version": "1.1.3"})
                self.assertEqual(result.status, 200)
                self.assertEqual((await self.wait_state("error"))["error"], reason)
                self.assertFalse(self.event.is_set())
                self.assertIsNone(self.endpoint.pending)

    async def test_confirmed_version_only_and_retry(self) -> None:
        await self.start(Mock(return_value=Mock(tag="v1.1.3")))
        version = {"version": "1.1.3"}
        self.assertEqual(await self.wait_state("available"), dict(state="available", **version))
        self.assertEqual((await self.client.put("/", json={"version": "9.0.0"})).status, 409)
        with patch.object(api, "prepare", side_effect=ValueError("checksum")):
            self.assertEqual((await self.client.put("/", json=version)).status, 200)
            self.assertEqual((await self.wait_state("error"))["version"], "1.1.3")
            self.assertFalse(self.event.is_set())
        with patch.object(api, "prepare", return_value=Path("test")) as prepare, patch.object(api, "NOTICE_TIME", .2):
            self.assertEqual((await self.client.put("/", json=version)).status, 200)
            self.assertEqual((await self.client.put("/", json=version)).status, 409)
            await self.wait_state("restarting")
            await asyncio.wait_for(self.event.wait(), 2)
            prepare.assert_called_once()
