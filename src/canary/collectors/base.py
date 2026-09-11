from typing import AsyncIterator, Protocol

from ..schemas import CollectionEvent
from .clock import CollectionClock


class Collector(Protocol):
    clock: CollectionClock

    def events(self) -> AsyncIterator[CollectionEvent]: ...
    async def stop(self) -> None: ...
