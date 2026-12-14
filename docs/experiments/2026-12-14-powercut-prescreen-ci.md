# Power-cut pre-screen, first result (2026-12-14)

Issue #4 · ADR 0012 · plan item C2 · tool: `tools/powercut/`

**Label: `ci-runner`.** A QEMU guest under TCG (no KVM) on a cloud
container, Ubuntu kernel 6.8.0-155-generic, Python 3.12, 256 MiB data disk,
seed 4242. A cut is a SIGKILL on QEMU. That loses the guest's page cache
and in-flight I/O, but not a drive's volatile cache. Real boot disks still
decide #4.

Workload per boot: the real workflow engine (WAL, `synchronous=FULL`)
driving runs through PREPARED to COMPLETED, plus an A/B slot rewrite and an
atomic pointer switch every 10 runs. Each cut came 0.3 to 6 s after the
writer started. Then a checker boot replayed the journal, verified every
ACKed write, started recovery, unmounted, and the host ran fsck.

| Config | Mount options | SQLite sync | Cuts failed |
| --- | --- | --- | --- |
| ext4-ordered | `data=ordered` | FULL | 0/8 |
| ext4-journal | `data=journal` | FULL | 0/8 |
| ext4-ordered-noatime-commit60 | `data=ordered,noatime,commit=60` | FULL | 0/8 |
| f2fs-default | `defaults` | FULL | 0/8 |
| f2fs-fsync-strict | `fsync_mode=strict,noatime` | FULL | 0/8 |
| control-ext4-sync-off | `data=ordered` | OFF | 8/8 (120 to 343 ACKed transitions lost per cut, as expected) |

What this says: with `synchronous=FULL`, the engine's one-transaction
transitions and the write-fsync-rename-fsync pointer switch survived every
cut on both filesystems. The control shows the cuts do bite. What it
doesn't say: anything about SD cards, USB sticks or eMMC under real power
loss. Use more cuts (`--cuts 50`) and KVM in CI before reading small
differences between configs.
