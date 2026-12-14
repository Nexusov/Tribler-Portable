"""Build a portable ZIP from the verified Windows distribution and this source tree."""
from __future__ import annotations

import argparse
import hashlib
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SRC = REPO / "src"
INSTALLER_SHA256 = "af007ac7e77d823ea7beba1e4762fcf112a50e710b668f2ba923feceeac038dd"
TUNNEL_WHEEL = "ipv8_rust_tunnels-0.1.76+portable.6-cp312-cp312-win_amd64.whl"
WHEELS = {
    "65/fc/67376d03365c9b9ff62872dd4c73714ad78d28091675f45a6c31cf9a3fe0/libtorrent-2.1.3-cp312-cp312-win_amd64.whl":
        "9cb8cbf4dc96b9570908d3db606bd2d50cd951b9568e7b7c0fb95e13734929e9",
}
VERSION = (HERE / "portable-version.txt").read_text(encoding="ascii").strip()
# Pure Python imports on the startup path. Packages with native extensions or
# runtime data files must stay on disk beside the launcher.
ZIP_PACKAGES = (
    "aiohappyeyeballs", "aiosignal", "apispec", "asyncio", "attr", "collections", "concurrent", "email",
    "html", "http", "idna", "importlib", "ipv8", "jinja2", "json", "logging", "marshmallow", "re",
    "requests", "urllib", "urllib3", "webargs",
)


def package_sources(root: Path) -> None:
    """Ship every tracked runtime module, including new modules added to the fork."""
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "src/tribler/*.py"], cwd=REPO
    ).decode("utf-8").split("\0")
    for name in filter(None, files):
        path = Path(name).relative_to("src")
        if path.parts[1] in {"ui", "test_unit", "test_integration"}:
            continue
        compile_module(SRC / path, (root / "lib" / path).with_suffix(".pyc"))
        target = root / "tribler_source" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SRC / path, target)


def compile_module(source: Path, target: Path) -> None:
    py_compile.compile(str(source), cfile=str(target), dfile=source.relative_to(REPO).as_posix(),
                       doraise=True, optimize=1, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)


def install_network_stack(lib: Path, cache: Path) -> None:
    tunnel_wheel = cache / TUNNEL_WHEEL
    if not tunnel_wheel.is_file():
        raise FileNotFoundError("Run build/portable/tunnels/build.ps1 to build the Windows tunnel engine first")
    with ZipFile(tunnel_wheel) as package:
        package.extractall(lib)

    for location, digest in WHEELS.items():
        wheel = cache / Path(location).name
        if not wheel.exists():
            with urlopen(f"https://files.pythonhosted.org/packages/{location}", timeout=120) as response:
                body = response.read()
            if hashlib.sha256(body).hexdigest() != digest:
                raise ValueError(f"Incorrect download for {wheel.name}")
            wheel.write_bytes(body)
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Incorrect SHA-256 for {wheel.name}")
        with ZipFile(wheel) as package:
            package.extractall(lib)

    ipv8 = REPO / "pyipv8"
    compile_module(ipv8 / "ipv8_service.py", lib / "ipv8_service.pyc")
    for source in (ipv8 / "ipv8").rglob("*.py"):
        relative = source.relative_to(ipv8)
        if "test" not in relative.parts:
            compile_module(source, (lib / relative).with_suffix(".pyc"))
    shutil.copyfile(ipv8 / "LICENSE", lib / "ipv8/LICENSE")
    shutil.copyfile(HERE / "libtorrent-LICENSE.txt", lib / "libtorrent/LICENSE.txt")


def prepare(installer: Path, seven_zip: str, root: Path, cache: Path) -> None:
    if hashlib.sha256(installer.read_bytes()).hexdigest() != INSTALLER_SHA256:
        raise ValueError("Expected the official Tribler_8.4.3_x64.exe from GitHub Releases")

    # Upstream reset scripts target the installed profile and downloads outside this folder.
    subprocess.run([seven_zip, "x", str(installer), f"-o{root}", "-y", "-xr!*.bat", "-x!$PLUGINSDIR",
                    "-x!Uninstall.exe.nsis", "-x!tribler.nsi", "-x!lib/ipv8/*", "-x!lib/ipv8_rust_tunnels/*",
                    "-x!lib/libtorrent/*",
                    "-x!lib/tribler/core/*", "-x!tribler_source/tribler/core/*",
                    "-x!lib/tribler/ui/dist/*", "-x!tribler_source/tribler/ui/dist/*"], check=True)
    lib = root / "lib"
    if any(root.rglob("*.bat")):
        raise ValueError("Unexpected upstream batch script in the portable package")
    install_network_stack(lib, cache)
    package_sources(root)
    subprocess.run([sys.executable, "-B", str(SRC / "tribler/core/tor_bundle.py"), str(root)], check=True)

    compile_module(SRC / "run_tribler.py", lib / "tribler/run.pyc")
    shutil.copyfile(SRC / "run_tribler.py", root / "tribler_source/run_tribler.py")
    main_name = "__main__tribler.pyc"
    main = root.parent / main_name
    compile_module(HERE / "entry.py", main)
    archive = lib / "library.zip"
    rebuilt = root.parent / "library.zip"
    with ZipFile(archive) as original, ZipFile(rebuilt, "w", ZIP_DEFLATED) as output:
        original.getinfo(main_name)
        for item in original.infolist():
            if item.filename not in (main_name, "ipv8_service.pyc") and not item.filename.startswith(
                ("ipv8_rust_tunnels-", "libtorrent-")
            ):
                output.writestr(item, original.read(item))
        output.write(main, main_name)
        # Store bytecode uncompressed here. The outer release ZIP compresses it once.
        for package in ZIP_PACKAGES:
            for path in sorted((lib / package).rglob("*.pyc")):
                output.write(path, path.relative_to(lib), compress_type=ZIP_STORED)
                path.unlink()
    rebuilt.replace(archive)

    for folder in (lib, root / "tribler_source"):
        shutil.copytree(SRC / "tribler/ui/dist", folder / "tribler/ui/dist", dirs_exist_ok=True)
        page = folder / "tribler/ui/dist/index.html"
        html = page.read_text(encoding="utf-8")
        if "PORTABLE_VERSION" not in html or "PORTABLE_PLATFORM" not in html:
            raise ValueError("Rebuild the Web UI before packaging")
        html = html.replace("PORTABLE_VERSION", VERSION).replace("PORTABLE_PLATFORM", "windows")
        page.write_text(html, encoding="utf-8")
    for name in ("Maintenance.cmd", "Maintenance.ps1", "Firewall.ps1"):
        shutil.copyfile(HERE / "maintenance" / name, root / name)
    shutil.copyfile(HERE / "portable-version.txt", root / "portable-version.txt")
    shutil.copyfile(REPO / "LICENSE.txt", root / "LICENSE.txt")
    shutil.copyfile(HERE / "README.md", root / "README.md")
    (root / "portable.ini").write_text("[Tribler]\nPortable=1\n", encoding="ascii")


def build() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seven-zip", default="7z.exe")
    parser.add_argument("--cache", type=Path, default=REPO / "output/wheels")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32" or sys.maxsize <= 2**32:
        parser.error("Use Windows x64 CPython 3.12")

    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "Tribler Portable"
        prepare(args.installer.resolve(), args.seven_zip, root, args.cache)
        lib = root / "lib"
        # Let the test process unload native DLLs before cleaning the staging directory.
        subprocess.run([sys.executable, "-B", str(HERE / "test_package.py"), str(lib)], check=True)

        args.output.parent.mkdir(exist_ok=True, parents=True)
        with ZipFile(args.output, "w", ZIP_DEFLATED) as output:
            for path in sorted(root.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    output.write(path, path.relative_to(root.parent))
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix(".zip.sha256").write_text(f"{digest}  {args.output.name}\n", encoding="ascii")


if __name__ == "__main__":
    build()
