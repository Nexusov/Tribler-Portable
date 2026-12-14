"""Exercise the Windows maintenance entry point with disposable profiles and local release fixtures."""
import hashlib
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tribler.core.libtorrent.download_manager.download_config import DownloadConfig
from tribler.portable_paths import configure_portable_paths
from tribler.tribler_config import TriblerConfigManager


@unittest.skipUnless(os.name == "nt", "Windows portable package")
class MaintenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "Перенос [100%]"
        shutil.copytree(Path(__file__).parent / "maintenance", self.root)
        (self.root / "portable.ini").touch()
        (self.root / "Tribler.exe").write_bytes(b"old")
        (self.root / "portable-version.txt").write_text("v1.0.0")
        self.env = dict(os.environ, APPDATA=str(self.base), TEMP=str(self.base), TMP=str(self.base))
        # Windows PowerShell must load its own built-in modules, not PowerShell 7's.
        self.env.pop("PSMODULEPATH", None)

    def run_tool(self, action: str, *, backup: Path | None = None, ok: bool = True, running: bool = False) -> None:
        # Stub GitHub in the child PowerShell session. No real network calls or installed profiles.
        commands = """
        function Invoke-RestMethod { Get-Content -Raw -LiteralPath 'release.json' | ConvertFrom-Json }
        function Invoke-WebRequest { param($OutFile) [IO.File]::Copy("$pwd/release.zip", $OutFile) }
        function Get-Process { if ($env:INSTALLED_RUNNING -eq '1') { return 1 } }
        $ErrorActionPreference = 'Stop'
        & $env:SCRIPT -Action $env:ACTION -BackupFolder $env:BACKUP
        exit $LASTEXITCODE
        """
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", commands],
                                cwd=self.base, capture_output=True, timeout=40,
                                env=dict(self.env, SCRIPT=str(self.root / "Maintenance.ps1"),
                                         ACTION=action, BACKUP=str(backup or ""), INSTALLED_RUNNING=str(int(running))))
        self.assertEqual(ok, result.returncode == 0, (result.stdout, result.stderr))
        self.assertFalse(list(self.base.glob(".tribler-maint-*")))

    def make_profile(self, folder: Path) -> None:
        config = folder / "8.0/configuration.json"
        config.parent.mkdir(parents=True)
        settings = {
            "state_dir": str(folder),
            "api": {"key": "fixture"},
            "watch_folder": {"enabled": True},
            "libtorrent": {"download_defaults": {"saveas": str(folder.parent / "Downloads")}},
        }
        config.write_text(json.dumps(settings))
        (folder / "ec_multichain.pem").write_bytes(b"test")
        (folder / "dlcheckpoints").mkdir()
        (folder / "dlcheckpoints/test.conf").write_text("[download_defaults]\nsaveas = C:\\Media\\100%%\n")

    def test_import_only_into_empty_folder(self) -> None:
        source = self.base / ".Tribler"
        self.make_profile(source)
        self.run_tool("Import", running=True, ok=False)
        self.assertFalse((self.root / "Data").exists())
        self.run_tool("Import")
        data = self.root / "Data"
        config = TriblerConfigManager(data / "8.0/configuration.json")
        configure_portable_paths(config, self.root)
        self.assertEqual(config.get("state_dir"), str(data))
        self.assertIsNone(config.get("api/key"))
        self.assertFalse(config.get("watch_folder/enabled"))
        self.assertEqual(config.get("libtorrent/download_defaults/saveas"), str(self.root / "Downloads"))
        job = DownloadConfig.read(str(data / "dlcheckpoints/test.conf"), DownloadConfig.from_defaults(config))
        self.assertEqual(job.get_dest_dir(), Path("C:/Media/100%"))
        self.assertEqual((data / "ec_multichain.pem").read_bytes(), b"test")
        self.assertIn("fixture", (source / "8.0/configuration.json").read_text())
        self.run_tool("Import", ok=False)

    def test_import_never_publishes_invalid_profile(self) -> None:
        source = self.base / ".Tribler"
        self.make_profile(source)
        path = source / "8.0/configuration.json"
        path.write_text("{invalid")
        self.run_tool("Import", ok=False)
        self.assertFalse((self.root / "Data").exists())
        self.assertEqual(path.read_text(), "{invalid")

    def test_backup_restore_and_cleanup(self) -> None:
        self.make_profile(self.root / "Data")
        temp = self.root / "Temp"
        temp.mkdir()
        (temp / "discard").touch()
        self.run_tool("Backup")
        backup, = self.base.glob("* backup *")
        self.assertFalse((backup / "Temp").exists())
        key = self.root / "Data/ec_multichain.pem"
        key.write_bytes(b"current")
        self.run_tool("Restore", backup=backup)
        restored, = self.base.glob("* restored *")
        self.assertEqual((restored / "Data/ec_multichain.pem").read_bytes(), b"test")
        self.assertEqual(key.read_bytes(), b"current")
        with (temp / "instance.lock").open("a+b"):
            self.run_tool("Backup", ok=False)
            self.run_tool("Clean", ok=False)
        self.assertTrue((temp / "discard").exists())
        self.run_tool("Clean")
        self.assertFalse((temp / "discard").exists())
        self.assertEqual(key.read_bytes(), b"current")

    def make_release(self, *, extra: str = "", prerelease: bool = False) -> None:
        tag = "v1.0.2"
        asset = "Tribler-Portable-1.0.2-win-x64.zip"
        archive = self.base / "release.zip"
        with ZipFile(archive, "w") as package:
            package.writestr("Tribler Portable/Tribler.exe", b"new")
            package.writestr("Tribler Portable/portable.ini", b"")
            package.writestr("Tribler Portable/portable-version.txt", tag)
            if extra:
                package.writestr(extra, b"")
        url = f"https://github.com/Nexusov/Tribler-Portable/releases/download/{tag}/{asset}"
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        metadata = {"tag_name": tag, "prerelease": prerelease, "draft": False,
                    "assets": [{"name": asset, "size": archive.stat().st_size,
                                "digest": "sha256:" + digest, "browser_download_url": url},
                               {"name": "other-win-x64.zip"}]}
        (self.base / "release.json").write_text(json.dumps(metadata))

    def test_tor_conflict_and_removal(self) -> None:
        self.make_profile(self.root / "Data")
        custom = self.root / "Tor/notes"
        custom.parent.mkdir()
        custom.touch()
        self.make_release(extra="Tribler Portable/Tor/tor/tor.exe")
        self.run_tool("Update", ok=False)
        self.assertTrue(custom.is_file())
        (self.root / "Data/tor-removed").touch()
        self.run_tool("Update")
        self.assertTrue(custom.is_file())
        self.assertFalse((self.root / "Tor/tor/tor.exe").exists())

    def test_update_preserves_launcher_path_and_rollback_copy(self) -> None:
        self.make_profile(self.root / "Data")
        (self.root / "Downloads").mkdir()
        (self.root / "Downloads/payload").write_bytes(b"download")
        (self.root / "Temp").mkdir()
        (self.root / "Temp/discard").touch()
        (self.root / "Custom").mkdir()
        (self.root / "Custom/file.txt").write_bytes(b"content")
        (self.root / "tools").mkdir()
        (self.root / "tools/ffmpeg.exe").write_bytes(b"local fixture")
        (self.root / "tools/obsolete.txt").touch()
        self.make_release()
        self.run_tool("Update")
        self.assertEqual((self.root / "Tribler.exe").read_bytes(), b"new")
        self.assertEqual((self.root / "portable-version.txt").read_text(), "v1.0.2")
        rollback, = self.base.glob("* rollback v1.0.0 *")
        self.assertEqual((rollback / "Tribler.exe").read_bytes(), b"old")
        self.assertEqual((rollback / "portable-version.txt").read_text(), "v1.0.0")
        self.assertFalse((rollback / "Temp").exists())
        self.assertTrue((rollback / "tools/obsolete.txt").exists())
        self.assertFalse((self.root / "tools/obsolete.txt").exists())
        for folder in (self.root, rollback):
            self.assertEqual((folder / "tools/ffmpeg.exe").read_bytes(), b"local fixture")
            self.assertEqual((folder / "Custom/file.txt").read_bytes(), b"content")
            self.assertEqual((folder / "Data/ec_multichain.pem").read_bytes(), b"test")
            self.assertEqual((folder / "Downloads/payload").read_bytes(), b"download")
        config = TriblerConfigManager(self.root / "Data/8.0/configuration.json")
        self.assertEqual(config.get("libtorrent/download_defaults/saveas"), str(self.root / "Downloads"))
        self.run_tool("Update")
        self.assertEqual(len(list(self.base.glob("* rollback *"))), 1)

    def test_update_rejects_running_client(self) -> None:
        self.make_release()
        (self.root / "Temp").mkdir()
        with (self.root / "Temp/instance.lock").open("a+b"):
            self.run_tool("Update", ok=False)
        self.assertFalse(list(self.base.glob("* rollback *")))
        self.assertEqual((self.root / "Tribler.exe").read_bytes(), b"old")

    def assert_locked_update_preserves_original(self, name: str) -> None:
        self.make_release()
        # A read handle permits the backup but denies moving the locked file.
        with (self.root / name).open("rb"):
            self.run_tool("Update", ok=False)
        rollback, = self.base.glob("* rollback *")
        for folder in (self.root, rollback):
            self.assertEqual((folder / "Tribler.exe").read_bytes(), b"old")
            self.assertEqual((folder / "portable-version.txt").read_text(), "v1.0.0")

    def test_update_rejects_locked_launcher(self) -> None:
        self.assert_locked_update_preserves_original("Tribler.exe")

    def test_update_restores_launcher_when_later_move_fails(self) -> None:
        self.assert_locked_update_preserves_original("portable-version.txt")

    def test_update_rejects_custom_directory_collision(self) -> None:
        (self.root / "Custom").mkdir()
        (self.root / "Custom/file.txt").write_bytes(b"content")
        self.make_release(extra="Tribler Portable/Custom/new.txt")
        self.run_tool("Update", ok=False)
        self.assertFalse((self.root / "Custom/new.txt").exists())
        self.assertEqual((self.root / "Custom/file.txt").read_bytes(), b"content")
        self.assertEqual((self.root / "Tribler.exe").read_bytes(), b"old")

    def test_keep_packaged_ffmpeg_when_available(self) -> None:
        (self.root / "tools").mkdir()
        (self.root / "tools/ffmpeg.exe").write_bytes(b"old fixture")
        self.make_release(extra="Tribler Portable/tools/ffmpeg.exe")
        self.run_tool("Update")
        self.assertEqual((self.root / "tools/ffmpeg.exe").read_bytes(), b"")

    def test_ignore_legacy_stable_release(self) -> None:
        release = {"tag_name": "v8.4.3-portable.1", "prerelease": False, "draft": False}
        (self.base / "release.json").write_text(json.dumps(release))
        self.run_tool("Check")
        self.run_tool("Update")
        self.assertFalse(list(self.base.glob("* v8.4.3-portable.1")))

    def test_require_newer_stable_release(self) -> None:
        self.make_release(prerelease=True)
        self.run_tool("Update", ok=False)
        self.make_release()
        self.run_tool("Check")
        (self.root / "portable-version.txt").write_text("v1.0.10")
        self.run_tool("Update")
        self.assertFalse(list(self.base.glob("* v1.0.2")))

    def test_reject_corrupt_or_unexpected_package(self) -> None:
        self.make_release()
        (self.base / "release.zip").write_bytes(b"wrong")
        self.run_tool("Update", ok=False)
        self.make_release(extra="Tribler Portable/Data/record")
        self.run_tool("Update", ok=False)
        self.make_release(extra="Tribler Portable/../escape")
        self.run_tool("Update", ok=False)
        self.assertFalse(list(self.base.glob("* v1.0.2")))
        self.assertEqual((self.root / "Tribler.exe").read_bytes(), b"old")
