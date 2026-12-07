# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Project rules (git protocol, reminder invariants, platform boundaries, verification steps) are imported below. macOS is the primary platform.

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

## Big picture

- `AppController` runs a 15s background loop: `calendar_service` (today-only, fed by `core/providers/`) → `reminder_engine.evaluate_meetings()` → `NotificationService` → `EventBus` (`REMINDER_TRIGGERED` / `TRIGGER_BANNER`) → menu bar / tray app → banner queue → banner window.
- Reminder state is a set of string keys in SQLite (`~/.flightdeck/flightdeck.db`), pruned after 24h. Keys starting `<uid>_` that don't match the event's current target time are deleted as stale revisions, so anything that must survive a reschedule needs another prefix (see `ignored:<id>:<date>`).
- Banner geometry, hit testing and painting exist twice and must be changed together: `ui/macos/banner/` (`banner_layout.py`, `banner_view.py`, `banner_hud_painter.py`, plus the separate `quiet_banner_view.py` used while busy) and `ui/linux/banner/qt_duck_banner.py`.
- On native Wayland the Qt banner runs in a separate helper process, so its in-memory state and `EventBus` publishes do not reach the main app.
- User-visible strings go through `t()` in `core/services/language_service.py` (English and Italian).

## Testing caveats

- Every test module must `import tests` before any `core`/`ui` import: it points `HOME` at a temp directory so the suite never touches the real `~/.flightdeck` (`test_isolation.py` enforces this).
- Presence detection looks at running processes (Teams, Zoom, …); patch `ArrivalService.is_active_video_call_running` in tests that expect "not arrived".
