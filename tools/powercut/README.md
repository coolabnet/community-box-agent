# Power-cut pre-screen (plan item C2, issue #4)

Narrows the boot-disk and filesystem candidates before issue #4 runs real
power cuts on real disks. Results are labelled `ci-runner`.

- `guest.py` runs inside a QEMU guest. Its write mode drives the real workflow
  engine (`core/workflow.py`) and an A/B slot update, printing an ACK only after
  each commit or fsync returns. Its check mode verifies a cut lost nothing that
  was ACKed: SQLite integrity, every ACKed transition present, state and journal
  in step, the A/B pointer naming a complete slot and never going back, and
  recovery able to start.
- `build_initramfs.py` builds the guest from the host: busybox, the host's
  Python, the f2fs module and this repo's `core/`.
- `run.py` is the host driver. It boots the writer, kills QEMU at a random
  moment, boots the checker, then runs `fsck` on the image. It repeats this for
  every config.

## Run locally (Ubuntu 24.04)

```bash
sudo apt-get install qemu-system-x86 busybox-static zstd f2fs-tools e2fsprogs linux-image-virtual
kver=$(ls -t /boot/vmlinuz-*-generic | head -1 | sed 's|/boot/vmlinuz-||')
sudo apt-get install "linux-modules-extra-$kver" && sudo chmod 644 /boot/vmlinuz-$kver
python3 tools/powercut/run.py --cuts 10 --python /usr/bin/python3
```

It uses KVM when `/dev/kvm` is usable and falls back to TCG otherwise (slower, but it works).

## What a cut models, and what it doesn't

A SIGKILL on QEMU loses the guest's page cache, dirty buffers and in-flight
requests. Writes QEMU already handed to the host survive. It does **not**
model a drive's volatile write cache, torn sectors or SD/eMMC/USB controller
behaviour. Those are what the real-disk runs in issue #4 are for.

The `control-ext4-sync-off` config runs SQLite without fsync and is expected to
lose ACKed writes. If it never does, the cuts aren't biting, and `run.py` exits
non-zero.
