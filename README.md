# Tribler Portable

Run [Tribler](https://www.tribler.org/) on Windows or Linux from a writable folder. No installation or separate Python setup required

[Download](https://github.com/Nexusov/Tribler-Portable/releases/latest) · [Discussions](https://github.com/Nexusov/Tribler-Portable/discussions) · [Report a bug](https://github.com/Nexusov/Tribler-Portable/issues/new?template=bug_report.md)

This unofficial fork is based on [Tribler 8.4.3](https://github.com/Tribler/tribler/tree/v8.4.3)

## Quick start

1. Extract the entire archive to a writable folder. Keep `portable.ini` beside the executable
2. Run `Tribler.exe` on Windows or `./tribler` on Linux. Tribler opens in your browser
3. Choose **Add torrent**, open a `.torrent` file or paste a magnet link, then choose where to save the files

Closing the tab leaves transfers running. Launch Tribler again to reopen the interface. Use **Shutdown** before moving the folder or unplugging the drive

## What changed

* **Portable profile**\
  Settings, identity keys and transfer progress stay in `Data`. Keep this folder private. Files go to `Downloads` by default
* **Startup and settings**\
  The browser opens while Tribler starts. Settings save automatically
* **File controls**\
  Rename individual files, change their priority or move them after download
* **Tunnels**\
  Tribler searches for exit nodes in parallel and keeps looking if a transfer stalls. The fork uses libtorrent 2.1.3 and a patched Rust tunnel engine that improves HTTP tracker compatibility and helps uTP downloads recover from packet loss

### Move downloads

Right-click one or more downloads and choose **Move to** or **Move after download**. To reuse a folder for future downloads, enable **Move after completion** in **Settings → General**

Tribler checks available space and retries scheduled moves if a drive is unavailable. The **Status** column shows why a move is waiting. Hover over the check mark to see where and when the files moved

![The Downloads list shows moves in progress, unavailable drives, disk space warnings and completed moves](doc/images/file-moves/move-statuses.jpg)

### Magnet links

Choose **Start magnet without metadata** to start now, or wait for the file list to select individual files

With **Download anonymously using proxies** off, Tribler requests the file list directly. Peers and trackers can see your IP address before you click **Download**

### Require tunnels

Enable **Require tunnels for all downloads and seeding** in **Settings → Anonymity** and restart Tribler. Transfers wait for a usable exit. Tunnels cannot guarantee anonymity

## Update or move the app

From version 1.1.3 onward, choose **Update** at the bottom of the sidebar and confirm the restart. Tribler verifies the archive and updates the app in place, keeping settings, trackers, history and downloads

If a connection to GitHub fails and Tor is installed, the updater retries once through Tor. Torrents never use Tor. Manage Tor in **Settings → Anonymity**. For a manual download, choose **View release on GitHub** in the updater

To move the app, shut it down and move the entire folder within the same operating system. Keep separate Windows and Linux profiles. Leave downloads outside the app folder at their original paths

If Windows keeps asking about network access, use option 8 in `Maintenance.cmd` to set up firewall rules for this copy

[User and build guide](build/portable/README.md) · [Changelog](CHANGELOG.md) · [GPL v3](LICENSE.txt)
