from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class StatusUpdate:
    office: str
    state: str
    text: str
    queue: int


class StatusBus:
    """Local office publisher with registered recipients for status changes."""

    def __init__(self):
        self._subscribers: dict[str, dict[str, Callable[[StatusUpdate], None]]] = defaultdict(dict)

    def subscribe(self, office: str, recipient: str, handler: Callable[[StatusUpdate], None]) -> None:
        self._subscribers[office][recipient] = handler

    def publish(self, update: StatusUpdate) -> None:
        for handler in tuple(self._subscribers[update.office].values()):
            handler(update)
