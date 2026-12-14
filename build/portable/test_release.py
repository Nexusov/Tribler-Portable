"""Portable updates with local GitHub fixtures. No network access."""
import hashlib
import io
import json
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from zipfile import ZipFile, ZipInfo

from tribler.core import portable_release as releases


class ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "stage"
        self.work.mkdir()
        (self.root / "portable-version.txt").write_text("v1.1.9", encoding="ascii")
        self.enterContext(patch.object(releases, "WINDOWS", True))

    def fixture(self, *extra: str | ZipInfo, version: str = "v1.1.10") -> None:
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("Tribler Portable/Tribler.exe", b"new")
            archive.writestr("Tribler Portable/portable.ini", b"")
            archive.writestr("Tribler Portable/portable-version.txt", version)
            archive.writestr("Tribler Portable/lib/library.zip", b"lib")
            for path in extra:
                if isinstance(path, str):
                    entry = ZipInfo(path)
                    # ZipInfo normalizes backslashes on Windows, so write the raw test path.
                    entry.filename = path
                    path = entry
                archive.writestr(path, b"unexpected")
        self.archive = data.getvalue()
        name = "Tribler-Portable-1.1.10-win-x64.zip"
        self.asset = {
            "name": name, "size": len(self.archive), "digest": "sha256:" + hashlib.sha256(self.archive).hexdigest(),
            "browser_download_url": f"https://github.com/Nexusov/Tribler-Portable/releases/download/v1.1.10/{name}",
        }
        self.metadata = {"tag_name": "v1.1.10", "assets": [self.asset], "prerelease": False, "draft": False}

    def check(self) -> releases.Release | None:
        with patch.object(releases, "urlopen", return_value=io.BytesIO(json.dumps(self.metadata).encode())) as request:
            found = releases.latest(self.root)
            self.assertEqual(request.call_args.args[0],
                             "https://api.github.com/repos/Nexusov/Tribler-Portable/releases/latest")
            return found

    def stage(self) -> Path:
        release = self.check()
        assert release is not None
        with patch.object(releases, "urlopen", return_value=io.BytesIO(self.archive)) as request:
            result = releases.stage(release, self.work)
            self.assertEqual(request.call_args.args[0], self.asset["browser_download_url"])
            return result

    def test_stage_newer_version(self) -> None:
        self.fixture()
        root = self.stage()
        self.assertEqual(root, self.work / "Tribler Portable")
        self.assertEqual((root / "Tribler.exe").read_bytes(), b"new")
        self.assertEqual((self.root / "portable-version.txt").read_text(), "v1.1.9")

    def test_download_progress(self) -> None:
        self.fixture()
        release = self.check()
        assert release is not None
        progress = Mock()
        partial = self.archive[:23]
        with patch.object(releases, "urlopen", return_value=io.BytesIO(self.archive)) as request:
            request.return_value.read1 = Mock(side_effect=[partial, self.archive[len(partial):], b""])
            releases.stage(release, self.work, progress)
        self.assertEqual([call.args for call in progress.call_args_list],
                         [(len(partial), release.size), (release.size, release.size)])

    def test_slow_streams(self) -> None:
        self.fixture()
        release = self.check()
        assert release is not None
        for download in (False, True):
            for stalled in (False, True):
                with self.subTest(download=download, stalled=stalled):
                    data = self.archive if download else json.dumps(self.metadata).encode()
                    response = io.BytesIO(data)
                    elapsed = 0

                    def read1(size: int) -> bytes:
                        nonlocal elapsed
                        if stalled:
                            raise TimeoutError("stalled")
                        elapsed += 310 if download else 7
                        return response.read(1)

                    response.read1 = read1
                    with (
                        patch.object(releases, "urlopen", return_value=response) as request,
                        patch.object(releases, "monotonic", lambda: elapsed),
                        self.assertRaises(TimeoutError),
                    ):
                        if download:
                            releases.stage(release, self.work)
                        else:
                            releases.latest(self.root)
                    self.assertLessEqual(request.call_args.kwargs["timeout"], 20 if download else 10)
                    self.assertFalse((self.work / "Tribler Portable").exists())

    def test_truncated_metadata(self) -> None:
        response = io.BytesIO(b'{"draft":')
        response.length = 100
        with patch.object(releases, "urlopen", return_value=response), self.assertRaises(releases.IncompleteDownload):
            releases.latest(self.root)

    def test_http_errors_keep_original_reason(self) -> None:
        for error in (URLError("offline"), HTTPError("https://api.github.com", 429, "busy", {}, None)):
            with patch.object(releases, "urlopen", side_effect=error), self.assertRaises(URLError) as caught:
                releases.latest(self.root)
            self.assertIs(caught.exception, error)

    def test_block_page_instead_of_json_or_zip(self) -> None:
        self.fixture()
        release = self.check()
        assert release is not None
        page = b"  <!doctype html><html>Denied</html>"
        with patch.object(releases, "urlopen", return_value=io.BytesIO(page)), self.assertRaises(ConnectionError):
            releases.latest(self.root)
        response = io.BytesIO(b"Request denied")
        response.headers = {"Content-Type": "text/html; charset=UTF-8"}
        with patch.object(releases, "urlopen", return_value=response), self.assertRaises(ConnectionError):
            releases.stage(release, self.work)
        self.assertFalse((self.work / "Tribler Portable").exists())

    def test_invalid_archive(self) -> None:
        self.fixture()
        self.archive = b"not a zip"
        self.asset.update(size=len(self.archive), digest="sha256:" + hashlib.sha256(self.archive).hexdigest())
        with self.assertRaises(ValueError):
            self.stage()

    def test_equal_or_older_version(self) -> None:
        self.fixture()
        for version in ("v1.1.9", "v1.0.99"):
            self.metadata["tag_name"] = version
            self.assertIsNone(self.check())

    def test_invalid_metadata(self) -> None:
        for field, value in (("tag_name", "v1.1.10-beta"), ("draft", True), ("prerelease", True),
                             ("assets", []), ("size", -1), ("digest", "bad"),
                             ("browser_download_url", "https://example.org")):
            self.fixture()
            owner = self.asset if field in self.asset else self.metadata
            owner[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check()

    def test_preexisting_stage(self) -> None:
        self.fixture()
        target = self.work / "Tribler Portable"
        target.mkdir()
        (target / "Tribler.exe").write_bytes(b"untouched")
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual((target / "Tribler.exe").read_bytes(), b"untouched")

    def test_integrity(self) -> None:
        for archive in ("tamper", "truncate", "append"):
            self.fixture()
            self.archive = {"tamper": b"x" + self.archive[1:], "truncate": self.archive[:-1],
                            "append": self.archive + b"x"}[archive]
            with self.subTest(archive=archive), self.assertRaises(ValueError):
                self.stage()
            self.assertFalse((self.work / "Tribler Portable").exists())

    def test_reject_unsafe_entries_before_extracting(self) -> None:
        link = ZipInfo("Tribler Portable/link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for path in ("../escape", "data/file", "Downloads/movie", "Tools/ffmpeg.exe", "TEMP/ready", "Temp./item",
                     "C:/file", r"lib\file", "lib/nuL.txt", "lib/a:b", "lib/LIBRARY.ZIP", "lib/./file", "lib/../file",
                     "lib/FOO~1", "lib", "lib/library.zip/file", link):
            self.fixture(path if isinstance(path, ZipInfo) else "Tribler Portable/" + path)
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.stage()
            self.assertFalse((self.work / "Tribler Portable").exists())

    def test_version_mismatch(self) -> None:
        self.fixture(version="v1.1.11")
        with self.assertRaises(ValueError):
            self.stage()
