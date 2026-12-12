# ADR 0008: Flashable images plus a USB kit

Status: Accepted · 2026-12-12 · Amended in v0.3

## Context

Communities may have no internet at setup time, and power cuts are frequent.

## Decision

A reproducible arm64 Debian image (pi-gen) with A/B root slots and a separate data partition (ADR 0012), plus a USB kit with the field-profile models, the language pack, the service bundle, router firmware, photo guides and the recovery procedure, built on edge-llm-autoinstall's prepare-usb and manifest tooling. Updates are signed, confirmed by an admin, written to the inactive slot, and keep the previous slot for rollback. amd64 images come after the pilot.

## Consequences

Image builds, checksums and power-cut tests run in CI and on the hardware bench.

See [SPEC.md](../SPEC.md).
