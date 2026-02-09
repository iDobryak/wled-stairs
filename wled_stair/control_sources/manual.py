from __future__ import annotations

from typing import Optional

from .base import ControlSource, SourceUpdate

SOURCE_ID = "manual"
SOURCE_LABEL = "Manual"
DEFAULT_CONFIG = {}


class ManualSource(ControlSource):
    def start(self) -> None:
        return

    def stop(self) -> None:
        return

    def poll(self) -> Optional[SourceUpdate]:
        return None
