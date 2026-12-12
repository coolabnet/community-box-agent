# ADR 0007: Plain Docker Compose as the service layer, installed as bundles

Status: Accepted · 2026-12-12 · Amended in v0.3

## Context

Community Box already has compose files and an applications catalog with capacity data. A healthy container is not a usable service: a fresh Kolibri has no content and needs first-user setup.

## Decision

Playbooks wrap community-box/services/* and applications.json as service bundles. A bundle holds pinned arm64 images, offline setup data, a content fixture, first-user setup, storage needs (minimum, install peak, rollback room), data ownership and an acceptance test: a community member opens real content on a phone. Images are preloaded into a local registry. community-box exports its capacity rules as a JSON decision table that the website and the agent both read.

## Consequences

The pilot ships one complete bundle (Kolibri with content). Other bundles come after the pilot, unless the frozen pilot profile is formally revised and retested, and each must pass the same test.

See [SPEC.md](../SPEC.md).
