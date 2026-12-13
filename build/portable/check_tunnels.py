"""Use the packaged native modules with the source tree's loopback tunnel fixtures."""
import asyncio
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[2]
    lib = Path(sys.argv.pop()).resolve()
    sys.path[:0] = [str(repo / "src"), str(repo / "pyipv8"), str(lib), str(lib / "library.zip")]
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    suite = unittest.defaultTestLoader.loadTestsFromNames([
        "tribler.test_unit.core.tunnel.test_exit_discovery",
        "tribler.test_unit.core.tunnel.test_community",
        "tribler.test_unit.core.tunnel.test_discovery",
        "tribler.test_integration.test_anon_download",
    ])
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
