# Turn-API conformance suite

Certifies the turn intake against the 11 delivery cases in SPEC.md:305-317 (duplicate, replay, late, two chats, identity, restart, stale reply, inline buttons, box message, voice note, photo); each test docstring cites its SPEC line.
Run: `python3 -m unittest discover -s contract -v` (Python 3.11+, stdlib only, no installs).
Rule (SPEC.md:303): Hermes and the native adapter must both pass this identical suite on their pinned versions before either is used.
A pass by the reference intake (`core/turn_intake.py`) is necessary but is NOT adapter certification: an adapter is certified only by running this same suite against itself.
Point the suite at another implementation with `TURN_API_SUBJECT="module:attr"` (default `core.turn_intake:TurnIntake`); CI runs that default as the reference job.
A pass certifies delivery semantics only: dedupe by event id (7 days), per-chat order, identity rejection, saved-before-reply, stable outbox reply ids, one open challenge.
It certifies nothing about model quality, STT accuracy, or Telegram itself — fakes stand in for clock, gateway, transcriber, and platform send.

Layout:
- `core/turn_intake.py` — reference intake (SQLite, one transaction per turn).
- `contract/test_delivery_cases.py` — the suite; add cases here, never fork per adapter.
- `.github/workflows/ci.yml` — runs this suite on Python 3.11 against the reference.
