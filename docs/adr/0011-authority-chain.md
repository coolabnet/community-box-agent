# ADR 0011: Models propose, policy authorizes, the executor checks again

Status: Accepted (pairing details are open decision 1) · 2026-12-12 · Supersedes [ADR 0009](0009-admin-identity.md), amends [ADR 0001](0001-deterministic-core.md)

## Context

v0.2 said both that the model only phrases and that it can pick a playbook. A "yes" was not bound to any operation, so a late Telegram reply could approve the wrong change. Pairing lacked expiry and replay protection.

## Decision

One authority chain: interaction adapter → conversation state machine → typed proposal → policy and approval service → privileged executor → device adapters, with the durable workflow beside the executor. Model output is untrusted. The executor runs as its own user, holds the keys, and checks the approval again before acting.

Approvals expire, are single-use and bind one actor to one immutable operation. R2 and R2-H also require physical presence. Telegram can propose a change, but only a paired admin at the box can approve it. See [Playbooks and the safety model](../SPEC.md#playbooks-and-the-safety-model) for the approval and button rules.

Pairing requires physical access, not audio or a display. [Open decision 1](../SPEC.md#open-decisions) allows dot-count pairing whenever the code cannot be seen or heard, including buttons-only operation. See [Interfaces, voice and identity](../SPEC.md#interfaces-voice-and-identity) for sessions and channel permissions.

## Consequences

Physical access to the box means admin rights; the community must accept that. A writer reply with a valid playbook id cannot start anything.

See [SPEC.md](../SPEC.md).
