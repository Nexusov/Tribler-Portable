from copy import deepcopy
from pathlib import Path

from tribler.tribler_config import TriblerConfigManager


class MockTriblerConfigManager(TriblerConfigManager):
    """
    A memory-based TriblerConfigManager.
    """

    def __init__(self, config_file: Path = Path("configuration.json")) -> None:
        super().__init__(config_file)
        # A test changing its hop count must not change subsequent sessions' defaults.
        self.configuration = deepcopy(self.configuration)

    def write(self) -> None:
        """
        Don't actually write to any file.
        """
