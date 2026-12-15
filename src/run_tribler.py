from __future__ import annotations

import sys
import traceback
from asyncio import sleep
from typing import TYPE_CHECKING, overload

if TYPE_CHECKING:
    from typing import Literal, NoReturn

    from PIL import Image
    from pystray import Icon

    from tribler.core.session import Session


# ruff: noqa: PLC0415

@overload
def show_error(exc: Exception, shutdown: Literal[True] = True) -> NoReturn:
    ...


@overload
def show_error(exc: Exception, shutdown: Literal[False] = True) -> None:
    ...


def show_error(exc: Exception, shutdown: bool = True) -> NoReturn:
    """
    Create a native pop-up without any third party dependency.

    :param exc: the error to show to the user
    :param shutdown: whether to shut down after showing the error
    """
    title = f"A {exc.__class__.__name__} occurred"
    text = "\n\n".join([str(a) for a in exc.args])
    sep = "*" * 80

    print("\n".join([sep, title, sep, traceback.format_exc(), sep]), file=sys.stderr)  # noqa: T201, FLY002
    try:
        if sys.platform == "win32":
            import win32api

            win32api.MessageBox(0, text, title)
        elif sys.platform == "linux":
            import subprocess

            subprocess.Popen(["xmessage", "-center", text])  # noqa: S603, S607
        elif sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["/usr/bin/osascript", "-e", text])  # noqa: S603
        else:
            print(f"cannot create native pop-up for system {sys.platform}")  # noqa: T201
    except Exception as exception:
        # Use base Exception, because code above can raise many
        # non-obvious types of exceptions:
        # (SubprocessError, ImportError, win32api.error, FileNotFoundError)
        print(f"Error while showing a message box: {exception}")  # noqa: T201

    if shutdown:
        sys.exit(1)


try:
    import argparse
    import asyncio
    import encodings.idna  # noqa: F401 (https://github.com/pyinstaller/pyinstaller/issues/1113)
    import json
    import logging.config
    import os
    import socket
    import threading
    import typing
    import webbrowser
    from contextlib import suppress
    from pathlib import Path

    import tribler
    from tribler.tribler_config import VERSION_SUBDIR, TriblerConfigManager

except Exception as e:
    show_error(e, True)

logger = logging.getLogger(__name__)


class Arguments(typing.TypedDict):
    """
    The possible command-line arguments to the core process.
    """

    torrent: str
    log_level: str
    server: bool


def parse_args() -> Arguments:
    """
    Parse the command-line arguments.
    """
    parser = argparse.ArgumentParser(prog="Tribler", description="Run Tribler BitTorrent client")
    parser.add_argument("torrent", help="Torrent file to download", default="", nargs="?")
    parser.add_argument("--log-level", default="INFO" if VERSION_SUBDIR == "git" else "CRITICAL",
                        action="store", nargs="?", help="Set the log level. The default is 'CRITICAL'",
                        choices=["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"],
                        dest="log_level")
    parser.add_argument("-s", "--server", action="store_true",
                        help="Run headless as a server without graphical pystray interface")
    return vars(parser.parse_args())


def get_root_state_directory(requested_path: os.PathLike | None) -> Path:
    """
    Get the default application state directory.
    """
    root_state_dir = (Path(requested_path) if os.path.isabs(requested_path)
                      else (Path(os.environ.get("APPDATA", "~")) / ".Tribler").expanduser().absolute())
    root_state_dir.mkdir(parents=True, exist_ok=True)
    return root_state_dir


async def start_download(config: TriblerConfigManager, server_url: str, torrent_uri: str) -> None:
    """
    Start a download by calling the REST API.
    """
    from aiohttp import ClientSession

    always_ask = config.get("libtorrent/ask_download_settings")
    no_gui = True
    # Edge case for when the GUI is still starting, but we want to user to OK every download
    while always_ask and no_gui:
        async with ClientSession() as client, client.get(server_url + "/api/events/info",
                                                         headers={"X-Api-Key": config.get("api/key")}) as response:
            if response.status == 200:
                data_body = await response.content.read()
                if data_body != b"":
                    sessions_info = json.loads(data_body)
                    logger.info("Waiting for GUI to offload start of %s", torrent_uri)
                    if int(sessions_info.get("sessions", "0")) > 0:
                        no_gui = False
                        continue  # Skip the sleep
            else:
                logger.warning("Waiting for GUI connection")
        await sleep(0.5)

    async with ClientSession() as client, client.put(server_url + "/api/downloads",
                                                     headers={"X-Api-Key": config.get("api/key")},
                                                     json={"uri": torrent_uri, "cli": True}) as response:
        if response.status == 200:
            logger.info("Successfully started torrent %s", torrent_uri)
        else:
            logger.warning("Failed to start torrent %s: %s", torrent_uri, await response.text())


def init_config(parsed_args: Arguments, portable_root: Path | None = None) -> TriblerConfigManager:
    """
    Add environment variables to the configuration.
    """
    logging.basicConfig(level=parsed_args["log_level"], stream=sys.stdout)
    root_state_dir = (portable_root / "Data" if portable_root else
                      get_root_state_directory(os.environ.get("TSTATEDIR", "state_directory")))
    (root_state_dir / VERSION_SUBDIR).mkdir(exist_ok=True, parents=True)
    logger.info("Root state dir: %s", root_state_dir)
    config = TriblerConfigManager(root_state_dir / VERSION_SUBDIR / "configuration.json")
    if portable_root:
        from tribler.portable_paths import configure_portable_paths

        configure_portable_paths(config, portable_root)
        # A separate loopback host keeps the UI cookie independent of a normal installation.
        config.set("api/http_host", "127.0.0.2")
        config.set("api/http_enabled", True)
        config.set("api/https_enabled", False)
        config.set("api/http_port", 0)
        config.set("api/http_port_running", 0)
        config.set("api/https_port_running", 0)
        for interface in config.get("ipv8")["interfaces"]:
            interface["port"] = 0

    config.set("state_dir", str(root_state_dir))
    config.set("ipv8/working_directory", str(root_state_dir))
    new_key_paths = []
    for key_entry in config.get("ipv8/keys"):
        if "file" in key_entry:
            key_entry["file"] = str(root_state_dir / Path(key_entry["file"]).parts[-1])
        new_key_paths.append(key_entry)
    config.set("ipv8/keys", new_key_paths)

    if not portable_root and "CORE_API_PORT" in os.environ:
        config.set("api/http_port", int(os.environ.get("CORE_API_PORT")))
        config.write()

    if not portable_root and "CORE_API_KEY" in os.environ:
        config.set("api/key", os.environ.get("CORE_API_KEY"))
        config.write()

    if config.get("api/key") is None:
        config.set("api/key", os.urandom(16).hex())
        config.write()
    return config


def load_torrent_uri(parsed_args: Arguments) -> str | None:
    """
    Loads the torrent URI.
    """
    torrent_uri = parsed_args.get("torrent")
    if torrent_uri and os.path.exists(torrent_uri):
        if torrent_uri.lower().endswith(".torrent"):
            torrent_uri = Path(torrent_uri).absolute().as_uri()
        if torrent_uri.endswith(".magnet"):
            torrent_uri = Path(torrent_uri).read_text()
    return torrent_uri


async def mac_event_loop() -> None:
    """
    Consume Mac events on the asyncio main thread.

    WARNING: ``sendEvent_`` can block on some events. In particular, while the tray menu is open.
    """
    from AppKit import NSApp, NSEventMaskAny
    from Foundation import NSDate, NSDefaultRunLoopMode

    while True:
        event = NSApp().nextEventMatchingMask_untilDate_inMode_dequeue_(NSEventMaskAny, NSDate.now(),
                                                                        NSDefaultRunLoopMode, True)
        if event is None:
            await asyncio.sleep(0.5)
        else:
            NSApp().sendEvent_(event)
            await asyncio.sleep(0.01)


def open_webbrowser_tab(url: str) -> None:
    """
    Open a webbrowser tab with the given URL.
    """
    if sys.platform == "darwin":
        os.system(f"open {url}")  # noqa: S605
    else:
        webbrowser.open_new_tab(url)


def recolor_tray_icon(pil_icon: Image, rgb_code: str) -> Image:
    """
    Use the given RGB code to recolor the image.
    """
    from PIL import Image, ImageChops, ImageColor, ImageEnhance, ImageOps

    try:
        gray = ImageEnhance.Brightness(ImageOps.grayscale(pil_icon.convert("RGB"))).enhance(1.0625)
        colored = Image.new("RGB", (pil_icon.width, pil_icon.height), ImageColor.getrgb(rgb_code))
        recolored = ImageChops.multiply(gray.convert("RGB"), colored)

        isolated_hl = gray.point(lambda i: i if (i > 250) else 0)
        highlights = ImageEnhance.Brightness(isolated_hl).enhance(1.85).convert("RGB")
        nudge_hl = ImageEnhance.Brightness(isolated_hl).enhance(1.5).convert("RGB")

        rehighlighted = ImageEnhance.Brightness(
            ImageChops.add(
                ImageEnhance.Brightness(ImageChops.add(recolored, highlights)).enhance(2.0),
                nudge_hl
            )
        ).enhance(1.25)
        rehighlighted.putalpha(pil_icon.split()[-1])
        return rehighlighted
    except ValueError:
        logger.exception("Failed to recolor tray icon!")
        return pil_icon


def ui_url(config: TriblerConfigManager, port: int | None) -> str:
    """Return the browser URL with the API key confined to the fragment."""
    return f"http://{config.get('api/http_host')}:{port}/ui/#/downloads/all?key={config.get('api/key')}"


def spawn_tray_icon(session: Session, config: TriblerConfigManager, *, open_ui: bool) -> Icon:
    """
    Create the tray icon.
    """
    import pystray
    from PIL import Image

    # Remove w3m, if available, until it is fixed by CPython (https://github.com/Tribler/tribler/issues/8602)
    webbrowser.get()  # First, populate the initial ``_browsers`` and ``_tryorder``
    webbrowser._browsers.pop("w3m", None)  # noqa: SLF001
    with suppress(ValueError):
        webbrowser._tryorder.remove("w3m")  # noqa: SLF001

    image_path = tribler.get_webui_root() / "public" / "tribler.png"
    image = Image.open(image_path.resolve())
    custom_image_col = config.get("tray_icon_color")
    if custom_image_col:  # Not None or empty
        image = recolor_tray_icon(image, custom_image_col)
    url = ui_url(config, session.rest_manager.get_api_port())
    menu = (pystray.MenuItem("Open", lambda: open_webbrowser_tab(url)),
            pystray.MenuItem("Quit", session.shutdown_event.set))
    icon = pystray.Icon("Tribler", icon=image, title="Tribler", menu=menu)
    if open_ui:
        open_webbrowser_tab(url)
    if sys.platform == "darwin":
        icon.run_detached(None)
        asyncio.ensure_future(mac_event_loop())  # noqa: RUF006
    else:
        threading.Thread(target=icon.run).start()
    return icon


async def main(portable_root: Path | None = None, *, restarting: bool = False) -> bool:
    """
    The main script entry point.

    :returns: Whether we wish to restart the process.
    """
    listener = None
    try:
        parsed_args = parse_args()
        config = init_config(parsed_args, portable_root)
        torrent_uri = None if restarting else load_torrent_uri(parsed_args)
        headless = parsed_args["server"] or config.get("headless")
        prompt = bool(torrent_uri and config.get("libtorrent/ask_download_settings"))
        browser_only = portable_root is not None and sys.platform == "linux"
        open_ui = not headless and (browser_only or prompt or not config.get("start_minimized"))

        if portable_root and sys.platform == "win32" and not headless and not config.get("start_minimized"):
            from tribler.windows_firewall import offer

            offer(portable_root)

        if portable_root and open_ui:
            # The portable launcher holds the instance lock. Queue the first browser
            # connection on the actual API socket while the engine imports.
            listener = socket.create_server((config.get("api/http_host"), 0))
            open_webbrowser_tab(ui_url(config, listener.getsockname()[1]))

        from tribler.core.session import Session

        logger.info("Creating session. API port: %d.", config.get("api/http_port"))
        session = Session(config, portable_root=portable_root)

        server_url, initial_message = (None, None) if portable_root else await session.find_api_server()

        if server_url:
            logger.info("Core already running at %s", server_url)
            # Don't open a new tab if we're (a) only adding a torrent with a session open, or (b) running headless.
            if not headless and (not torrent_uri or (initial_message is not None
                                                     and json.loads(initial_message).get("sessions", "0") == "0")):
                open_webbrowser_tab(server_url + f"/ui/#/downloads/all?key={config.get('api/key')}")
            # Block this process until our download has been delivered.
            if torrent_uri:
                logger.info("Starting torrent using existing core")
                await start_download(config, server_url, torrent_uri)
            logger.info("Shutting down")
            return False

        await session.start(http_socket=listener)
    except BaseException as exc:
        if listener is not None:
            listener.close()
        if not isinstance(exc, Exception):
            raise
        show_error(exc, True)

    if portable_root:
        server_url = f"http://{config.get('api/http_host')}:{session.rest_manager.get_api_port()}"
        if open_ui and not session.events_endpoint.has_connection_to_gui():
            session.events_endpoint.downloads.browser_opening()
        if torrent_uri and prompt:
            session.events_endpoint.downloads.enqueue(torrent_uri)
            torrent_uri = None
        pending = portable_root / "Temp" / "starting"
        pending.write_text(str(session.rest_manager.get_api_port()), encoding="ascii")
        pending.replace(pending.with_name("ready"))
    else:
        server_url, _ = await session.find_api_server()
    if browser_only:
        import signal

        for signum in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(signum, session.shutdown_event.set)

    icon = None if headless or browser_only else spawn_tray_icon(session, config, open_ui=open_ui and not portable_root)

    if server_url and torrent_uri:
        # Don't block a "shutdown" event while waiting for a GUI that may never come.
        session.download_manager.register_task("Download on start", start_download, config, server_url, torrent_uri)

    await session.shutdown_event.wait()
    await session.shutdown()
    if icon:
        icon.stop()
    logger.info("Tribler shutdown completed, restarting? %r", session.restart_requested)

    return session.restart_requested


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    __restart = True
    while __restart:
        __restart = asyncio.run(main())
        if __restart:
            import gc
            gc.collect()
