Tribler Portable
================

Run Tribler Portable on **Windows x64** from a writable folder or USB drive.
No installation or separate Python runtime is required.

`Download 1.0.1 <https://github.com/Nexusov/Tribler-Portable/releases/download/v1.0.1/Tribler-Portable-1.0.1-win-x64.zip>`_ ·
`Release notes and SHA-256 <https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.0.1>`_

This independent fork is based on `Tribler 8.4.3 <https://github.com/Tribler/tribler/tree/v8.4.3>`_.
Its version numbers start at 1.0.0.

Quick start
-----------

1. Extract the entire ZIP. Keep ``portable.ini`` beside ``Tribler.exe``.
2. Run ``Tribler.exe``. The interface opens in your browser.
3. Choose **Add torrent** to open a torrent file or paste a magnet link.

Closing the tab leaves transfers running. Use the tray icon to **Open**
the interface or **Quit** the app.

What changed
------------

* Settings, identity keys and transfer progress stay in ``Data``.
  **Keep this folder private.** Files go to ``Downloads`` by default.
* The browser opens while the core starts. It loads settings, charts and the video player on demand.
  You can rename individual files and change their download priority.
* The client uses libtorrent 2.1.3 and a patched build of Rust tunnels 0.1.76.
  In **Settings → Anonymity**, you can require tunnels for downloads and seeding.
  Save and restart to apply. Tunnels can reduce speed and cannot guarantee anonymity.

Move or update
--------------

Choose **Quit** and wait for the app to exit. Move the entire folder.
Transfers can resume after a drive letter change. External files must stay at their original paths.

Run ``Maintenance.cmd`` to check for updates, back up the folder or restore a copy.
Updates keep the previous folder for rollback.

`User and build guide <build/portable/README.md>`_ ·
`Changelog <CHANGELOG.md>`_ ·
`GPL v3 <LICENSE.txt>`_
