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
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SRC = REPO / "src"
INSTALLER_SHA256 = "af007ac7e77d823ea7beba1e4762fcf112a50e710b668f2ba923feceeac038dd"
MODULES = (
    "tribler/portable_paths.py",
    "tribler/core/libtorrent/download_manager/download_config.py",
    "tribler/core/libtorrent/download_manager/download_manager.py",
    "tribler/core/libtorrent/download_manager/download_state.py",
    "tribler/core/restapi/webui_endpoint.py",
    "tribler/core/versioning/manager.py",
)


def compile_module(source: Path, target: Path) -> None:
    py_compile.compile(str(source), cfile=str(target), dfile=source.relative_to(REPO).as_posix(),
                       doraise=True, optimize=1, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)


def prepare(installer: Path, seven_zip: str, root: Path) -> None:
    if hashlib.sha256(installer.read_bytes()).hexdigest() != INSTALLER_SHA256:
        raise ValueError("Expected the official Tribler_8.4.3_x64.exe from GitHub Releases")

    subprocess.run([seven_zip, "x", str(installer), f"-o{root}", "-y", "-x!$PLUGINSDIR", "-x!Uninstall.exe.nsis",
                    "-x!tribler.nsi"], check=True)
    lib = root / "lib"
    for module in MODULES:
        compile_module(SRC / module, (lib / module).with_suffix(".pyc"))
        shutil.copyfile(SRC / module, root / "tribler_source" / module)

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
            if item.filename != main_name:
                output.writestr(item, original.read(item))
        output.write(main, main_name)
    rebuilt.replace(archive)

    for folder in (lib, root / "tribler_source"):
        shutil.copyfile(HERE / "index.html", folder / "tribler/ui/dist/index.html")
    shutil.copyfile(REPO / "LICENSE.txt", root / "LICENSE.txt")
    shutil.copyfile(HERE / "README.md", root / "README.md")
    (root / "portable.ini").write_text("[Tribler]\nPortable=1\n", encoding="ascii")


def build() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seven-zip", default="7z.exe")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32" or sys.maxsize <= 2**32:
        parser.error("Use Windows x64 CPython 3.12")

    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "Tribler Portable"
        prepare(args.installer.resolve(), args.seven_zip, root)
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
