# Tribler Portable for Windows x64

**Stable build 8.4.3-1** includes libtorrent 2.0.13 and Rust tunnels 0.1.51.
The browser shows the upstream version 8.4.3.

## Run the portable package

1. Extract the entire [release ZIP](https://github.com/Nexusov/Tribler-Portable/releases/tag/v8.4.3-portable.1) to a writable folder.
   Keep `portable.ini` beside `Tribler.exe`. The package includes Python.
2. Run `Tribler.exe` and choose **Add torrent** in the browser. Use a magnet link or a local torrent file.
3. Close the tab to leave transfers running. To reopen the interface, choose **Open** from the tray
   or run `Tribler.exe` again. The local port may change between sessions.
4. Choose **Quit** from the tray and wait for Tribler to exit before moving the folder or removing the drive.

The first run creates a separate profile. You can keep a standard installation on the same PC.
Use one portable profile per browser profile.

| Folder | Contents |
| --- | --- |
| `Data` | Settings, private identity keys and the state needed to resume transfers |
| `Downloads` | Default destination for downloaded files |
| `Temp` | Temporary files and the lock that prevents a second instance |

**Keep `Data` private.** Share only the original ZIP. Windows and your browser can retain history or cache files.

## Move or update

Move the entire folder while Tribler is closed. Paths inside it follow the new drive letter.
External destinations must remain available at their original locations.

For updates, back up the entire closed folder, then extract the [new ZIP](https://github.com/Nexusov/Tribler-Portable/releases) separately.
Copy `Data`, `Downloads` and any custom download folders into the new directory, preserving their layout.
Start only one copy of a profile at a time. To roll back, quit and restore the original backup.

## Build from source

Skip this section if you downloaded the Windows ZIP. To build the `portable` branch, use Windows x64,
CPython 3.12 x64, Git and 7-Zip with NSIS support. Download
[Tribler_8.4.3_x64.exe](https://github.com/Tribler/tribler/releases/tag/v8.4.3) to the root of your
[portable checkout](https://github.com/Nexusov/Tribler-Portable/tree/portable). The build verifies the installer checksum and extracts it without running it.

Run these commands in PowerShell from the repository root.

```powershell
python -B build/portable/build.py Tribler_8.4.3_x64.exe output/Tribler-Portable.zip --seven-zip "C:\Program Files\7-Zip\7z.exe"
python -B build/portable/smoke.py output/Tribler-Portable.zip
```

The build reuses the upstream launcher and Python runtime. It keeps the bundled network libraries and packages a new loading screen with the original interface assets.
It runs regression tests against the packaged modules and writes a ZIP and SHA-256 checksum to `output`.

The smoke test launches the executable with networking enabled in a disposable profile.
It checks repeat launches, clean shutdown and resuming a local test torrent after moving the folder.

[Tribler Portable](https://github.com/Nexusov/Tribler-Portable) is based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3).
See `LICENSE.txt` for the GNU General Public License v3 and the bundled notices for component licenses.
