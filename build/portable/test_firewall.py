"""Check startup decisions and the real maintenance entry point without changing the host firewall."""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tribler import windows_firewall


@unittest.skipUnless(os.name == "nt", "Windows portable package")
class FirewallTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "Тест [100%] O'Brien"
        shutil.copytree(Path(__file__).parent / "maintenance", self.root)
        (self.root / "portable.ini").touch()
        (self.root / "Tribler.exe").touch()
        (self.root / "Data").mkdir()

    def test_skip_remembered_on_this_machine_and_path_only(self) -> None:
        with patch.object(windows_firewall, "run_offer", return_value=windows_firewall.SKIPPED) as run:
            windows_firewall.offer(self.root)
            windows_firewall.offer(self.root)
            run.assert_called_once()
            moved = self.root.rename(self.root.with_name("Moved"))
            windows_firewall.offer(moved)
            with patch.dict(os.environ, COMPUTERNAME="Other PC"):
                windows_firewall.offer(moved)
            self.assertEqual(run.call_count, 3)

    def test_recheck_on_policy_change(self) -> None:
        with patch.object(windows_firewall, "run_offer", return_value=0) as run:
            with patch.object(windows_firewall, "policy_stamp", return_value=123):
                windows_firewall.offer(self.root)
                windows_firewall.offer(self.root)
                run.assert_called_once()
            with patch.object(windows_firewall, "policy_stamp", return_value=124):
                windows_firewall.offer(self.root)
                self.assertEqual(run.call_count, 2)

    def test_unavailable_helper_does_not_stop_startup(self) -> None:
        with patch.object(windows_firewall, "run_offer", side_effect=OSError):
            windows_firewall.offer(self.root)

    def test_real_read_only_status(self) -> None:
        process = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                                  str(self.root / "Maintenance.ps1"), "-Action", "FirewallStatus"],
                                 capture_output=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn(b"No matching", process.stdout)

    def test_scoped_rules(self) -> None:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                                 str(Path(__file__).with_name("test_firewall.ps1")), str(self.root)],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
