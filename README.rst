Tribler Portable
================

Run the `Tribler <https://github.com/Tribler/tribler/tree/v8.4.3>`_ BitTorrent client
from a folder or USB drive on **Windows x64**. This unofficial build requires no installation.

`Download stable ZIP <https://github.com/Nexusov/Tribler-Portable/releases/download/v8.4.3-portable.1/Tribler-Portable-8.4.3-1-win-x64.zip>`_ ·
`Release notes and checksums <https://github.com/Nexusov/Tribler-Portable/releases>`_

Quick start
-----------

1. Extract the entire ZIP to a writable folder. Keep ``portable.ini`` beside ``Tribler.exe``.
2. Run ``Tribler.exe``. The interface opens in your browser.
3. Select **Add torrent** to open a ``.torrent`` file or paste a magnet link.

Closing the tab leaves transfers running. Use the Tribler tray icon to
**Open** the interface or **Quit** the app.

Changes from Tribler 8.4.3
--------------------------

* Settings, keys and transfer progress stay in ``Data``, separate from
  any installed copy of Tribler. **Keep this folder private.**
* By default, files go to ``Downloads`` beside the executable. Transfers
  can resume after a drive letter change if the files stay inside the portable folder.
* Run ``Tribler.exe`` again to reopen the current session. If the page
  fails to load, click **Reload interface**.
* Time estimates count only selected files. Tribler ignores late tracker
  replies for removed downloads.

Move or update
--------------

Choose **Quit** and wait for Tribler to exit before moving the folder,
unplugging the drive or updating.

Move the **entire folder**. Keep external files at their original paths.

For **updates**, back up the folder and extract the new ZIP separately.
Copy ``Data``, ``Downloads`` and any custom download folders into the new
folder, keeping the same layout. To roll back, restore the backup.

`Require tunnels (experimental) <https://github.com/Nexusov/Tribler-Portable/releases/tag/v8.4.3-portable.2>`_ ·
`Build instructions <build/portable/README.md>`_ ·
`GPL v3 <LICENSE.txt>`_
