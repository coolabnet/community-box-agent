# ADR 0009: Admin identity: pairing at the box plus a Telegram allowlist

Status: Superseded by [ADR 0011](0011-authority-chain.md) · 2026-12-12

## Context

A messaging allowlist needs internet, but the box must work offline.

## Decision (v0.2, superseded)

The proposal relied on browser device keys and a Telegram allowlist.

## Why it was superseded

Pairing needed single-use proof of presence. A browser key needs HTTPS, which fails offline. Telegram bots never see phone numbers. There was no recovery path and no proof of presence for R2. ADR 0011 replaces this with a button press plus a rotating one-time code, an HttpOnly session cookie, enrolment of Telegram user ids by one-time code, and button-based admin recovery.

See [SPEC.md](../SPEC.md).
