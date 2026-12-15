"""Portable entry point for the frozen cx_Freeze application."""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

if sys.platform == "win32":
    import win32api

START_TIMEOUT = 60
POLL_INTERVAL = 0.1


async def forward_prompt(url: str, key: str, uri: str, *, can_open: bool) -> bool:
    """Let the running core try existing tabs before asking the OS for a new one."""
    from aiohttp import ClientSession

    async with ClientSession() as client, client.post(
        url + "/api/events/downloads", headers={"X-Api-Key": key}, json={"uri": uri, "can_open": can_open}
    ) as response:
        response.raise_for_status()
        return (await response.json())["open_tab"]


def forward(root: Path, ready: Path) -> None:
    """Open the existing session without importing the torrent engine for a plain launch."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if ready.is_file():
            break
        time.sleep(POLL_INTERVAL)
    else:
        raise TimeoutError("Tribler Portable is still starting or shutting down. Try again shortly.")

    from tribler.tribler_config import VERSION_SUBDIR, TriblerConfigManager

    config = TriblerConfigManager(root / "Data" / VERSION_SUBDIR / "configuration.json")
    port = config.get("api/http_port_running")
    if ready.read_text(encoding="ascii") != str(port):
        raise RuntimeError("The portable session is restarting. Try again shortly.")

    url = f"http://127.0.0.2:{port}"
    if len(sys.argv) == 1:
        if not config.get("headless"):
            webbrowser.open_new_tab(url + f"/ui/#/downloads/all?key={config.get('api/key')}")
        return

    from tribler.run import load_torrent_uri, parse_args, start_download

    args = parse_args()
    uri = load_torrent_uri(args)
    if uri and not config.get("libtorrent/ask_download_settings"):
        asyncio.run(asyncio.wait_for(start_download(config, url, uri), timeout=START_TIMEOUT))
        return

    open_tab = not args["server"] and not config.get("headless")
    if uri:
        prompt = forward_prompt(url, config.get("api/key"), uri, can_open=open_tab)
        open_tab = asyncio.run(asyncio.wait_for(prompt, timeout=START_TIMEOUT)) and open_tab
    if open_tab:
        webbrowser.open_new_tab(url + f"/ui/#/downloads/all?key={config.get('api/key')}")


def launch() -> None:
    from tribler.portable_lock import instance_lock

    root = Path(sys.executable).resolve().parent
    if sys.argv[1:2] == ["--finish-portable-update"]:
        from tribler.core.portable_install import finish

        finish(root, server="--server" in sys.argv)
        return

    if not (root / "portable.ini").is_file():
        raise FileNotFoundError("Extract the entire Tribler Portable archive before starting the application.")

    if sys.platform == "linux" and sys.argv[1:2] == ["--maintenance"]:
        from maintenance import main as maintain

        raise SystemExit(maintain(root, sys.argv[2:]))

    temp = root / "Temp"
    temp.mkdir(exist_ok=True)
    tempfile.tempdir = str(temp)
    for variable in ("TEMP", "TMP", "TMPDIR"):
        os.environ[variable] = str(temp)

    ready = temp / "ready"
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    with instance_lock(temp) as acquired:
        if not acquired:
            forward(root, ready)
            return

        ready.unlink(missing_ok=True)
        from tribler.run import main

        restart = False
        while True:
            try:
                if not asyncio.run(main(root, restarting=restart)):
                    return
                restart = True
            finally:
                ready.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        launch()
    except Exception as error:
        if sys.platform != "win32":
            raise
        win32api.MessageBox(0, str(error), "Tribler Portable")
        sys.exit(1)
