"""Exercise completion moves through the regular state callback and libtorrent alerts."""
from __future__ import annotations

import asyncio
import hashlib
import time
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

import libtorrent as lt

from tribler.core.libtorrent.download_manager.download import MOVE_TASK, Download
from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_manager import DownloadManager
from tribler.core.libtorrent.storage_space import MoveCheck
from tribler.core.libtorrent.torrentdef import TorrentDef
from tribler.core.notifier import Notification, Notifier
from tribler.tribler_config import TriblerConfigManager

MODULE = "tribler.core.libtorrent.download_manager.download"


class CompletionMoveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "Downloads"
        self.source.mkdir()
        self.target = root / "Complete"
        settings = TriblerConfigManager(root / "configuration.json")
        settings.configuration = deepcopy(settings.configuration)
        settings.set("state_dir", str(root / "Data"))
        self.manager = DownloadManager(settings, Notifier(), Mock())
        self.addAsyncCleanup(self.manager.shutdown_task_manager)

    def download(self, name: str = "first.txt") -> Download:
        contents = name.encode()
        info = {b"length": len(contents), b"name": contents, b"piece length": 16384,
                b"pieces": hashlib.sha1(contents).digest(), b"private": 1}
        tdef = TorrentDef.load_from_memory(lt.bencode({b"info": info}))
        config = DownloadConfig(DownloadConfig.get_parser())
        config.set_dest_dir(self.source)
        config.set_completed_dir(self.target)
        job = Download(tdef, self.manager, config=config, checkpoint_disabled=True)
        self.addAsyncCleanup(job.shutdown)
        self.manager.downloads[tdef.infohash] = job
        job.lt_status = Mock(is_finished=True, paused=True, moving_storage=False, error=None,
                             total_wanted=len(contents), total_wanted_done=len(contents), save_path=str(self.source))
        job.handle = Mock(status=Mock(return_value=job.lt_status), info_hashes=tdef.atp.ti.info_hashes,
                          info_hash=tdef.atp.ti.info_hash, get_peer_info=Mock(return_value=[]))
        return job

    async def tick(self) -> None:
        await self.manager.sesscb_states_callback([job.get_state() for job in self.manager.get_downloads()])

    def alert(self, job: Download, kind: str, **extra: object) -> None:
        attributes = {"handle": job.handle, "category": Mock(), "storage_path": Mock(return_value=str(self.target))}
        alert = type(kind, (), {**attributes, **extra})()
        self.manager.process_alert(alert)

    async def wait_started(self, job: Download) -> None:
        async with asyncio.timeout(3):
            while job.completion_move_status != "moving":
                await asyncio.sleep(0.01)

    async def test_unavailable_then_full_then_remounted(self) -> None:
        job = self.download()
        checks = [MoveCheck("unavailable"), MoveCheck("space"), MoveCheck()]
        with patch(MODULE + ".check_move", side_effect=checks) as check:
            for reason in ("unavailable", "space"):
                await self.tick()
                await job.get_task(MOVE_TASK)
                self.assertEqual(reason, job.completion_move_status)
                self.assertEqual(self.source, job.config.get_dest_dir())
                job.handle.move_storage.assert_not_called()
                await self.tick()
                self.assertFalse(job.is_pending_task_active(MOVE_TASK))
                job._next_move_attempt = 0

            await self.tick()
            await self.wait_started(job)
            check.assert_called_with(self.source, self.target, len("first.txt"))
            self.assertEqual(self.source, job.config.get_dest_dir())
            job.handle.move_storage.assert_called_once_with(str(self.target), lt.move_flags_t.fail_if_exist)
            self.alert(job, "storage_moved_alert")
            await job.get_task(MOVE_TASK)
            self.assertEqual(self.target, job.config.get_dest_dir())
            self.assertEqual("", job.completion_move_status)
            await self.tick()
            self.assertEqual(3, check.call_count)

    async def test_failure_retains_source_then_retries(self) -> None:
        job = self.download()
        await self.tick()
        await self.wait_started(job)
        self.alert(job, "storage_moved_failed_alert", op=lt.operation_t.mkdir, error=lt.error_code())
        await job.get_task(MOVE_TASK)
        self.assertEqual(self.source, job.config.get_dest_dir())
        self.assertEqual("failed", job.completion_move_status)
        self.assertIsNone(job.error)
        job._next_move_attempt = 0
        await self.tick()
        await self.wait_started(job)
        self.assertEqual(2, job.handle.move_storage.call_count)

    async def test_second_check_waits_for_first_move(self) -> None:
        first = self.download()
        second = self.download("second.txt")
        with patch(MODULE + ".check_move", side_effect=[MoveCheck(), MoveCheck("space")]) as check:
            await self.tick()
            await self.wait_started(first)
            await self.tick()
            check.assert_called_once()
            self.assertEqual(second.completion_move_status, "queued")
            self.alert(first, "storage_moved_alert")
            await second.get_task(MOVE_TASK)
            self.assertEqual("space", second.completion_move_status)
            second.handle.move_storage.assert_not_called()

    async def test_skip_incomplete_or_retargeted_downloads(self) -> None:
        job = self.download()
        job.lt_status.is_finished = False
        await self.tick()
        self.assertFalse(job.is_pending_task_active(MOVE_TASK))
        job.lt_status.is_finished = True
        async with self.manager.completion_move_lock:
            await self.tick()
            job.config.set_completed_dir("")
        await job.get_task(MOVE_TASK)
        job.handle.move_storage.assert_not_called()

    async def test_old_checkpoints_never_inherit_new_move_settings(self) -> None:
        job = self.download()
        self.manager.downloads.clear()
        job.config.set_engineresumedata(job.tdef.atp)
        self.manager.config.set("libtorrent/download_defaults/completed_dir", str(self.target))
        checkpoint = self.source / "old.conf"
        with patch.object(self.manager, "start_download", AsyncMock()) as start:
            job.config.write(str(checkpoint))
            self.assertTrue(await self.manager.load_checkpoint(checkpoint))
            self.assertEqual(self.target, start.call_args.kwargs["config"].get_completed_dir())
            job.config.config.remove_option("download_defaults", "completed_dir")
            job.config.write(str(checkpoint))
            self.assertTrue(await self.manager.load_checkpoint(checkpoint))
            self.assertIsNone(start.call_args.kwargs["config"].get_completed_dir())

    async def test_shutdown_waits_only_for_an_active_transfer(self) -> None:
        first = self.download()
        second = self.download("second.txt")
        await self.tick()
        await self.wait_started(first)
        active = first.settle_completion_move()
        self.assertIsNotNone(active)
        self.assertIsNone(second.settle_completion_move())
        self.alert(first, "storage_moved_alert")
        await active
        self.assertEqual(self.target, first.config.get_dest_dir())
        second.handle.move_storage.assert_not_called()

    async def test_recover_lost_move_alert(self) -> None:
        job = self.download()

        def moved_without_alert(path: str, _flags: int) -> None:
            job.lt_status.save_path = path

        job.handle.move_storage.side_effect = moved_without_alert
        with patch(MODULE + ".MOVE_RETRY_SECONDS", 0.05):
            await self.tick()
            await asyncio.wait_for(job.get_task(MOVE_TASK), timeout=3)
            self.assertEqual(self.target, job.config.get_dest_dir())
            self.assertEqual("", job.completion_move_status)

    async def test_confirmation_records_portable_source_and_time(self) -> None:
        job = self.download()
        root = self.source.parent
        job.config = DownloadConfig(DownloadConfig.get_parser(portable=True), root)
        job.config.set_dest_dir(self.source)
        job.config.set_completed_dir(self.target)
        before = int(time.time())
        await self.tick()
        await self.wait_started(job)
        self.assertEqual(job.config.get_move_time(), 0)
        self.alert(job, "storage_moved_alert")
        await job.get_task(MOVE_TASK)
        checkpoint = root / "move.conf"
        job.config.write(str(checkpoint))
        relocated = root / "Relocated"
        config = DownloadConfig.read(str(checkpoint), DownloadConfig(DownloadConfig.get_parser(portable=True), relocated))
        self.assertEqual(config.get_move_source(), str(relocated / self.source.name))
        self.assertGreaterEqual(config.get_move_time(), before)
        self.assertEqual(config.get_dest_dir(), relocated / self.target.name)
        config.set_dest_dir(relocated / "Manual")
        self.assertEqual(config.get_move_time(), 0)
        self.assertEqual(config.get_move_source(), "")

    async def test_same_folder_never_shows_a_move(self) -> None:
        job = self.download()
        job.config.set_completed_dir(self.source)
        await self.tick()
        self.assertEqual(job.completion_move_status, "")
        self.assertEqual(job.config.get_move_time(), 0)
        self.assertFalse(job.is_pending_task_active(MOVE_TASK))

    async def test_libtorrent_collision_and_permission_errors(self) -> None:
        job = self.download()
        for code, expected in [(0, "exists"), (13, "denied"), (28, "space"), (17, "exists"), (5, "failed")]:
            job._next_move_attempt = 0
            await self.tick()
            await self.wait_started(job)
            self.alert(job, "storage_moved_failed_alert", op=lt.operation_t.file_stat,
                       error=lt.error_code(code, lt.generic_category()))
            await job.get_task(MOVE_TASK)
            self.assertEqual(job.completion_move_status, expected)
            self.assertGreater(job.completion_move_retry_at, time.time())
            self.assertEqual(job.config.get_move_time(), 0)
            self.assertEqual(job.config.get_dest_dir(), self.source)
            if code:
                self.assertTrue(job.completion_move_error)

    async def test_shortfall_and_cross_volume_status(self) -> None:
        job = self.download()
        with patch("tribler.core.libtorrent.storage_space.volume", side_effect=[(1, 150), (2, 1), (1, 10), (2, 100)]):
            await self.tick()
            await job.get_task(MOVE_TASK)
            self.assertEqual(job.completion_move_status, "space")
            self.assertEqual(job.completion_move_shortfall, len("first.txt") - 1)
            job._next_move_attempt = 0
            await self.tick()
            await self.wait_started(job)
            self.assertTrue(job.completion_move_cross_volume)
            self.assertEqual(job.completion_move_shortfall, 0)
            self.assertEqual(job.completion_move_retry_at, 0)

    async def test_manual_move_while_retrying_and_sse(self) -> None:
        job = self.download()
        job.notifier = Mock()
        job.completion_move_status = "space"
        other = self.source.parent / "Manual"
        result = job.move_storage(other)
        self.assertEqual(job.completion_move_target, str(other))
        await self.wait_started(job)
        self.alert(job, "storage_moved_failed_alert", op=lt.operation_t.file_stat, error=lt.error_code())
        self.assertEqual("exists", await result)
        self.assertEqual(self.source, job.config.get_dest_dir())
        self.assertEqual(self.target, job.config.get_completed_dir())
        self.assertEqual("", job.completion_move_target)
        result = job.move_storage(other)
        await self.wait_started(job)
        self.alert(job, "storage_moved_alert", storage_path=Mock(return_value=str(other)))
        self.assertEqual("", await result)
        self.assertEqual(other, job.config.get_dest_dir())
        self.assertIsNone(job.config.get_completed_dir())
        self.assertGreater(job.config.get_move_time(), 0)
        self.assertEqual(job.config.get_move_source(), str(self.source))
        job.notifier.notify.assert_called_with(Notification.torrent_status_changed, infohash=job.tdef.infohash.hex(),
                                               status="MOVING")
        self.assertGreaterEqual(job.notifier.notify.call_count, 6)

    async def test_remote_and_denied_status(self) -> None:
        job = self.download()
        job.config.set_completed_dir("//nas/share/Done")
        with patch("tribler.core.libtorrent.storage_space.volume", side_effect=[(1, 200), None]):
            await self.tick()
            await job.get_task(MOVE_TASK)
        self.assertEqual("network", job.completion_move_status)
        job._next_move_attempt = 0
        with patch(MODULE + ".check_move", side_effect=PermissionError(13, "Access denied")):
            await self.tick()
            await job.get_task(MOVE_TASK)
        self.assertEqual("denied", job.completion_move_status)
        self.assertIn("Access denied", job.completion_move_error)

    async def test_target_change_before_handle_keeps_resume_data(self) -> None:
        job = self.download()
        folder = self.manager.get_checkpoint_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (job.tdef.infohash.hex() + ".conf")
        job.config.set_engineresumedata(job.tdef.atp)
        job.config.write(str(path))
        job.handle = None
        job.lt_status = None
        job.checkpoint_disabled = False
        new_target = self.source.parent / "New"
        job.change_completion_target(str(new_target))
        restored = DownloadConfig.read(str(path))
        self.assertEqual(restored.get_completed_dir(), new_target)
        self.assertEqual(restored.get_engineresumedata().info_hashes, job.tdef.atp.info_hashes)

    async def test_partial_move_is_still_scheduled_if_it_finishes_in_transit(self) -> None:
        job = self.download()
        job.lt_status.is_finished = False
        other = self.source.parent / "Manual"
        result = job.move_storage(other)
        await self.wait_started(job)
        job.lt_status.is_finished = True
        self.alert(job, "storage_moved_alert", storage_path=Mock(return_value=str(other)))
        self.assertEqual("", await result)
        self.assertEqual(self.target, job.config.get_completed_dir())
