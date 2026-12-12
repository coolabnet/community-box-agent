# ADR 0018: A versioned turn API; Hermes is an M0 experiment with a hard go/no-go

Status: Accepted (owner decision; Hermes go/no-go at gate G1) · 2026-12-12 · Supersedes [ADR 0002](0002-hermes-role.md)

## Context

Messaging needs delivery semantics that a model endpoint lacks: identity, event ids, dedupe, ordering, buttons and messages the box sends on its own.

## Decision

Every channel reaches the core through one versioned, authenticated turn API. Each turn carries the API version, gateway id, platform, chat id, user id, a unique event id, reply-to, and the user's content kept apart from gateway additions. The core dedupes by event id, keeps order per chat and ignores gateway history. A Telegram turn with missing, malformed or unenrolled identity is rejected, never treated as a visitor. Telegram admins are enrolled by user id with a one-time code. Voice notes go to the core's own speech-to-text.

In M0, Hermes must pass duplicate, replay, out-of-order, cross-chat, malformed-identity, restart, stale-reply, button, proactive-message, voice-note and photo cases on a pinned version, each with the expected outcome and save point the spec defines. If it fails any, Telegram uses a native long-poll adapter inside the core, built before M1, which must pass the identical suite before it is used. WhatsApp stays after the pilot.

## Consequences

Permissions depend on role and channel. On Telegram an enrolled admin can ask, check status and start a proposal; every change it starts needs a yes from a paired admin at the box, plus the box button for R2 and R2-H.

See [SPEC.md](../SPEC.md).
