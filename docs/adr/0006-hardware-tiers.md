# ADR 0006: Pi 5 4GB is the floor; the pilot buys 8GB

Status: Superseded by [ADR 0017](0017-field-profile.md) · 2026-12-12

## Context

The T0 memory budget is about 3.7 GB with the assistant using about 2.25 GB, leaving about 1 GB for services.

## Decision (v0.2, superseded)

Tier profiles chose models, context and residency. The proposed test and field profiles differed.

## Why it was superseded

The gates would have tested a configuration the field would not run. The owner decided on 2026-12-12 (open decision 9) that the Pi 5 8GB with the T1 profile is the field configuration and the gate target, and that 4GB is a lab-only floor test.

See [SPEC.md](../SPEC.md).
