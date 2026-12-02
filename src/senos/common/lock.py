"""Run something once per desktop session."""

from __future__ import annotations

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def single_instance(path: Path) -> Iterator[bool]:
    """Yield True to the first holder of ``path`` and False to any other.

    The lock belongs to the open file, so it goes away with the process.
    """
    with path.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
