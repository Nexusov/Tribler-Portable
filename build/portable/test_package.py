"""Run regression tests against the exact frozen modules shipped in the ZIP."""
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    lib = Path(sys.argv.pop())
    sys.path[:0] = [str(lib), str(lib / "library.zip")]
    import libtorrent
    import ipv8_rust_tunnels

    assert libtorrent.__version__ == "2.1.3.0"
    assert ipv8_rust_tunnels.__version__ == "0.1.76+portable.4"
    tests = unittest.defaultTestLoader.discover(str(Path(__file__).parent))
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    raise SystemExit(not result.wasSuccessful())
