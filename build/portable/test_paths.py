"""Exercise settings and checkpoint round trips against the packaged dependencies."""
from __future__ import annotations

import asyncio
import unittest
from copy import deepcopy
from os import name
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.core.libtorrent.download_manager.download_manager import upgrade_checkpoint
from tribler.core.versioning.manager import VersioningManager
from tribler.portable_paths import configure_portable_paths
from tribler.tribler_config import TriblerConfigManager


class PortablePathsTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "Portable 100% 📁"
        self.root.mkdir()
        (self.root / "portable.ini").touch()
        (self.root / "Data" / "8.0").mkdir(parents=True)

    def load(self) -> TriblerConfigManager:
        state = self.root / "Data"
        settings = TriblerConfigManager(state / "8.0" / "configuration.json")
        # A fresh TriblerConfigManager references the process-wide defaults.
        settings.configuration = deepcopy(settings.configuration)
        configure_portable_paths(settings, self.root)
        settings.set("state_dir", str(state))
        return settings

    def test_download_prompt_defaults_and_existing_choice(self) -> None:
        settings = self.load()
        self.assertTrue(settings.get("libtorrent/ask_download_settings"))
        self.assertIsNone(DownloadConfig.from_defaults(settings).get_completed_dir())
        settings.set("libtorrent/ask_download_settings", False)
        settings.write()
        self.assertFalse(self.load().get("libtorrent/ask_download_settings"))

    def test_remembered_folder_moves_with_profile_without_enabling_transfers(self) -> None:
        settings = self.load()
        previous = self.root.parent / "Old"
        settings.set("state_dir", str(previous / "Data"))
        settings.set("libtorrent/download_defaults/remembered_completed_dir", str(previous / "Done"))
        settings.set("libtorrent/ask_download_settings", False)
        settings.write()
        restored = self.load()
        self.assertEqual(restored.get("libtorrent/download_defaults/remembered_completed_dir"), str(self.root / "Done"))
        self.assertIsNone(DownloadConfig.from_defaults(restored).get_completed_dir())
        restored.set("libtorrent/download_defaults/completed_dir", str(self.root / "Done"))
        download = DownloadConfig.from_defaults(restored)
        self.assertEqual(download.get_completed_dir(), self.root / "Done")
        download.set_completed_dir("")
        self.assertIsNone(download.get_completed_dir())

    def test_only_legacy_file_selections_need_a_rewrite(self) -> None:
        config = DownloadConfig.from_defaults(self.load())
        config.config["download_defaults"]["selected_file_indexes"] = "[1, 23]"
        self.assertTrue(upgrade_checkpoint(config))
        self.assertEqual(config.get_selected_files(), [1, 23])
        self.assertFalse(upgrade_checkpoint(config))

    def test_interrupted_settings_save_preserves_previous_file(self) -> None:
        settings = self.load()
        settings.write()
        previous = settings.config_file.read_bytes()
        with patch("tribler.tribler_config.json.dump", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                settings.write()
        self.assertEqual(settings.config_file.read_bytes(), previous)

    def test_interrupted_checkpoint_preserves_previous_file(self) -> None:
        download = DownloadConfig.from_defaults(self.load())
        path = self.root / "Data" / "example.conf"
        download.write(str(path))
        previous = path.read_bytes()
        with patch.object(download.config, "write", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                download.write(str(path))
        self.assertEqual(path.read_bytes(), previous)
        self.assertFalse(list(path.parent.glob("*.tmp")))

    def test_incomplete_profile_cannot_fall_back_to_system_downloads(self) -> None:
        path = self.root / "Data/8.0/configuration.json"
        path.write_text("{}")
        with self.assertRaises(ValueError):
            self.load()
        self.assertEqual(path.read_text(), "{}")

    def test_skip_installer_check(self) -> None:
        manager = VersioningManager(Mock(), self.load())
        self.assertIsNone(asyncio.run(manager.check_version()))

    def test_move_settings_and_restart(self) -> None:
        settings = self.load()
        self.assertEqual(str(self.root / "Downloads"), settings.get("libtorrent/download_defaults/saveas"))
        self.assertTrue((self.root / "Downloads").is_dir())
        settings.set("libtorrent/download_defaults/saveas", str(self.root / "Файлы"))
        settings.set("libtorrent/download_defaults/trackers_file", str(self.root / "config" / "trackers.txt"))
        settings.set("watch_folder/directory", str(self.root / "Watch"))
        external = str(self.root.with_name(self.root.name + " backup"))
        settings.set("libtorrent/download_defaults/completed_dir", external)
        settings.write()

        self.root = self.root.rename(self.root.with_name("Перенос"))
        settings = self.load()
        settings.write()
        settings = self.load()
        self.assertEqual(settings.get("libtorrent/download_defaults/saveas"), str(self.root / "Файлы"))
        self.assertEqual(settings.get("libtorrent/download_defaults/completed_dir"), external)
        self.assertEqual(settings.get("libtorrent/download_defaults/torrent_folder"), "")
        self.assertEqual(settings.get("libtorrent/download_defaults/trackers_file"),
                         str(self.root / "config" / "trackers.txt"))
        self.assertEqual(settings.get("watch_folder/directory"), str(self.root / "Watch"))

    def test_checkpoint_survives_two_moves(self) -> None:
        settings = self.load()
        settings.write()
        config = DownloadConfig.from_defaults(settings)
        config.set_dest_dir(self.root / "Загрузки" / "100%")
        config.set_completed_dir(self.root / "Готово")
        config.set_hops(2)
        config.write(str(self.root / "Data" / "test.conf"))

        for folder in ("Новый путь", "Moved again"):
            self.root = self.root.rename(self.root.with_name(folder))
            settings = self.load()
            settings.write()

        restored = DownloadConfig.read(str(self.root / "Data" / "test.conf"), DownloadConfig.from_defaults(settings))
        self.assertEqual(restored.get_dest_dir(), self.root / "Загрузки" / "100%")
        self.assertEqual(restored.copy().get_completed_dir(), self.root / "Готово")
        self.assertEqual(restored.get_hops(), 2)

    @unittest.skipUnless(name == "nt", "Windows drive letters")
    def test_change_drive_with_sparse_defaults(self) -> None:
        settings = self.load()
        drive = "Y:" if self.root.drive != "Y:" else "Z:"
        previous = Path(drive + "/Tribler")
        settings.set("state_dir", str(previous / "Data"))
        settings.set("libtorrent/download_defaults/saveas", str(previous / "Downloads"))
        settings.set("libtorrent/download_defaults/completed_dir", str(previous.parent / "External"))
        del settings.configuration["libtorrent"]["download_defaults"]["torrent_folder"]
        settings.write()

        restored = self.load()
        self.assertEqual(restored.get("libtorrent/download_defaults/saveas"), str(self.root / "Downloads"))
        self.assertEqual(restored.get("libtorrent/download_defaults/completed_dir"), str(previous.parent / "External"))

    def test_external_checkpoint_paths(self) -> None:
        settings = self.load()
        config = DownloadConfig.from_defaults(settings)
        external = self.root.parent / "Архив"
        config.set_dest_dir(external)
        config.set_completed_dir("")
        config.write(str(self.root / "Data" / "external.conf"))
        self.root = self.root.rename(self.root.with_name("Moved"))
        restored = DownloadConfig.read(str(self.root / "Data" / "external.conf"),
                                       DownloadConfig.from_defaults(self.load()))
        self.assertEqual(restored.get_dest_dir(), external)
        self.assertIsNone(restored.get_completed_dir())

    def test_normal_installation_preserves_relative_paths(self) -> None:
        (self.root / "portable.ini").unlink()
        settings = TriblerConfigManager(self.root / "Data" / "8.0" / "configuration.json")
        settings.configuration = deepcopy(settings.configuration)
        settings.set("state_dir", str(self.root / "Data"))
        config = DownloadConfig.from_defaults(settings)
        config.set_dest_dir("relative")
        self.assertEqual(config.get_dest_dir(), Path("relative"))


if __name__ == "__main__":
    unittest.main()
