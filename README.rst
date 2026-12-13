Tribler Portable
================

Run Tribler from a folder on a **Windows x64** PC or a removable drive.
Your settings, keys and downloads travel with that folder, even when the
drive letter changes. Tribler Portable is an unofficial build of
`Tribler 8.4.3 <https://github.com/Tribler/tribler/tree/v8.4.3>`_.

`Download stable ZIP <https://github.com/Nexusov/Tribler-Portable/releases/download/v8.4.3-portable.1/Tribler-Portable-8.4.3-1-win-x64.zip>`_ ·
`Experimental release <https://github.com/Nexusov/Tribler-Portable/releases/tag/v8.4.3-portable.2>`_ ·
`All releases and checksums <https://github.com/Nexusov/Tribler-Portable/releases>`_

Choose a build
--------------

* **Stable 8.4.3-1** is recommended for everyday use. It includes the
  portable launcher and Windows fixes with libtorrent 2.0.13 and Rust
  tunnels 0.1.51.
* **Experimental 8.4.3-2** adds an option to require tunnels for all
  downloads and seeding. It updates libtorrent to 2.1.3, Rust tunnels
  to 0.1.76 and the py-ipv8 networking library. Try it in a separate folder.

Both builds display the base version **8.4.3** in the browser. The ZIP
filename identifies the portable release.

Get started
-----------

1. Download the Windows ZIP from **Assets** on the release page. The
   automatically generated source archives do not include the executable.
2. Extract the entire ZIP into a folder you can write to. Keep
   ``portable.ini`` beside ``Tribler.exe``. Python is included.
3. Run ``Tribler.exe``. The interface opens in your default browser.
   The first launch creates a separate profile and leaves any installed
   Tribler profile alone.
4. Choose **Add torrent** to open a local ``.torrent`` file or paste a
   magnet link. You can also drop a torrent file onto ``Tribler.exe``.
   Keep the destination inside the portable folder if you plan to move it.
5. Closing the tab leaves transfers running. Choose **Open** from the
   Windows tray icon or run ``Tribler.exe`` again to return to the same
   session. Choose **Quit** to stop it.

How it differs from the Windows installer
-----------------------------------------

+-------------------+--------------------------------------------+--------------------------------------------+
| Feature           | Tribler 8.4.3 for Windows                  | Tribler Portable                           |
+===================+============================================+============================================+
| Setup             | Windows installer                          | Extract a ZIP to a writable folder         |
+-------------------+--------------------------------------------+--------------------------------------------+
| Default profile   | ``%APPDATA%\.Tribler``                     | ``Data`` beside ``Tribler.exe``            |
+-------------------+--------------------------------------------+--------------------------------------------+
| Default downloads | Your Windows Downloads folder              | ``Downloads`` beside ``Tribler.exe``       |
+-------------------+--------------------------------------------+--------------------------------------------+
| Moving a download | Saved paths refer to the original location | Paths inside the portable folder follow it |
+-------------------+--------------------------------------------+--------------------------------------------+
| Updates           | Built-in version management                | Download a new ZIP and copy your data      |
+-------------------+--------------------------------------------+--------------------------------------------+

The ZIP leaves Windows file associations and startup settings alone.
The browser interface uses ``127.0.0.2`` with an automatically selected
port, so it can run alongside a standard installation on ``127.0.0.1``.
Use one portable profile per browser profile.

Fixes in both builds
--------------------

* **Startup.** The launcher opens the local interface as soon as the server
  reports its port. Reopening the app skips loading a second torrent engine.
* **Browser interface.** A loading screen offers a retry if the interface
  fails to open. The server avoids a Windows file transfer issue that could
  leave the page blank. It caches versioned assets and refreshes the page
  itself on each visit.
* **Time remaining.** When you select only part of a torrent, the estimate
  uses the bytes left in the files you selected.
* **Tracker replies.** The download manager processes each reply once and
  ignores late replies for removed downloads.

Move, update or roll back
-------------------------

**Before moving or unplugging a drive**, choose **Quit** in the tray and
wait for Tribler to exit. Move the entire folder. A file saved under
``Downloads`` follows the folder from one drive to another. Files saved
outside it still need to be available at their original paths.

**To update**, back up the entire closed folder, then extract the new ZIP
into a separate directory. Copy ``Data``, ``Downloads`` and any custom
download folders into it, keeping their relative locations. Start the new
copy and check your transfers. To roll back, quit and restore the original
backup, including its saved download state. Run only one copy of a profile
at a time.

**Keep your profile private.** The ``Data`` folder contains identity keys,
settings and saved transfers. Share the original ZIP only. Windows and
your browser may retain history or cache files outside the portable folder.

Require tunnels for transfers
-----------------------------

**Experimental 8.4.3-2 only.** This option is off by default.

1. Open **Settings → Anonymity** and select **Require tunnels for all downloads and seeding**.
2. Click **Save**, choose **Quit** in the tray and restart ``Tribler.exe``.
3. Above the download list, check for the message “Downloads and seeding require tunnels.”

Direct transfers stay saved on disk and are skipped at startup. To bring
them back, clear the checkbox, save and restart. Use local torrent files
or magnet links while this mode is active. It blocks HTTP and HTTPS
torrent imports.

The setting covers BitTorrent transfers. It cannot guarantee anonymity
for all network activity. Available relays can affect download speed.

Source and license
------------------

`Stable build guide <https://github.com/Nexusov/Tribler-Portable/blob/portable/build/portable/README.md>`_ ·
`Experimental build guide <https://github.com/Nexusov/Tribler-Portable/blob/portable-next/build/portable/README.md>`_ ·
`Windows builds and tests <https://github.com/Nexusov/Tribler-Portable/actions/workflows/portable.yml>`_

Tribler Portable is distributed under the
`GNU General Public License v3 <https://github.com/Nexusov/Tribler-Portable/blob/portable/LICENSE.txt>`_. Bundled components
retain their own license notices.
