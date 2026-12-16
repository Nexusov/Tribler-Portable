"""Disk space accounting for new, pending and completed downloads."""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tribler.core.libtorrent import storage_space as space


class SpaceTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name)
        self.other = self.source / "usb"
        self.folder = self.source / "subfolder"

    def test_existing_parent_and_same_volume_move(self) -> None:
        self.assertEqual(space.check_move(self.source, self.folder, 10**18), space.MoveCheck())
        self.assertFalse(self.folder.exists())
        self.folder.touch()
        self.assertEqual(space.check_move(self.source, self.folder, 1).status, "unavailable")

    def test_unavailable_source_is_distinct_from_target(self) -> None:
        with patch.object(space, "volume", return_value=None):
            self.assertEqual(space.check_move(self.source, self.other, 1).status, "source_unavailable")
            self.assertEqual(space.check_move(Path("//nas/share"), self.other, 1).status, "network")

    def test_missing_and_full_drive(self) -> None:
        with patch.object(space, "volume", side_effect=[(1, 200), None]):
            self.assertEqual(space.check_move(self.source, self.other, 1).status, "unavailable")
        for size, result in [(100, space.MoveCheck("", True)), (101, space.MoveCheck("space", True, 1))]:
            with patch.object(space, "volume", side_effect=[(1, 5), (2, 100)]):
                self.assertEqual(space.check_move(self.source, self.other, size), result)

    def test_two_pending_transfers_and_partial_download(self) -> None:
        existing = [space.Reservation(self.source, self.other, 40, 30),
                    space.Reservation(self.folder, self.other, 40, 0)]
        with patch.object(space, "volume", side_effect=lambda path: (2, 100) if path == self.other else (1, 60)):
            plan = space.space_plan(self.source, self.other, existing)
        self.assertEqual(plan["destination"], {"free": 60, "planned": 30})
        self.assertEqual(plan["completion"], {"free": 100, "planned": 80})
        self.assertFalse(plan["same_volume"])

    def test_shared_volume_is_counted_once(self) -> None:
        existing = [space.Reservation(self.source, self.folder, 40, 10),
                    space.Reservation(self.source, None, 50, 20)]
        plan = space.space_plan(self.source, self.folder, existing)
        self.assertEqual(plan["destination"]["planned"], 30)
        self.assertTrue(plan["same_volume"])

    def test_unavailable_target_and_unknown_size(self) -> None:
        existing = [space.Reservation(self.source, self.other, 0, 0)]
        with patch.object(space, "volume", side_effect=lambda path: None if path == self.other else (1, 50)):
            plan = space.space_plan(self.source, self.other, existing)
        self.assertIsNone(plan["completion"])
        self.assertFalse(plan["same_volume"])
        self.assertTrue(plan["incomplete"])

    def test_selected_files_before_and_after_handle(self) -> None:
        download = Mock(hidden=False, lt_status=None)
        download.config.get_selected_files.return_value = [1]
        download.config.get_completed_dir.return_value = None
        download.config.get_dest_dir.return_value = self.source
        download.tdef.get_file_indices.return_value = [0, 1]
        download.tdef.torrent_info.files.return_value.file_size.side_effect = [60]
        self.assertEqual(space.download_sizes(download), (60, 60))
        download.lt_status = Mock(total_wanted=60, total_wanted_done=35)
        self.assertEqual(space.reservations([download]), [space.Reservation(self.source, None, 60, 25)])
        download.lt_status.total_wanted_done = 60
        self.assertEqual(space.reservations([download]), [])
        download.hidden = True
        download.lt_status.total_wanted_done = 5
        self.assertEqual(space.reservations([download]), [])

    def test_pending_magnet(self) -> None:
        download = Mock(lt_status=None)
        download.tdef.torrent_info = None
        self.assertEqual(space.download_sizes(download), (0, 0))

    def test_native_move_errors(self) -> None:
        with patch.object(space.sys, "platform", "win32"):
            for code, expected in [(183, "exists"), (5, "denied"), (112, "space"), (53, "network"),
                                   (21, "unavailable"), (999, "failed")]:
                self.assertEqual(expected, space.move_error_status(code, "system", self.folder))
        self.assertEqual("failed", space.move_error_status(13, "libtorrent", self.folder))
