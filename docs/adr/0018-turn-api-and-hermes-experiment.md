# ADR 0018: A versioned turn API; Hermes is an M0 experiment with a hard go/no-go

Status: Accepted (owner decision; Hermes go/no-go at gate G1) · 2026-12-12 · Supersedes [ADR 0002](0002-hermes-role.md)

## Context

Messaging needs delivery semantics that a model endpoint lacks: identity, event ids, dedupe, ordering, buttons and messages the box sends on its own.

## Decision

Every channel reaches the core through one versioned, authenticated turn API. The core, not the gateway, enforces identity and delivery order using a unique event id, a monotonically increasing per-chat order key and its own dialogue state. The [Turn-API contract](../SPEC.md#turn-api-contract) defines the delivery cases, expected outcomes and save points for both adapters.

The pinned Hermes version must meet the [Hermes go/no-go (M0)](../SPEC.md#hermes-go-no-go-m0). If any case fails, or the integration costs more than the native adapter, Telegram uses a native long-poll adapter inside the core. Both adapters face the same acceptance suite. WhatsApp stays after the pilot.

## Consequences

Permissions depend on role and channel. On Telegram an enrolled admin can ask, check status and start a proposal; every change it starts needs a yes from a paired admin at the box, plus the box button for R2 and R2-H.

See [SPEC.md](../SPEC.md).
