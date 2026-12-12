# ADR 0002: Hermes is the messaging gateway; its agent loop is optional and restricted

Status: Superseded by [ADR 0018](0018-turn-api-and-hermes-experiment.md) · 2026-12-12

## Context

Hermes gives Telegram (and later WhatsApp) with voice notes, but its agent loop would allow free tool use, and a model endpoint does not receive the sender's identity.

## Decision (v0.2, superseded)

Hermes ran as the messaging gateway on every tier and called the core as an OpenAI-compatible model, with a plugin adding the sender id. An optional Hermes loop on T2 could plan with playbook and read-only tools.

## Why it was superseded

A model endpoint has no event ids, dedupe, ordering, buttons or messages the box sends on its own, so one inference call is not one delivered message. The T2 loop contradicted ADR 0001. v0.3 keeps Hermes only as an M0 experiment against a versioned turn API, with a hard go/no-go, and drops the T2 loop from the pilot.

See [SPEC.md](../SPEC.md).
