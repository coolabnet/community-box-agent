# ADR 0011: Models propose, policy authorizes, the executor checks again

Status: Accepted (pairing details are open decision 1) · 2026-12-12 · Supersedes [ADR 0009](0009-admin-identity.md), amends [ADR 0001](0001-deterministic-core.md)

## Context

v0.2 said both that the model only phrases and that it can pick a playbook. A "yes" was not bound to any operation, so a late Telegram reply could approve the wrong change. Pairing lacked expiry and replay protection.

## Decision

One authority chain: interaction adapter → conversation state machine → typed proposal → policy and approval service → privileged executor → device adapters, with the durable workflow beside the executor. Model output is untrusted. The executor runs as its own user, holds the keys, and checks the approval again before acting.

Each approval is single-use and bound to an immutable operation record (actor, target, inputs, risk class, state version). It expires by boot id and monotonic counter, not wall clock. Only one confirmation challenge is open on the box at a time. It names the operation, the channel and who may answer; a yes counts only as an answer to it, and the approval is consumed in one transaction. R2 and R2-H need a press of the box button; while a challenge is open, every press goes to it. Pairing: a button press makes the box show a one-time code on a screen and speak it when it has a speaker; with neither, the phone shows dots to press on the box button. The phone gets an HttpOnly session cookie. Telegram user ids are enrolled with a one-time code; anyone else is rejected, and a change started on Telegram needs a yes from a paired admin at the box. Admin recovery: three button presses, journaled.

## Consequences

Physical access to the box means admin rights; the community must accept that. A writer reply with a valid playbook id cannot start anything.

See [SPEC.md](../SPEC.md).
