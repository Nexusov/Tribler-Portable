"""Linux portable maintenance with local GitHub fixtures and disposable profiles."""
import hashlib
import io
import json
import os
import sys
import tarfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parents[2] / "src")]
import maintenance


class MaintenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(maintenance.portable_release, "WINDOWS", False))
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "Tribler Portable 100%"
        self.root.mkdir()
        (self.root / "portable.ini").touch()
        (self.root / "tribler").write_bytes(b"old")
        (self.root / "portable-version.txt").write_text("v1.1.1")
        (self.root / "Data").mkdir()
        (self.root / "Data/profile").write_bytes(b"test")
        (self.root / "Downloads").mkdir()
        (self.root / "Downloads/book").write_bytes(b"book")
        (self.root / "Temp").mkdir()
        (self.root / "Temp/junk").touch()
        self.target = self.base / "Tribler Portable v1.1.2"
        if os.name != "posix":
            lock = patch.object(maintenance, "profile_lock", return_value=nullcontext())
            lock.start()
            self.addCleanup(lock.stop)

    def invoke(self, *args: str, ok: bool = True) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            result = maintenance.main(self.root, list(args))
        self.assertEqual(result, 0 if ok else 1, out.getvalue())
        self.assertFalse(list(self.base.glob(".tribler-maint-*")))

    def release(self, *extra: tarfile.TarInfo, version: str = "v1.1.2") -> dict:
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            files = {"tribler": b"new", "portable.ini": b"", "portable-version.txt": version.encode(),
                     "lib/library.zip": b"lib"}
            for name, content in files.items():
                item = tarfile.TarInfo(f"Tribler Portable/{name}")
                item.mode = 0o755
                item.size = len(content)
                archive.addfile(item, io.BytesIO(content))
            for item in extra:
                archive.addfile(item)
        self.archive = stream.getvalue()
        name = "Tribler-Portable-1.1.2-linux-x86_64.tar.gz"
        self.asset = {
            "name": name, "size": len(self.archive), "digest": "sha256:" + hashlib.sha256(self.archive).hexdigest(),
            "browser_download_url": f"https://github.com/Nexusov/Tribler-Portable/releases/download/v1.1.2/{name}",
        }
        return {"draft": False, "prerelease": False, "tag_name": "v1.1.2", "assets": [self.asset]}

    def update(self, release: dict, ok: bool = False) -> None:
        with patch.object(maintenance.portable_release, "urlopen", side_effect=[
            io.BytesIO(json.dumps(release).encode()), io.BytesIO(self.archive),
        ]):
            self.invoke("update", ok=ok)
        self.assertEqual(self.target.exists(), ok)
        self.assertEqual((self.root / "tribler").read_bytes(), b"old")

    def test_update(self) -> None:
        self.update(self.release(), ok=True)
        self.assertEqual((self.target / "tribler").read_bytes(), b"new")
        self.assertEqual((self.target / "Data/profile").read_bytes(), b"test")
        self.assertEqual((self.target / "Downloads/book").read_bytes(), b"book")
        self.assertFalse((self.target / "Temp").exists())
        self.invoke("clean")
        self.assertFalse((self.root / "Temp/junk").exists())

    def test_tor_conflict_and_removal(self) -> None:
        custom = self.root / "Tor/notes"
        custom.parent.mkdir()
        custom.touch()
        self.update(self.release(tarfile.TarInfo("Tribler Portable/Tor/tor/tor")))
        self.assertTrue(custom.is_file())
        custom.unlink()
        custom.parent.rmdir()
        (self.root / "Data/tor-removed").touch()
        self.update(self.release(tarfile.TarInfo("Tribler Portable/Tor/tor/tor")), ok=True)
        self.assertFalse((self.target / "Tor").exists())

    def test_backup_restore(self) -> None:
        self.invoke("backup")
        backup, = self.base.glob("Tribler Portable backup *")
        self.assertFalse((backup / "Temp").exists())
        self.invoke("restore", str(backup))
        restored, = self.base.glob("Tribler Portable restored *")
        self.assertEqual((restored / "Downloads/book").read_bytes(), b"book")

    def test_invalid_archive(self) -> None:
        for path in ["../escape", "Tribler Portable/../escape", "Tribler Portable/Data/file",
                     "Tribler Portable/Temp", "Tribler Portable/Downloads/book", "Tribler Portable/tribler"]:
            with self.subTest(path=path):
                self.update(self.release(tarfile.TarInfo(path)))
        link = tarfile.TarInfo("Tribler Portable/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/tmp"
        self.update(self.release(link))
        self.update(self.release(version="v1.1.1"))

    def test_bad_release(self) -> None:
        for field in ("digest", "browser_download_url", "name"):
            release = self.release()
            self.asset[field] += "x"
            self.update(release)
        release = self.release()
        self.archive = b"x" + self.archive[1:]
        self.update(release)
        self.update(dict(self.release(), prerelease=True))

    @unittest.skipUnless(os.name == "posix", "Linux file locking")
    def test_lock(self) -> None:
        with maintenance.profile_lock(self.root):
            self.invoke("backup", ok=False)
            self.invoke("clean", ok=False)
        self.assertTrue((self.root / "Temp/junk").exists())

    @unittest.skipUnless(os.name == "posix", "Linux symlinks")
    def test_link(self) -> None:
        (self.root / "Data/link").symlink_to(self.base)
        self.invoke("backup", ok=False)
        self.update(self.release())


if __name__ == "__main__":
    unittest.main()
