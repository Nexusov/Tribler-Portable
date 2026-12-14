Tribler Portable
================

Run Tribler from a writable folder without installing Python

This independent fork is based on `Tribler 8.4.3 <https://github.com/Tribler/tribler/tree/v8.4.3>`_

`Download <https://github.com/Nexusov/Tribler-Portable/releases/latest>`_ · `Discussions <https://github.com/Nexusov/Tribler-Portable/discussions>`_ · `Report a bug <https://github.com/Nexusov/Tribler-Portable/issues/new?template=bug_report.md>`_

Quick start
-----------

1. Extract the entire archive. Keep ``portable.ini`` beside the executable
2. Run ``Tribler.exe`` on Windows or ``./tribler`` on Linux. The interface opens in your browser
3. Choose **Add torrent** to open a torrent file or paste a magnet link

Closing the tab leaves transfers running. Launch the app again to reopen the interface

Choose **Shutdown** before moving the folder or removing the drive

What changed
------------

* Settings, identity keys and transfer progress stay in ``Data``. Keep this folder private. Files go to ``Downloads`` by default
* The browser opens while the core starts. You can rename individual files and change their priority
* Settings save automatically. Tribler checks for updates at startup and asks before installing them
* Tribler searches for exit nodes in parallel and keeps looking if a transfer stalls
* The fork uses libtorrent 2.1.3 and a patched Rust tunnel engine. Fixes keep HTTP trackers working after UDP traffic
  and help stalled uTP downloads recover after packet loss
* To require tunnels for downloads and seeding, enable the option in **Settings → Anonymity** and restart Tribler.
  Transfers wait for a usable exit. Tunnels cannot guarantee anonymity

Move or update
--------------

Move the entire folder within the same operating system. Keep separate Windows and Linux profiles

External downloads must remain at their original paths

**From 1.1.3 onward**, choose **Update** at the bottom of the sidebar and confirm the restart.
Tribler verifies the archive and updates the app in its current folder, preserving settings, trackers, history and downloads

If GitHub is unreachable, the updater retries once through Tor. Torrents never use Tor.
Remove or restore Tor under **Settings → Anonymity**. Choose **View release on GitHub** to download the archive yourself

**From 1.1.2 or earlier**, quit Tribler and run ``Maintenance.cmd`` on Windows or ``./Maintenance.sh update`` on Linux.
The Windows 1.1.2 updater keeps the current path and saves a rollback copy. Linux and earlier Windows updaters create a separate folder

If Windows keeps asking about network access, use option 8 in ``Maintenance.cmd`` to set up firewall rules for this copy

`User and build guide <build/portable/README.md>`_

`Changelog <CHANGELOG.md>`_

`GPL v3 <LICENSE.txt>`_
