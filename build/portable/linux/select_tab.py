"""Select the receiving browser tab using the Linux desktop's optional AT-SPI bindings."""
from __future__ import annotations

import os
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib

MAX_DEPTH = 16
TAB_ACTIONS = {"click", "activate", "select", "switch", "doDefault"}


def select_tab(tab: Atspi.Accessible) -> bool:
    """Gecko and Chromium may expose selection on the strip or an action on the tab."""
    parent = tab.get_parent()
    if parent and "Selection" in parent.get_interfaces():
        try:
            if parent.select_child(tab.get_index_in_parent()):
                return True
        except GLib.Error:
            pass

    if "Action" not in tab.get_interfaces():
        return False
    for index in range(tab.get_n_actions()):
        if tab.get_action_name(index) in TAB_ACTIONS:
            return tab.do_action(index)
    return False


def find_tab(node: Atspi.Accessible, marker: str, depth: int = 0) -> bool:
    """Stay in browser chrome and avoid walking page contents."""
    role = node.get_role()
    if role == Atspi.Role.FRAME:
        # Chromium populates the tab strip lazily after a native accessibility query.
        node.clear_cache()
        node.get_attributes()
    if role == Atspi.Role.PAGE_TAB:
        return marker in (node.get_name() or "") and select_tab(node)
    if depth >= MAX_DEPTH or role in (Atspi.Role.DOCUMENT_WEB, Atspi.Role.DOCUMENT_FRAME, Atspi.Role.EMBEDDED):
        return False

    for index in range(node.get_child_count()):
        try:
            child = node.get_child_at_index(index)
            if child and find_tab(child, marker, depth + 1):
                return True
        except GLib.Error:
            # Tabs and windows can disappear during the search.
            continue
    return False


def select_download_tab(marker: str) -> bool:
    desktop = Atspi.get_desktop(0)
    if not desktop:
        return False

    for index in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(index)
            if not app or (app.get_toolkit_name() or "").lower() not in {"chromium", "gecko"}:
                continue
            if find_tab(app, marker):
                return True
        except GLib.Error:
            continue
    return False


if __name__ == "__main__":
    Atspi.set_timeout(250, 500)
    title = "Tribler [" + os.environ["TRIBLER_TAB_MARKER"] + "]"
    for attempt in range(3):
        if attempt:
            time.sleep(0.15)
        if select_download_tab(title):
            raise SystemExit(0)
    raise SystemExit(1)
