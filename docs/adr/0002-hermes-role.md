# ADR 0002: Hermes is the messaging gateway; its agent loop is optional and restricted

Status: Accepted · 2026-12-12

## Context

Hermes gives Telegram (and later WhatsApp) with voice notes, but its agent loop would allow free tool use, and a model endpoint does not receive the sender's identity.

## Decision

Hermes runs as the messaging gateway on every tier and calls the agent core as an OpenAI-compatible model. The core never returns tool calls, so each message is one hop. A small Hermes plugin adds platform and user id to each turn. Hermes memory is off. On T2 only, an optional Hermes loop may be used for open-ended planning with playbook and read-only tools, no terminal toolset, and its answers pass the grounding checker. The Hermes version is pinned.

## Consequences

Same rules on every channel. M0 must prove the identity plugin on the pinned version; CI keeps testing it.

See [SPEC.md](../SPEC.md).
