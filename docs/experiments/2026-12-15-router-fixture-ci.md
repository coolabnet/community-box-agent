# Virtual router fixture, first result (2026-12-15)

Issues #5 and #8 · ADR 0014 · plan item C3 · tool: `tools/routerlab/`

**Label: `ci-runner`.** Two OpenWrt 25.12.6 x86-64 guests (squashfs +
overlay, the layout real routers use) under QEMU TCG, no KVM, on a cloud
container. Rollback window 60 s for one node change, 150 s for a whole
migration. One full run took 28 minutes. The mesh link's subnet stands in
for the mesh SSID/key, because a wired x86 guest has no radio and
LibreMesh's own calls wait on the pinned revision (#8).

The box reaches nodes over SSH and changes them through rpcd over ubus:
`session create` + `grant`, `uci set`, `uci apply {rollback: true,
timeout}`, then `uci confirm` from the same session once it reaches the node
on the new settings. `confirm` from any other session is refused
(Permission denied), so only the run that made a change can keep it.

| Scenario | Result | What happened |
| --- | --- | --- |
| identity_check | pass | MAC + board id recorded over the cable matched over the mesh; A was refused when the box meant B; the unplugged cable really stopped answering |
| auto_revert_bad_change | pass | B on unreachable settings, never confirmed, was back 66 s after apply |
| good_change_confirmed | pass | reachable change, identity re-checked, confirmed, still there after the window |
| mesh_migration_complete | pass | order B then A, reach both on new before confirming any, confirm B then A; and back |
| mesh_migration_interrupted | pass | box stopped after B's apply, and after A's: every node reverted |
| mixed_state_recovery_via_wired_node | pass | box stopped between confirms (B kept new, A reverted). Recovery: A on new for 60 s unconfirmed, B rolled back, A reverted, B confirmed on old. Recovered 64 s after starting |
| node_power_cut_in_window_uci_rollback_only | probe | **B kept the unconfirmed change** after a hard reset inside the window. The box then found it over the service cable and put it back |
| node_power_cut_in_window_with_boot_guard | pass | with a revert marker on flash replayed at boot, B came back on the old settings |

## Finding for the spec

rpcd keeps its rollback snapshot and timer in RAM (`/var/run`). A node that
loses power inside the rollback window comes back on the unconfirmed
settings and never reverts. SPEC: Physical topology assumes "if it cannot,
the node reverts on its own", which doesn't hold across a node power cut.

The candidate tested here: before `apply`, copy the config and a `pending`
marker to flash and `sync`. An `rc.local` hook replays the copy when the
marker is there. `confirm` removes the marker. If a reboot lands between
`confirm` and removing the marker, the node goes back to the old,
known-good settings, the safe direction, and the box sees the mismatch.
Whatever the playbooks use, the hardware bench (#5) should repeat this test
on the pilot revision with a real power cut.

## What it doesn't show

Cable flashing and failed-flash recovery, blink-to-confirm (the virtual node
has no LEDs), radios and batman-adv, and LibreMesh's `lime-config` and
shared-state. Speed numbers under TCG mean nothing.
