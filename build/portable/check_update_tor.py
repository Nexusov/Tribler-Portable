"""Opt-in live check of a small release asset through the bundled Tor client."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from tribler.core import portable_release, tor_bundle
from tribler.core.update_tor import tor_opener


def check() -> None:
    with TemporaryDirectory(prefix="Tribler Portable ") as temp:
        root = Path(temp)
        (root / "Temp").mkdir()
        (root / "portable-version.txt").write_text("v0.0.1", encoding="ascii")
        release = portable_release.latest(root)
        assert release, "Expected a stable public release."
        tor_bundle.install(root)
        started = monotonic()
        with tor_opener(root, lambda: False) as opener:
            print(f"Tor connected in {monotonic() - started:.1f}s", flush=True)
            with opener.open(release.url + ".sha256", timeout=20) as response:
                checksum = response.read(1024).decode("ascii").split()[0]
            assert "sha256:" + checksum == release.digest
            print(f"Verified the {release.tag} checksum downloaded through Tor.")
        assert not list((root / "Temp").iterdir())


if __name__ == "__main__":
    check()
