"""The one slot every heavy child process takes (contract 0235).

Render gives the app 512 MB, and the web process alone is about 230 MB. A heavy job (the Markets rebuild, the Markets price
download, the Sectors & Themes update chain) runs as child processes of 200 MB or more, so two at once would overflow.
`heavy_slot` is one module-level lock: whoever holds it runs, and the others wait. Never nest it: no heavy job calls another
while holding it (a price download asks for a rebuild only after it has finished and let go).

In-process, like the rest of the job state here: it assumes a single web process (WEB_CONCURRENCY=1).
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

_SLOT = threading.Lock()
_HOLDER_LOCK = threading.Lock()
_holder: str | None = None


class HeavyBusy(Exception):
    """The slot stayed taken for the whole timeout."""


@contextmanager
def heavy_slot(name: str, timeout_s: float | None = None) -> Iterator[None]:
    """One heavy child process app-wide. Blocks until the slot is free, or raises HeavyBusy after `timeout_s` seconds."""
    global _holder
    if not _SLOT.acquire(timeout=-1 if timeout_s is None else timeout_s):
        raise HeavyBusy(f"{holder()} holds the heavy-job slot")
    with _HOLDER_LOCK:
        _holder = name
    try:
        yield
    finally:
        with _HOLDER_LOCK:
            _holder = None
        _SLOT.release()


def holder() -> str | None:
    """The name holding the slot, for status."""
    with _HOLDER_LOCK:
        return _holder
