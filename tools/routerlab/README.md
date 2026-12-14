# Virtual router fixture (plan item C3, issues #5 and #8)

Two OpenWrt x86 guests in QEMU, wired like the reference topology in
[SPEC: Physical topology](../../docs/SPEC.md#physical-topology):

```
box (host) --wired link-------> node A ==mesh link== node B
           --service cable (unplugged unless in use)--> node B
```

The box reaches nodes over SSH and changes them through rpcd: `uci apply`
with a rollback timeout, then `uci confirm` once it reaches the node again on
the new settings. The mesh link's subnet (10.13.0.x, new 10.14.0.x) stands in
for the mesh SSID/key: a node on the new subnet loses its link to a neighbour
still on the old one, which is what the migration order exists for.

| Scenario | Kind | What it shows |
| --- | --- | --- |
| `identity_check` | check | MAC + board id recorded over the cable match over the mesh; A is refused when the box meant B; the cable really unplugs |
| `auto_revert_bad_change` | check | B on unreachable settings, never confirmed, comes back on its own |
| `good_change_confirmed` | check | a reachable change, confirmed after an identity check, stays past the window |
| `mesh_migration_complete` | check | farthest node first, wired node last; reach all on new before confirming any; and back |
| `mesh_migration_interrupted` | check | the box stops after the first or second apply: every node reverts |
| `mixed_state_recovery_via_wired_node` | check | the box stops between confirms; recovery puts A on the other settings briefly, rolls B back, A reverts |
| `node_power_cut_in_window_uci_rollback_only` | probe | a node that loses power inside the rollback window, with plain rpcd rollback, then service-cable recovery |
| `node_power_cut_in_window_with_boot_guard` | check | the same with a revert marker on flash that a boot hook replays |

**Finding.** rpcd keeps its rollback snapshot and timer in RAM. A node that
loses power inside the rollback window comes back on the *unconfirmed*
settings and never reverts (observed on 25.12.6). SPEC relies on nodes
reverting on their own, so the playbooks need a revert that survives a
reboot. The boot guard here (copy the config and a marker to flash before
`apply`, replay it from `rc.local`, remove it after `confirm`) is one
candidate; it holds in the fixture.

## Run locally (Ubuntu 24.04)

```bash
sudo apt-get install qemu-system-x86 qemu-utils openssh-client
python3 tools/routerlab/run.py --out routerlab.json            # all scenarios
python3 tools/routerlab/run.py --only auto_revert,power_cut_raw  # a subset
```

The pinned image (`image.py`) is downloaded once to `~/.cache/routerlab` and
checked against its SHA256. KVM makes a full run take about 15 to 20 minutes;
without it QEMU falls back to TCG, and rollback windows are lengthened.

## What it doesn't cover

Cable flashing and failed-flash recovery, LEDs (blink-to-confirm), radios,
and LibreMesh's own calls (`lime-config`, batman-adv, shared-state). Those
wait on the pinned router revision (#8) and stay on the hardware bench (#5).
The firewall, dnsmasq and odhcpd are off in the guests.
