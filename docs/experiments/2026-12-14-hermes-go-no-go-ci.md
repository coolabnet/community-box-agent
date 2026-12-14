# Hermes go/no-go, first CI result (2026-12-14)

Issue #3 · SPEC.md "Hermes go/no-go (M0)" · ADR 0018 · plan item C1

**Label: `ci-runner`.** This was run against a fake Telegram Bot API on a cloud
container. It is evidence for G1, not a device measurement and not the G1
decision itself.

## Setup

- Suite: `contract/test_telegram_gateway.py`, 16 tests, one or more per
  Turn-API contract case. It replays each case as Bot API traffic (updates in
  through `getUpdates`, replies out through `sendMessage` / `sendPhoto`) against
  `adapters/telegram/fake_bot_api.py`, with the reference core
  (`core/turn_intake.py`) behind the gateway.
- Native adapter: `adapters/telegram/native_adapter.py` (about 380 lines, stdlib).
- Hermes: the real Telegram adapter from `NousResearch/hermes-agent` at
  `02f83f432d6f473202b2d3d2db0368d3cee2b46c` (the commit local-hermes' VM test
  pins), Python 3.14, python-telegram-bot 22.8, pointed at the fake server
  through its documented `platforms.telegram.extra.base_url`. The bridge
  (`adapters/telegram/hermes_bridge.py`) uses only Hermes' public adapter
  surface: `set_message_handler`, `connect`, `send`, `send_image_file`,
  `disconnect`. It does not patch Hermes.
- Rerun: `python3 contract/telegram_go_no_go.py --gateway native|hermes`.

## Result

| Case | Native | Hermes @ 02f83f43 | Why Hermes fails |
| --- | --- | --- | --- |
| Duplicate delivery | ✅ | ✅ | |
| Replay | ✅ | ❌ | Within 7 days it is dropped (pass). After 7 days Hermes drops the copy itself on its own update receipts, so the core never sees it and nothing is journaled as late. Low risk: the turn never runs twice. |
| Out-of-order or late message | ✅ | ❌ | Hermes' text batching merged the two updates into one event ("newer\nolder") under one update id, so the late message ran inside the newer turn. |
| Two chats at once | ✅ | ❌ | Same batching: two quick messages in one chat became one turn, so that chat got 1 reply instead of 2. The two chats did stay apart. |
| Missing, malformed or unenrolled identity | ✅ | ✅ | The core rejects both. Note that Hermes fills a message with no `from` with the `sender_chat` id instead of leaving it empty. |
| Gateway restart mid-turn | ✅ | ❌ | Hermes confirms the update before the core has saved the turn. A crash in that window loses the turn: it is never re-delivered. Restart after save and lost acks pass. |
| Stale reply | ✅ | ❌ | Button presses never reach the core. Hermes routes callback data only to its own prefixes (`ea:`, `cl:`, `sc:`, pickers) and drops the rest as "unhandled callback query". |
| Inline buttons | ✅ | ❌ | `send()` has no generic inline keyboard, so the core's buttons and operation ids can't be sent. |
| A message the box sends on its own | ✅ | ✅ | Hermes retries inside `send()`; the outcome is the same. |
| Voice note | ✅ | ✅ | Hermes downloads the audio and hands its path over; the core's STT gets the bytes. |
| Photo | ✅ | ❌ | Hermes downloads and caches every incoming photo in its home directory, so the box keeps a person's photo. Outgoing photo steps lose their buttons (see Inline buttons). |

Native: 11/11 cases, go. Hermes at the pinned commit: 4/11 cases, no-go.

## What it would take for Hermes to pass

Each fix needs a change inside Hermes' Telegram adapter, not configuration:
a way to turn batching off (its delay has a floor of 0.08 s), confirming
updates only after the handler returns, a generic callback route and inline
keyboard in `send()`, and an option not to fetch photos. SPEC.md:412 also
fails Hermes when "the work costs more than the native adapter", and the
native adapter here is about 380 lines with no dependencies, including its failure handling.

The G1 call is the owner's. This file records the CI evidence only.
