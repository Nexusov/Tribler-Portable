"""Test both Tor packages without downloading them or launching a proxy."""
from __future__ import annotations

import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from tribler.core import tor_bundle as tor


def fixture(bundle: tor.Bundle) -> tuple[tor.Bundle, bytes]:
    stream = io.BytesIO()
    contents = hashlib.sha256()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name in sorted(bundle.files | {"../outside", "tor/unused"}):
            data = name.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
            if name in bundle.files:
                contents.update(hashlib.sha256(data).digest())
    data = stream.getvalue()
    return bundle._replace(size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                           contents=contents.hexdigest()), data


class BundleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Portable тест"
        self.root.mkdir()
        self.network = self.enterContext(patch.object(tor, "urlopen"))

    def test_roundtrip(self) -> None:
        for platform in (tor.WINDOWS, tor.LINUX):
            bundle, data = fixture(platform)
            with self.subTest(bundle.os), patch.object(tor, "BUNDLE", bundle):
                self.network.side_effect = [io.BytesIO(data), io.BytesIO(data)]
                tor.install(self.root)
                tor.verify(self.root)
                self.assertTrue(tor.installed(self.root))
                self.assertEqual({p.relative_to(self.root / "Tor").as_posix()
                                  for p in self.root.rglob("*") if p.is_file()}, bundle.files)
                tor.executable(self.root).write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    tor.verify(self.root)
                tor.remove(self.root)
                self.assertFalse(tor.installed(self.root))
                self.assertEqual(list(self.root.iterdir()), [])
                tor.install(self.root)
                tor.verify(self.root)
                tor.remove(self.root)

    def test_restore_incomplete_installation(self) -> None:
        bundle, data = fixture(tor.BUNDLE)
        self.network.side_effect = [io.BytesIO(data), URLError("offline"), io.BytesIO(data)]
        with patch.object(tor, "BUNDLE", bundle):
            tor.install(self.root)
            tor.executable(self.root).unlink()
            self.assertFalse(tor.installed(self.root))
            with self.assertRaises(URLError):
                tor.install(self.root)
            self.assertTrue((self.root / "Tor/docs/tor.txt").is_file())
            tor.install(self.root)
            tor.verify(self.root)

    def test_abort_during_restore(self) -> None:
        self.network.return_value = io.BytesIO(b"partial")
        with self.assertRaises(InterruptedError):
            tor.install(self.root, lambda: True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_time_limit(self) -> None:
        self.network.return_value = io.BytesIO(b"slow")
        with patch.object(tor, "monotonic", side_effect=[0, tor.DOWNLOAD_TIMEOUT + 1]), self.assertRaises(TimeoutError):
            tor.install(self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bad_download(self) -> None:
        bundle, data = fixture(tor.BUNDLE)
        for payload in (data[:-1], data + b"x", b"x" + data[1:], URLError("offline")):
            with patch.object(tor, "BUNDLE", bundle), self.assertRaises((ValueError, OSError)):
                self.network.side_effect = [io.BytesIO(payload) if isinstance(payload, bytes) else payload]
                tor.install(self.root)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_archive_fallback(self) -> None:
        bundle, data = fixture(tor.BUNDLE)
        self.network.side_effect = [HTTPError("", 404, "", None, None), io.BytesIO(data)]
        with patch.object(tor, "BUNDLE", bundle):
            tor.install(self.root)
        self.assertTrue(self.network.call_args.args[0].startswith("https://archive.torproject.org/"))

    def test_preserve_other_files(self) -> None:
        notes = self.root / "Tor/docs/notes.txt"
        notes.parent.mkdir(parents=True)
        notes.write_text("personal")
        for action in (tor.install, tor.remove, tor.verify):
            with self.assertRaises(ValueError):
                action(self.root)
            self.assertEqual(notes.read_text(), "personal")
        self.network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
