"""Regression tests for the fixes carried by the portable package."""
import unittest
from unittest.mock import Mock

import libtorrent as lt

from tribler.core.libtorrent.download_manager.download_manager import DownloadManager
from tribler.core.libtorrent.download_manager.download_state import DownloadState


class DownloadTests(unittest.TestCase):
    def test_selected_file_eta(self) -> None:
        download = Mock()
        download.get_def.return_value.torrent_info.total_size.return_value = 10_000
        state = Mock(progress=0.25, total_wanted=400, total_wanted_done=100, download_rate=50)
        self.assertEqual(DownloadState(download, state, None).get_eta(), 6)

    def test_tracker_reply_delivered_once(self) -> None:
        download = Mock()
        download.config.get_hops.return_value = 0
        infohash = b"x" * 20
        manager = Mock(downloads={infohash: download})
        alert = Mock(spec=lt.tracker_reply_alert)
        alert.handle.info_hashes.return_value = lt.info_hash_t(lt.sha1_hash(infohash))
        DownloadManager.process_alert(manager, alert)
        download.process_alert.assert_called_once_with(alert, "tracker_reply_alert")

    def test_late_tracker_reply(self) -> None:
        alert = Mock(spec=lt.tracker_reply_alert)
        alert.handle.info_hashes.return_value = lt.info_hash_t(lt.sha1_hash(b"x" * 20))
        DownloadManager.process_alert(Mock(downloads={}), alert)
