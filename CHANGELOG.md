# Tribler Portable

## [1.2.2](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.2.2)

* Start magnet links before the file list arrives and follow the search in Downloads
* Fetch file lists automatically in direct mode and keep the IP warning visible
* Fix magnet downloads that could disappear, stay in upload mode or stop after fetching metadata

## [1.2.1](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.2.1)

* Show the IP warning below the anonymity checkbox. Wait for an explicit request before fetching a magnet file list directly
* Try to select the browser tab that received a magnet link or torrent file on Windows and Linux
* Fix download actions, transfer labels and missing translations across all seven languages

## [1.2.0](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.2.0)

* Move one or more downloads now or after completion. Change or cancel a scheduled move from the context menu
* Remember a folder independently of automatic moves. Show the download dialog by default for new profiles
* Account for other downloads and pending moves when checking disk space
* Show move destinations, errors, retry times and the last successful move in Downloads
* Retry failed scheduled moves every 30 seconds and update the file location only after a successful move

## [1.1.6](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.6)

* Send magnet links and torrent files to the most recently active responsive tab. Queue requests and mark the tab when the browser blocks focus
* Ask before a direct magnet lookup. Cancel stale lookups when the route changes and retry timeouts once on the selected route
* Show peer and tunnel status when metadata is unavailable
* Prioritize fresh exit node candidates and allow one tracker-assisted magnet lookup during DHT startup

## [1.1.5](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.5)

* Fix editing and resetting bandwidth limits on the schedule chart
* Stop FFmpeg when you switch files or close the video player
* Update the web interface libraries, including Video.js 10, and build with Vite 8 and TypeScript 7

## [1.1.4](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.4)

* Update Axios, React Router, js-cookie, i18next and the video player's XML parser
* Update the web build tools and remove unused dependencies

## [1.1.3](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.3)

* Check for updates at startup and install verified releases in the same folder after confirmation
* Retry failed GitHub connections through optional Tor. Remove or restore it in **Settings → Anonymity**
* Save valid settings automatically. Add release links to **Versions** and project details to **About**
* Clear stale transfer state when changing anonymity levels and keep searching for exits when transfers stall
* Fix HTTP tracker requests after UDP traffic on the same tunnel and retry stalled uTP transfers sooner

## [1.1.2](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.2)

* Set up, check or remove optional Windows Firewall rules for the current executable
* Keep the Windows app at the same path during future updates and save a rollback copy
* Restore the original Tribler header, tab title and favicon. The header no longer overlaps **Add torrent**

## [1.1.1](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.1.1)

* Run Tribler Portable on Linux x86_64 with a bundled Python runtime, updates and backups
* Search for exits in parallel at startup. Recheck recent contacts and build routes when an exit responds
* Show the exit count and distinguish finding exits from building a tunnel. Fix Russian translations

Tunneled downloads wait for a usable exit. They never switch to a direct connection

## [1.0.2](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.0.2)

* Retry stalled uTP transfers with a smaller receive window when a peer reconnects after packet loss
* Replace expired tunnels sooner and keep searching for another exit when no peers connect
* Discard old exit addresses and reconnect peers only through routes with the requested hop count

## [1.0.1](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.0.1)

* Open the browser earlier and load Python modules from fewer files
* Keep searching for a BitTorrent exit when the peer list fills up with relays
* Preserve the selected exit and its HTTP support on multi-hop routes
* Request uncompressed tracker replies and retry failed announces when a tunnel becomes available
* Show **Waiting for tunnel** until the requested route is ready

## [1.0.0](https://github.com/Nexusov/Tribler-Portable/releases/tag/v1.0.0)

* Start independent versioning on the Tribler 8.4.3 base
* Add verified updates, backups, restore, installed profile import and temporary file cleanup
* Load the player, charts and settings on demand. Pause periodic UI requests in background tabs
* Add per-file priorities, renaming, disk space warnings and optional FFmpeg playback
* Preserve priorities after playback and write settings and transfer checkpoints atomically
* Add IPv6 listening for direct transfers and confirm direct downloads
* Promote libtorrent 2.1.3, Rust tunnels 0.1.76 and optional tunnel enforcement to stable

## [8.4.3 portable 2](https://github.com/Nexusov/Tribler-Portable/releases/tag/v8.4.3-portable.2)

Preview of the updated network libraries and optional tunnel enforcement

## [8.4.3 portable 1](https://github.com/Nexusov/Tribler-Portable/releases/tag/v8.4.3-portable.1)

First portable Windows build with a separate profile, movable downloads and startup fixes
