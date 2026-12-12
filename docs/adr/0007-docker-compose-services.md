# ADR 0007: Plain Docker Compose as the service layer

Status: Accepted · 2026-12-12

## Context

Community Box already has compose files and an applications catalog with capacity data.

## Decision

Playbooks wrap community-box/services/* and applications.json. Pilot images are preloaded into a local registry so installs work offline. Capacity rules are ported to Python and tested against community-box fixtures.

## Consequences

Kiwix needs a new compose file and a small ZIM selection (M2).

See [SPEC.md](../SPEC.md).
