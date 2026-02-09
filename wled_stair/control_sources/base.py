from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class SourceUpdate:
    position_percent: Optional[float] = None
    known: bool = True
    message: str = ""
    status_level: str = "info"
    raw_value: Optional[str] = None
    numeric_value: Optional[float] = None
    deactivate_output: bool = False


class ControlSource:
    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def poll(self) -> Optional[SourceUpdate]:
        raise NotImplementedError
