Tribler Portable
================

Run Tribler from a writable folder without installing Python.
This independent fork is based on `Tribler 8.4.3 <https://github.com/Tribler/tribler/tree/v8.4.3>`_.

`Windows x64 ZIP <https://github.com/Nexusov/Tribler-Portable/releases/download/v1.1.2/Tribler-Portable-1.1.2-win-x64.zip>`_ ·
`Linux x86_64 tar.gz <https://github.com/Nexusov/Tribler-Portable/releases/download/v1.1.2/Tribler-Portable-1.1.2-linux-x86_64.tar.gz>`_ ·
`Release notes and checksums <https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.2>`_

Quick start
-----------

1. Extract the entire archive. Keep ``portable.ini`` beside the executable.
2. Run ``Tribler.exe`` on Windows or ``./tribler`` on Linux. The interface opens in your browser.
3. Choose **Add torrent** to open a torrent file or paste a magnet link.

Closing the tab leaves transfers running. Launch the app again to reopen the interface.
Choose **Shutdown** before moving the folder or removing the drive.

What changed
------------

* Settings, identity keys and transfer progress stay in ``Data``. Keep this folder private.
  Files go to ``Downloads`` by default.
* The browser opens while the core starts. You can rename individual files and change their priority.
* The client searches for exits at startup and shows whether it is finding exits or building a tunnel.
  It uses libtorrent 2.1.3 and a patched build of Rust tunnels 0.1.76.
* To require tunnels for downloads and seeding, enable the option in **Settings → Anonymity**,
  save and restart. Without a usable exit, tunneled tasks wait. Tunnels cannot guarantee anonymity.

Move or update
--------------

Move the entire folder within the same operating system. Keep separate Windows and Linux profiles.
External downloads must remain at their original paths.

In builds with in-app updates, choose **Update** at the bottom of the sidebar and confirm the restart.
Tribler verifies the archive and replaces the app in its current folder. Settings, trackers, history and downloads stay in place.
If GitHub is unreachable, the updater retries once through Tor. Remove or restore Tor under **Settings → Anonymity**.
Choose **View release on GitHub** to download the archive in your browser.

For manual updates, quit the app and run ``Maintenance.cmd`` on Windows or ``./Maintenance.sh update`` on Linux.
The Windows updater included in 1.1.2 keeps the app at its current path and saves a rollback copy.
Linux and earlier Windows updaters create a separate folder.

If Windows keeps asking about network access, use option 8 in ``Maintenance.cmd`` to set up firewall rules for this copy.

`User and build guide <build/portable/README.md>`_ ·
`Changelog <CHANGELOG.md>`_ ·
`GPL v3 <LICENSE.txt>`_
