# ADR 0014: A management path that does not depend on the mesh

Status: Accepted · 2026-12-12

## Context

The network being built was also the control channel. Changing a mesh key could cut the box off from the node it was changing, `thisnode.info` names whichever node the client is attached to, and the Pi 5 has one Ethernet port.

## Decision

The phone always talks to the box over the box's own Wi-Fi. The built-in Ethernet is the mesh link. A USB-Ethernet adapter in the kit is the service cable for flashing and recovering one router at a time. The spec records the cable flashing and recovery procedure for each supported router revision. The box records each router's MAC and board id over the cable and checks them before every change, with a blink-to-confirm question. R2 node changes use apply with a rollback timeout and are confirmed only after the box reaches the node again. A mesh-wide change (SSID or key) is one migration: commands go to the farthest node first and the wired node last, every rollback timeout covers the whole migration, and the box confirms only when it reaches every node on the new settings; otherwise all revert. After an interrupted migration, the box uses the wired node, always reachable over Ethernet, to reach the others and roll them back; a node it cannot reach goes to the service cable.

## Consequences

The reference topology (box, phone, service cable, 2 routers of the pilot revision) is a CI fixture: virtual nodes on every change, and a hardware bench, built by the middle of M0, at every gate from G1 on. Both run a mesh migration, complete and interrupted at each step.

See [SPEC.md](../SPEC.md).
