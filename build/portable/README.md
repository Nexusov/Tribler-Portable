# Tribler Portable 1.2.2

Independent Windows x64 and Linux x86_64 builds based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3).
Includes libtorrent 2.1.3 and Rust tunnels 0.1.76 with fixes for multi-hop routes and HTTP trackers

## Run the portable package

1. Extract the [archive for your system](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.2.2) to a writable folder.
   On Linux use `tar -xzf Tribler-Portable-1.2.2-linux-x86_64.tar.gz` on a drive that allows execution
2. Run `Tribler.exe` on Windows or `./tribler` on Linux. Keep `portable.ini` beside the executable
3. Choose **Add torrent** in the browser. Use a magnet link or a local torrent file
4. Closing the tab leaves transfers running. Launch again to reopen the interface.
   Use **Shutdown** to stop the app before moving the folder or removing the drive

The packages include Python. Linux uses browser controls without a tray icon.
Keep separate Windows and Linux profiles. A standard installation can coexist with the portable copy.
Use one portable profile per browser profile

| Folder | Contents |
| --- | --- |
| `Data` | Settings, private identity keys and the state needed to resume transfers |
| `Downloads` | Default destination for downloaded files |
| `Temp` | Temporary files and the lock that prevents a second instance |
| `Tor` | Optional client for retrying failed GitHub update requests |

**Keep `Data` private.** Share only the original archive. Your operating system and your browser can retain history or cache files

## Opening magnet links and torrent files

Tribler tries to select the browser tab that received the download dialog. On Linux, automatic switching needs
an active AT-SPI session and system Python 3 with PyGObject and the Atspi 2.0 bindings.
If switching is unavailable, look for **New download** in the tab title

Choose **Start magnet without metadata** to start now, or wait for the file list to select individual files

With **Download anonymously using proxies** off, Tribler requests the file list directly. Peers and trackers can see your IP address before you click **Download**

## Windows Firewall

On a new PC or path, Tribler can offer to allow incoming TCP and UDP connections on private and public networks.
Choose **Yes** only if you trust the folder and want access on both network types. Windows may ask for administrator approval.
Choose **No** to skip setup for this location. Windows can still display its own alert.
If Windows already created rules and you have no recurring prompts, choose **No**

In `Maintenance.cmd`, choose **7** to check rules, **8** to set them up if Windows keeps asking, or **9** to remove
the rules created by this copy before moving or deleting it. Existing Windows rules are left alone.
Rules stay on the PC and apply to the executable path. Keep the folder private

## Require tunnels for downloads and seeding

This option is off by default. In **Settings → Anonymity**, enable **Require tunnels for all downloads and seeding**.
Settings save automatically. Choose **Shutdown** and restart to activate this setting.
The Downloads page confirms when it is active

**Finding exits** means no BitTorrent exit is known. **Building tunnel** means an exit is known and the route is pending.
The exit counter shows candidates, not a guarantee of connectivity.
The client keeps up to 12 recent public contact addresses in `Data` for six hours and checks them again on startup.
The client keeps looking for a BitTorrent exit. It never switches the task to a direct connection.
A working route still needs reachable peers. After packet loss, the client can use a smaller receive window on the next connection to that peer

Direct tasks stay on disk and are skipped at startup. Disable the option and restart to restore them.
HTTP and HTTPS torrent imports are blocked while the option is active. Use magnet links or local files.
Tunnels can reduce throughput and cannot guarantee anonymity for all traffic

## Move downloads

Right-click one or more downloads and choose **Move to** to move files now, or **Move after download** to schedule a move.
Use **Cancel scheduled move** to keep files in their current folder

In the download dialog, **Remember this folder** saves the path. **Move by default** also enables automatic moves for future downloads.
Turning off **Move after completion** in **Settings → General** keeps the saved path

Tribler checks the destination drive and retries failed scheduled moves every 30 seconds.
Hover over a status in **Downloads** to see why a move is waiting or where the files went

## File controls and playback

Select a transfer and open **Files** to rename files or change their priority.
Close the player before changing file selection. For browser playback of unsupported formats,
put a trusted FFmpeg build with libx264 and AAC support in `tools/ffmpeg.exe` on Windows or `tools/ffmpeg` on Linux.
Conversion requires a completed file and does not support seeking. FFmpeg is optional and is not included

## Update in place

On startup, Tribler checks GitHub for a newer stable release. If a direct check or download fails
because of a connection problem, Tribler retries once through Tor. Torrents never use Tor.
Remove or download Tor again under **Settings → Anonymity**. Restoring it requires access to the
[Tor Project](https://dist.torproject.org/torbrowser/). Updates remember your choice

Choose **Update** at the bottom of the sidebar and confirm. Transfers continue while the archive downloads.
Tribler checks its size and SHA-256 digest, saves your session and restarts in the same folder.
The updater leaves `Data`, `Downloads`, `tools` and custom download folders in place

If the update fails, Tribler keeps running. Open the release link next to **Update** to download it in your browser.
You can also transfer a [Tribler Portable release archive](https://github.com/Nexusov/Tribler-Portable/releases)
from another computer and follow the manual steps below

## Maintenance

Quit the app first. On Linux, run these commands from the extracted folder

| Command | Action |
| --- | --- |
| `./Maintenance.sh check` | Check for updates |
| `./Maintenance.sh update` | Verify the new archive and update in a separate folder |
| `./Maintenance.sh backup` | Copy the app, profile and local downloads, excluding `Temp` |
| `./Maintenance.sh restore "/path/to/backup"` | Restore a Linux backup into a new folder |
| `./Maintenance.sh clean` | Clear temporary files |

On Windows, run `Maintenance.cmd` from the extracted folder. The menu uses Windows PowerShell.
If scripts are disabled, use the manual update steps below

* **Check** queries GitHub. **Update** verifies the ZIP against GitHub's SHA-256 digest.
  The Windows updater keeps the current path and creates a rollback copy including local downloads
* **Backup** copies the entire folder except `Temp`. **Restore** creates a separate copy.
  Allow enough free space for local downloads. Back up external files separately
* **Import** copies the installed Tribler 8 profile, including its identity keys and tasks.
  Close all copies and import before the first portable launch. Existing tasks still reference their original files.
  Run only one copy of the imported profile at a time
* **Clean** clears temporary files after confirmation

## Move or update manually

Move the entire folder while Tribler is closed. Paths inside it follow the new location on the same operating system.
External destinations must remain available at their original locations

For updates from a previous portable build, back up the entire closed folder, then extract the [new archive](https://github.com/Nexusov/Tribler-Portable/releases) separately.
Copy `Data`, `Downloads` and any custom download folders into the new directory, preserving their layout.
Start only one copy of a profile at a time. To roll back, quit and restore the original backup

## Build from source

Use [main](https://github.com/Nexusov/Tribler-Portable/tree/main) for stable builds and
[dev](https://github.com/Nexusov/Tribler-Portable/tree/dev) for work on the next release

For Linux, follow the [Linux workflow](../../.github/workflows/linux.yml) on Ubuntu 22.04.
It builds the patched Rust wheel and web interface, then packages the client with cx_Freeze

For Windows, use Windows x64,
CPython 3.12 x64, Node.js 22.12 or later in the 22.x series, Git, PowerShell 7 and 7-Zip with NSIS support. For the tunnel module, install
stable Rust with the MSVC toolchain, Visual Studio C++ Build Tools and Perl. Download
[Tribler_8.4.3_x64.exe](https://github.com/Tribler/tribler/releases/tag/v8.4.3) to the repository root.
The build verifies the installer checksum and extracts it without running it

Run these commands in PowerShell from the repository root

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
It runs regression tests against the packaged modules and writes a ZIP and SHA-256 checksum to `output`

The smoke test launches the executable with networking enabled in a disposable profile.
It checks repeat launches, clean shutdown and resuming a local test torrent after moving the folder.
It also verifies that requiring tunnels preserves a direct task without starting it

To test recovery from packet loss, extract the ZIP to `output/test` and run the following command.
The test uses a local seeder, relay and exit. It waits for libtorrent to reconnect automatically

```powershell
python -B build/portable/check_mtu.py "output/test/Tribler Portable/lib"
```

[Tribler Portable](https://github.com/Nexusov/Tribler-Portable) is based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3).
See `LICENSE.txt` for the GNU General Public License v3 and the bundled notices for component licenses
