"""
Single-instance guard: only one FlightDeck app may run per user.

Holds an exclusive OS file lock on ~/.flightdeck/flightdeck.lock for the life of
the process. The kernel releases it when the process exits (even via os._exit or
a crash), so the updater's relaunch, which waits for the old PID to end, always
gets the lock.
"""
from __future__ import annotations

import logging
import os
import sys
from typing import IO, Optional

logger = logging.getLogger("FlightDeck.InstanceLock")

_held_lock: Optional[IO] = None


def default_lock_path() -> str:
    from core.services.config_service import CONFIG_DIR
    return os.path.join(CONFIG_DIR, "flightdeck.lock")


def _try_lock(handle: IO) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def acquire_instance_lock(path: Optional[str] = None) -> bool:
    """Returns True if this process is now the only FlightDeck instance, False if another one holds the lock."""
    global _held_lock
    if _held_lock is not None:
        return True
    path = path or default_lock_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handle = open(path, "a+")
    except OSError as e:
        # Never block startup because the lock file itself is unusable.
        logger.warning("Single-instance lock unavailable (%s); continuing without it.", e)
        return True
    if not _try_lock(handle):
        handle.close()
        return False
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    _held_lock = handle
    return True


def release_instance_lock() -> None:
    """Releases the lock early (tests); normally the OS releases it at exit."""
    global _held_lock
    if _held_lock is not None:
        try:
            _held_lock.close()
        finally:
            _held_lock = None
