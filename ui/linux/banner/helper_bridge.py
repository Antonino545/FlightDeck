"""
One-way channel from the Wayland banner helper process back to the main app.

On native Wayland the Qt banners run in a separate XCB process
(qt_banner_helper.py), so anything they do in-process (EventBus publishes,
updater calls) stays in that short-lived process. Actions that must happen in
the main app are written by the helper to its stdout as one prefixed JSON line;
the main app reads the helper's stdout on a thread and performs them.

The reader thread also waits on the helper once its stdout closes, so a
finished helper never lingers as a zombie process.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from typing import Any, Dict, Optional

logger = logging.getLogger("FlightDeck.BannerBridge")

ACTION_PREFIX = "FLIGHTDECK_ACTION "
INSTALL_UPDATE = "install_update"


def in_helper_process() -> bool:
    return os.environ.get("FLIGHTDECK_BANNER_HELPER") == "1"


def forward_to_main(action: str, **data: Any) -> bool:
    """In the helper process: asks the main app to perform `action`. Returns False outside the helper."""
    if not in_helper_process():
        return False
    try:
        stream = sys.__stdout__
        stream.write(ACTION_PREFIX + json.dumps({"action": action, **data}) + "\n")
        stream.flush()
        return True
    except Exception as e:
        logger.error("Could not forward %s to the main app: %s", action, e)
        return False


def parse_action_line(line: str) -> Optional[Dict[str, Any]]:
    """Returns the action message in a helper output line, or None for any other output."""
    line = line.strip()
    if not line.startswith(ACTION_PREFIX):
        return None
    try:
        msg = json.loads(line[len(ACTION_PREFIX):])
    except ValueError:
        return None
    return msg if isinstance(msg, dict) and isinstance(msg.get("action"), str) else None


def handle_action(msg: Dict[str, Any]) -> None:
    """In the main app: performs an action sent by the helper."""
    action = msg.get("action")
    if action == INSTALL_UPDATE:
        logger.info("Update install requested from the banner; installing in the main app.")
        from core.services.updater_service import updater_service
        updater_service.download_and_install_update(background=True)
    else:
        logger.warning("Ignoring unknown banner helper action: %r", action)


def _read_helper_output(proc) -> None:
    try:
        for raw in proc.stdout:
            text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
            msg = parse_action_line(text)
            if msg:
                try:
                    handle_action(msg)
                except Exception:
                    logger.exception("Banner helper action %r failed.", msg.get("action"))
    except Exception:
        logger.debug("Stopped reading banner helper output.", exc_info=True)
    finally:
        try:
            proc.wait()  # reap: never leave a finished helper as a zombie
        except Exception:
            pass


def watch_helper(proc) -> threading.Thread:
    """In the main app: starts reading the helper's stdout for actions."""
    thread = threading.Thread(target=_read_helper_output, args=(proc,), name="BannerHelperBridge", daemon=True)
    thread.start()
    return thread
