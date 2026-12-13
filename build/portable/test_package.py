"""Run regression tests against the exact frozen modules shipped in the ZIP."""
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    lib = Path(sys.argv.pop())
    sys.path[:0] = [str(lib), str(lib / "library.zip")]
    tests = unittest.defaultTestLoader.discover(str(Path(__file__).parent))
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    raise SystemExit(not result.wasSuccessful())
