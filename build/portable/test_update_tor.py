"""Verify the client lifecycle and HTTPS routing without a public Tor connection."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

from tribler.core import update_tor as client


class TorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "Temp").mkdir()
        self.enterContext(patch.object(client.tor_bundle, "verify"))
        self.launch = self.enterContext(patch.object(client.subprocess, "Popen"))
        self.process = self.launch.return_value.__enter__.return_value
        self.process.poll.return_value = None

    def test_abort_and_cleanup(self) -> None:
        with self.assertRaises(InterruptedError), client.tor_opener(self.root, lambda: True):
            self.fail()
        self.process.terminate.assert_called_once()
        self.assertEqual(list((self.root / "Temp").iterdir()), [])

    def test_timeout_and_early_exit(self) -> None:
        with patch.object(client, "BOOTSTRAP_TIMEOUT", 0), self.assertRaises(TimeoutError):
            with client.tor_opener(self.root, lambda: False):
                self.fail()
        self.process.poll.return_value = 1
        with self.assertRaises(ConnectionError), client.tor_opener(self.root, lambda: False):
            self.fail()
        self.assertEqual(list((self.root / "Temp").iterdir()), [])

    def test_connect_even_with_proxy_bypass(self) -> None:
        address = "127.0.0.1:41234"
        output = f"Opened HTTP tunnel listener connection (ready) on {address}\nBootstrapped 100%".encode()
        with (
            patch.object(Path, "read_bytes", return_value=output),
            patch.dict(os.environ, {"NO_PROXY": "*", "HTTPS_PROXY": "http://example.invalid"}),
            client.tor_opener(self.root, lambda: False) as opener,
            patch("http.client.HTTPSConnection.connect", side_effect=ConnectionRefusedError()),
        ):
            for host in ("api.github.com", "github.com", "release-assets.githubusercontent.com"):
                request = Request(f"https://{host}/")
                with self.assertRaises(URLError):
                    opener.open(request)
                self.assertEqual(request.host, address)
                self.assertEqual(request._tunnel_host, host)
            for url in ("http://github.com", "https://example.com", "https://github.com.evil.example"):
                with self.assertRaises(ValueError):
                    opener.open(url)
        self.process.terminate.assert_called_once()
        self.assertEqual(list((self.root / "Temp").iterdir()), [])
