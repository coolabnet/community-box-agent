"""Power-cut pre-screen: the program that runs INSIDE the QEMU guest.

Started by the initramfs /init with settings from the kernel command line:
  pc.mode=write|check  pc.fs=ext4|f2fs  pc.opts=<mount options, ';' for ','>
  pc.sync=FULL|OFF     pc.seed=<int>

write: drives the real workflow engine (core/workflow.py, WAL +
synchronous=FULL) and an A/B slot update on the data disk (/dev/vda) in a
loop, printing an ACK line on the serial console only AFTER each commit or
fsync returned. The host cuts power (SIGKILL on QEMU) at a random moment.

check: mounts the disk again (journal replay), and verifies what was ACKed
before the cut (passed on /dev/vdb as JSON) is all still there, that SQLite
is intact, that the A/B pointer names a complete slot, and that the engine
can start recovery of interrupted runs. Prints one RESULT line of JSON.
"""

import hashlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, "/work")

MNT = "/mnt/data"
DB = MNT + "/wf.sqlite3"
HAPPY_PATH = [("approved", "CONFIRMED"), ("step_started", "APPLYING"),
              ("step_returned", "VERIFYING"), ("verified_last_step", "COMPLETED")]
ORDER = {"PREPARED": 0, "CONFIRMED": 1, "APPLYING": 2, "VERIFYING": 3, "COMPLETED": 4,
         "OUTCOME_UNKNOWN": 3}  # a run we interrupted in check mode had reached >= APPLYING
SLOT_BYTES = 1024 * 1024


def say(*parts):
    line = " ".join(str(p) for p in parts) + "\n"
    os.write(1, line.encode())  # unbuffered: the line exists once this returns


def cmdline():
    out = {}
    with open("/proc/cmdline") as fh:
        for item in fh.read().split():
            if item.startswith("pc.") and "=" in item:
                key, value = item[3:].split("=", 1)
                out[key] = value
    return out


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def mount(cfg):
    os.makedirs(MNT, exist_ok=True)
    opts = cfg.get("opts", "defaults").replace(";", ",")
    proc = subprocess.run(["mount", "-t", cfg["fs"], "-o", opts, "/dev/vda", MNT],
                          capture_output=True, text=True)
    return proc.returncode, (proc.stderr or proc.stdout).strip()


def bump_boot_generation():
    path = MNT + "/bootgen"
    try:
        with open(path) as fh:
            gen = int(fh.read().strip() or 0) + 1
    except (OSError, ValueError):
        gen = 1
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(str(gen))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    fsync_dir(MNT)
    return gen


def read_pointer(strict=False):
    """(generation, slot, sha). No pointer yet is (0, "a", None). With
    ``strict``, a pointer file that exists but can't be parsed raises."""
    try:
        with open(MNT + "/ab.pointer") as fh:
            text = fh.read()
    except FileNotFoundError:
        return 0, "a", None
    try:
        gen, slot, sha = text.split()
        if slot not in ("a", "b"):
            raise ValueError(slot)
        return int(gen), slot, sha
    except ValueError:
        if strict:
            raise ValueError(f"unparseable A/B pointer: {text[:80]!r}")
        return 0, "a", None


def ab_update(rng):
    """Write the inactive slot in place, then switch the pointer atomically."""
    gen, active, _ = read_pointer()
    target = "b" if active == "a" else "a"
    data = rng.randbytes(SLOT_BYTES)
    sha = hashlib.sha256(data).hexdigest()
    with open(f"{MNT}/slot_{target}.img", "r+b" if os.path.exists(
            f"{MNT}/slot_{target}.img") else "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    tmp = MNT + "/ab.pointer.tmp"
    with open(tmp, "w") as fh:
        fh.write(f"{gen + 1} {target} {sha}\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, MNT + "/ab.pointer")
    fsync_dir(MNT)
    say("ABACK", gen + 1, target, sha)


def write_mode(cfg):
    from core.workflow import WorkflowEngine
    rc, err = mount(cfg)
    if rc:
        say("RESULT", json.dumps({"mode": "write", "mount_error": err}))
        return
    boot = bump_boot_generation()
    rng = random.Random(int(cfg.get("seed", "0")) * 1000 + boot)
    engine = WorkflowEngine(DB, boot_id_provider=lambda: boot)
    if cfg.get("sync", "FULL") != "FULL":  # negative control only
        engine._conn.execute(f"PRAGMA synchronous={cfg['sync']}")
    say("READY", boot)
    i = 0
    while True:
        run_id = f"b{boot}-r{i}"
        engine.create_run(run_id, playbook_id="powercut", risk_class="R1")
        say("ACK", run_id, "PREPARED")
        for event, state in HAPPY_PATH:
            engine.transition(run_id, event, details={"pad": "x" * rng.randint(0, 2000)})
            say("ACK", run_id, state)
        i += 1
        if i % 10 == 0:
            ab_update(rng)


def check_mode(cfg):
    result = {"mode": "check"}
    with open("/dev/vdb", "rb") as fh:
        raw = fh.read(16 * 1024 * 1024).split(b"\0", 1)[0]
    acked = json.loads(raw.decode() or "{}")
    rc, err = mount(cfg)
    if rc:
        result["mount_error"] = err
        say("RESULT", json.dumps(result))
        return
    result["boot_generation"] = bump_boot_generation()
    problems = []
    if os.path.exists(DB):
        conn = sqlite3.connect(DB)
        try:
            result["integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if result["integrity"] != "ok":
                problems.append("sqlite integrity: " + result["integrity"])
            states = dict(conn.execute("SELECT run_id, state FROM workflows"))
            versions = dict(conn.execute("SELECT run_id, version FROM workflows"))
            events = dict(conn.execute(
                "SELECT run_id, COUNT(*) FROM workflow_events GROUP BY run_id"))
        finally:
            conn.close()
        lost = []
        for run_id, state in acked.get("runs", {}).items():
            if state not in ORDER:
                continue  # not a whole state word: never acknowledged
            have = states.get(run_id)
            if have is None or ORDER.get(have, -1) < ORDER[state]:
                lost.append(f"{run_id}: acked {state}, found {have}")
        if lost:
            problems.append(f"{len(lost)} acked transitions lost, e.g. {lost[:3]}")
        torn = [r for r, v in versions.items() if events.get(r, 0) != v]
        if torn:
            problems.append(f"state/journal mismatch in {len(torn)} runs, e.g. {torn[:3]}")
        result["runs"] = len(states)
    elif acked.get("runs"):
        problems.append("database file missing")
    # A/B: the pointer must name a complete slot, never older than the last ack.
    try:
        gen, slot, sha = read_pointer(strict=True)
    except ValueError as exc:
        gen, slot, sha = 0, "a", None
        problems.append(str(exc))
    last = acked.get("ab")
    if sha is not None:
        try:
            with open(f"{MNT}/slot_{slot}.img", "rb") as fh:
                if hashlib.sha256(fh.read()).hexdigest() != sha:
                    problems.append(f"A/B pointer gen {gen} names an incomplete slot {slot}")
        except OSError as exc:
            problems.append(f"A/B pointer gen {gen} names a missing slot {slot}: {exc}")
    if last and gen < last[0]:
        problems.append(f"A/B pointer went back: acked gen {last[0]}, found {gen}")
    result["ab_generation"] = gen
    # Recovery must be able to start from whatever the cut left behind.
    try:
        from core.workflow import WorkflowEngine
        engine = WorkflowEngine(DB, boot_id_provider=lambda: result["boot_generation"])
        moved = 0
        for run_id, state in list(engine._conn.execute(
                "SELECT run_id, state FROM workflows WHERE state IN ('APPLYING','VERIFYING')")):
            engine.transition(run_id, "interrupted")
            moved += 1
        engine.close()
        result["interrupted_runs_recovered"] = moved
    except Exception as exc:
        problems.append(f"recovery failed to start: {type(exc).__name__}: {exc}")
    subprocess.run(["sync"])
    umount = subprocess.run(["umount", MNT], capture_output=True, text=True)
    if umount.returncode:
        problems.append("umount: " + umount.stderr.strip())
    result["problems"] = problems
    say("RESULT", json.dumps(result))


def main():
    cfg = cmdline()
    try:
        if cfg.get("mode") == "write":
            write_mode(cfg)
        else:
            check_mode(cfg)
    except Exception as exc:
        say("RESULT", json.dumps({"mode": cfg.get("mode"), "crash": f"{type(exc).__name__}: {exc}"}))


if __name__ == "__main__":
    main()
