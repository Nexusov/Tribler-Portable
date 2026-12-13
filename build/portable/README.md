# Tribler Portable 1.0.2

Independent Windows x64 build based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3).
Includes libtorrent 2.1.3 and Rust tunnels 0.1.76 with fixes for multi-hop routes and HTTP trackers.

## Run the portable package

1. Extract the entire [release ZIP](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.0.2) to a writable folder.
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

## Require tunnels for downloads and seeding

This option is off by default. In **Settings → Anonymity**, enable **Require tunnels for all downloads and seeding**.
Click **Save**, choose **Quit** from the tray and restart. The Downloads page confirms when the setting is active.

**Waiting for tunnel** means the client is still building a route with the selected number of hops.
The client keeps looking for a BitTorrent exit. It never switches the task to a direct connection.
A working route still needs reachable peers. After packet loss, the client can use a smaller receive window on the next connection to that peer.

Direct tasks stay on disk and are skipped at startup. Disable the option, save and restart to restore them.
HTTP and HTTPS torrent imports are blocked while the option is active. Use magnet links or local files.
Tunnels can reduce throughput and cannot guarantee anonymity for all traffic.

## File controls and playback

Select a transfer and open **Files** to rename files or change their priority.
Close the player before changing file selection. For browser playback of unsupported formats,
put a trusted Windows build of FFmpeg with libx264 and AAC support in `tools/ffmpeg.exe`.
Conversion requires a completed file and does not support seeking. FFmpeg is optional and is not included.

## Maintenance

Quit the app and run `Maintenance.cmd` from the extracted folder. The menu uses Windows PowerShell.
If scripts are disabled, use the manual update steps below.

* **Check** queries GitHub. **Update** checks the ZIP against GitHub's SHA-256 digest and
  prepares a new folder. Keep the original for rollback.
* **Backup** copies the entire folder except `Temp`. **Restore** creates a separate copy.
  Allow enough free space for local downloads. Back up external files separately.
* **Import** copies the installed Tribler 8 profile, including its identity keys and tasks.
  Close all copies and import before the first portable launch. Existing tasks still reference their original files.
  Run only one copy of the imported profile at a time.
* **Clean** clears temporary files after confirmation.

## Move or update manually

Move the entire folder while Tribler is closed. Paths inside it follow the new drive letter.
External destinations must remain available at their original locations.

For updates from a previous portable build, back up the entire closed folder, then extract the [new ZIP](https://github.com/Nexusov/Tribler-Portable/releases) separately.
Copy `Data`, `Downloads` and any custom download folders into the new directory, preserving their layout.
Start only one copy of a profile at a time. To roll back, quit and restore the original backup.

## Build from source

Skip this section if you downloaded the Windows ZIP. To build the `portable` branch, use Windows x64,
CPython 3.12 x64, Node.js 22, Git, PowerShell 7 and 7-Zip with NSIS support. For the tunnel module, install
stable Rust with the MSVC toolchain, Visual Studio C++ Build Tools and Perl. Download
[Tribler_8.4.3_x64.exe](https://github.com/Tribler/tribler/releases/tag/v8.4.3) to the root of your
[portable checkout](https://github.com/Nexusov/Tribler-Portable/tree/portable). The build verifies the installer checksum and extracts it without running it.

Run these commands in PowerShell from the repository root.

```powershell
git submodule update --init pyipv8
./build/portable/tunnels/build.ps1
Push-Location src/tribler/ui
npm ci --no-audit --no-fund --ignore-scripts
npm run build
Pop-Location
python -B build/portable/build.py Tribler_8.4.3_x64.exe output/Tribler-Portable.zip --seven-zip "C:\Program Files\7-Zip\7z.exe"
python -B build/portable/smoke.py output/Tribler-Portable.zip
```

The build reuses the upstream launcher and Python runtime. It verifies the libtorrent wheel, builds the patched tunnel module with a locked dependency list, compiles py-ipv8 and packages the browser interface.
It runs regression tests against the packaged modules and writes a ZIP and SHA-256 checksum to `output`.

The smoke test launches the executable with networking enabled in a disposable profile.
It checks repeat launches, clean shutdown and resuming a local test torrent after moving the folder.
It also verifies that requiring tunnels preserves a direct task without starting it.

To test recovery from packet loss, extract the ZIP to `output/test` and run the following command.
The test uses a local seeder, relay and exit. It waits for libtorrent to reconnect automatically.

```powershell
python -B build/portable/check_mtu.py "output/test/Tribler Portable/lib"
```

[Tribler Portable](https://github.com/Nexusov/Tribler-Portable) is based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3).
See `LICENSE.txt` for the GNU General Public License v3 and the bundled notices for component licenses.
