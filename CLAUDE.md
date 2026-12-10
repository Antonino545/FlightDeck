# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Project rules (git protocol, reminder invariants, platform boundaries, verification steps) are imported below. macOS is the primary platform; Linux (PyQt6) must keep feature parity with it.

@AGENTS.md
@.agents/rules/flightdeck_workflow.md

## Commands (macOS)

```bash
/opt/miniconda3/bin/python3 -m unittest discover -s tests -v                             # all tests
/opt/miniconda3/bin/python3 -m unittest discover -s tests -p test_reminder_engine.py     # one file
/opt/miniconda3/bin/python3 -m unittest discover -s tests -k test_reminder_stage_evaluation  # one test
/opt/miniconda3/bin/ruff check .                                                          # lint (line length 150)
/opt/miniconda3/bin/python3 main.py --test                                                # show a test banner
/opt/miniconda3/bin/python3 main.py --check                                               # health/arrival diagnostics
/opt/miniconda3/bin/python3 build_macos_app.py                                            # build FlightDeck.app
```

## Commands (Linux)

```bash
python3 -m unittest discover -s tests -v                      # all tests (Qt tests run headless via QT_QPA_PLATFORM=offscreen)
python3 -m unittest tests.test_linux_banner_parity -v         # one module
python3 -m ruff check .                                       # lint; ruff is a dev dependency in pyproject.toml, not installed by default
python3 main.py --test                                        # show a test banner
bash scripts/build_ubuntu_deb.sh                              # build the .deb (scripts/build_flatpak.sh for Flatpak)
```

## Big picture

- `AppController` runs a 15s background loop: `calendar_service` (today-only, fed by `core/providers/`) → `reminder_engine.evaluate_meetings()` → `NotificationService` → `EventBus` (`REMINDER_TRIGGERED` / `TRIGGER_BANNER`) → menu bar / tray app → banner queue → banner window.
- Reminder state is a set of string keys in SQLite (`~/.flightdeck/flightdeck.db`), pruned after 24h. Keys starting `<uid>_` that don't match the event's current target time are deleted as stale revisions, so anything that must survive a reschedule needs another prefix (see `ignored:<id>:<date>`).
- Every UI feature exists twice and must be changed together. Banner twins: `banner_layout.py` + `banner_view.py` + `banner_hud_painter.py` ↔ `qt_duck_banner.py`; `quiet_banner_view.py` (compact card shown while busy, `is_quiet_reminder`) ↔ `qt_quiet_banner.py`; `update_banner_view.py` ↔ `qt_update_banner.py`. Dashboard tabs and settings cards mirror each other file-for-file under `ui/macos/dashboard_tabs/` and `ui/linux/dashboard_tabs/`.
- Both platforms show one banner at a time through `ui/common/banner_queue.py` (macOS: `banner_controller._run_banner`; Linux: `qt_banner.show_qt_banner`). Every Qt banner window must call `qt_banner.release_banner(self)` when it closes, or the queue stalls. Ignore/"I'm Here" actions call `banner_queue.discard(uid)`.
- On native Wayland the Qt banner runs in a separate helper process (`qt_banner_helper.py`), so its in-memory state and `EventBus` publishes do not reach the main app; the main process holds the queue and polls the helper to know when it has exited. Anything a helper banner must do in the main app (e.g. installing an update) goes through `ui/linux/banner/helper_bridge.py`: the helper writes a `FLIGHTDECK_ACTION {json}` line to stdout and the main app's reader thread performs it (and reaps the helper).
- Only one app instance runs per user: `main.py` takes an OS file lock on `~/.flightdeck/flightdeck.lock` (`core/instance_lock.py`) before launching the UI, and a second copy exits. `--test` and `--check` skip the lock. The updater's relaunch relies on the old process exiting first.
- User-visible strings go through `t()` in `core/services/language_service.py` (English and Italian).

## Testing caveats

- Every test module must `import tests` before any `core`/`ui` import: it points `HOME` at a temp directory so the suite never touches the real `~/.flightdeck` (`test_isolation.py` enforces this).
- Presence detection looks at running processes (Teams, Zoom, …); patch `ArrivalService.is_active_video_call_running` in tests that expect "not arrived".
