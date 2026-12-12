# ADR 0008: Flashable images plus a USB kit

Status: Accepted · 2026-12-12

## Context

Communities may have no internet at setup time.

## Decision

Reproducible arm64 (pi-gen) and amd64 (mkosi or live-build) Debian images, plus a USB kit with all tiers, language packs, firmware and photo guides, built on edge-llm-autoinstall's prepare-usb and manifest tooling. Updates are signed, confirmed by an admin, and keep the previous version for rollback.

## Consequences

Image builds and checksums run in CI.

See [SPEC.md](../SPEC.md).
