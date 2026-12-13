# ADR 0014: A management path that does not depend on the mesh

Status: Accepted · 2026-12-12

## Context

The network being built was also the control channel. Changing a mesh key could cut the box off from the node it was changing, `thisnode.info` names whichever node the client is attached to, and the Pi 5 has one Ethernet port.

## Decision

The phone always talks to the box over the box's own Wi-Fi, so the management path never depends on a mesh setting. The built-in Ethernet is the mesh link. A USB-Ethernet adapter in the kit is the service cable for flashing and recovering one router at a time. Before every change, the box verifies which router it is talking to: the MAC and board id recorded over the cable, checked again, plus a blink-to-confirm question. R2 node changes revert on their own unless the box reaches the node again on the new settings. A mesh-wide change (SSID or key) is one migration over every node: the box confirms it only when it reaches every node on the new settings; otherwise all revert.

The ordered procedure (migration order, rollback windows, confirmation and recovery through the wired node after an interruption) and the cable flashing and recovery procedure for each supported router revision are specified once, in [SPEC: Physical topology](../SPEC.md#physical-topology).

## Consequences

The reference topology is a test fixture, in CI and on a hardware bench at every gate from G1 on. Its contents and the runs it must pass are specified in [SPEC: Physical topology](../SPEC.md#physical-topology).

See [SPEC.md](../SPEC.md).
