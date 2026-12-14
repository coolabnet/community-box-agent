#!/usr/bin/env python3
"""Power-cut pre-screen (plan item C2, issue #4): host driver.

Boots a QEMU guest that writes workflow-engine transitions and A/B slot
updates to a data disk, kills QEMU at a random moment (the power cut),
then boots a checker on the same disk. Repeats for each filesystem config
and reports which configs lost acknowledged writes or corrupted state.

    sudo apt-get install qemu-system-x86 busybox-static zstd f2fs-tools \\
        e2fsprogs linux-image-virtual linux-modules-extra-$(uname -r)
    python3 tools/powercut/run.py --cuts 25 --out powercut.json

What a cut models: QEMU dies with SIGKILL, so the guest loses its page
cache, dirty buffers and in-flight requests. Writes QEMU already handed to
the host survive. It does NOT model a drive's volatile write cache, torn
sectors or flash controller behaviour, so it narrows the candidates;
issue #4 still decides on real boot disks. Results are labelled ci-runner.
"""

import argparse
import glob
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = {"PREPARED", "CONFIRMED", "APPLYING", "VERIFYING", "COMPLETED"}
ACK_DISK_BYTES = 16 * 1024 * 1024

# name -> (fs, mount options, SQLite synchronous, expected to hold)
CONFIGS = {
    "ext4-ordered": ("ext4", "data=ordered", "FULL", True),
    "ext4-journal": ("ext4", "data=journal", "FULL", True),
    "ext4-ordered-noatime-commit60": ("ext4", "data=ordered;noatime;commit=60", "FULL", True),
    "f2fs-default": ("f2fs", "defaults", "FULL", True),
    "f2fs-fsync-strict": ("f2fs", "fsync_mode=strict;noatime", "FULL", True),
    # Negative control: SQLite without fsync. It SHOULD lose acked writes;
    # if it never does, the cuts aren't biting and the run proves nothing.
    "control-ext4-sync-off": ("ext4", "data=ordered", "OFF", False),
}


def newest_kernel():
    kernels = sorted(glob.glob("/boot/vmlinuz-*-generic"), key=os.path.getmtime)
    if not kernels:
        sys.exit("no /boot/vmlinuz-*-generic: install linux-image-virtual")
    return kernels[-1]


def accel():
    return "kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"


class Guest:
    def __init__(self, kernel, initrd, mode, cfg, image, ack_image=None, seed=0, memory=768):
        fs, opts, sync, _ = cfg
        append = (f"console=ttyS0 quiet panic=-1 pc.mode={mode} pc.fs={fs} "
                  f"pc.opts={opts} pc.sync={sync} pc.seed={seed}")
        cmd = ["qemu-system-x86_64", "-m", str(memory), "-nographic", "-no-reboot",
               "-accel", accel(), "-kernel", kernel, "-initrd", initrd, "-append", append,
               "-drive", f"file={image},format=raw,if=virtio,cache=writeback"]
        if ack_image:
            cmd += ["-drive", f"file={ack_image},format=raw,if=virtio,readonly=on"]
        self.lines = []
        self.ready = threading.Event()
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            match = re.search(r"(READY|ACK|ABACK|RESULT)\b.*", line)
            if match:
                self.lines.append(match.group(0))
                if match.group(1) in ("READY", "RESULT"):
                    self.ready.set()

    def cut(self):
        self.proc.send_signal(signal.SIGKILL)
        self.proc.wait()
        self._reader.join(timeout=5)

    def wait(self, timeout):
        try:
            self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.cut()
            return False
        self._reader.join(timeout=5)
        return True

    def result(self):
        for line in reversed(self.lines):
            if line.startswith("RESULT "):
                try:
                    return json.loads(line[len("RESULT "):])
                except ValueError:
                    return {"crash": "unparseable RESULT line: " + line[:120]}
        return None

    def saw_ready(self):
        return any(line.startswith("READY") for line in self.lines)


def acked_state(lines):
    runs, ab = {}, None
    for line in lines:
        parts = line.split()
        # A line the cut sliced through is ignored: only whole state words
        # and full-length hashes count as acknowledged.
        if parts[0] == "ACK" and len(parts) == 3 and parts[2] in STATES:
            runs[parts[1]] = parts[2]
        elif (parts[0] == "ABACK" and len(parts) == 4 and parts[1].isdigit()
              and parts[2] in ("a", "b") and re.fullmatch(r"[0-9a-f]{64}", parts[3])):
            ab = [int(parts[1]), parts[2], parts[3]]
    return {"runs": runs, "ab": ab}


def mkfs(fs, image, size_mb):
    with open(image, "wb") as fh:
        fh.truncate(size_mb * 1024 * 1024)
    if fs == "ext4":
        subprocess.run(["mkfs.ext4", "-F", "-q", image], check=True)
    else:
        subprocess.run(["mkfs.f2fs", "-f", "-q", image], check=True, stdout=subprocess.DEVNULL)


def host_fsck(fs, image):
    cmd = (["e2fsck", "-fn", image] if fs == "ext4"
           else ["fsck.f2fs", "--dry-run", image])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    text = proc.stdout + proc.stderr
    if fs == "f2fs":  # fsck.f2fs can exit 0 and still report a failed check
        clean = proc.returncode == 0 and "[Fail]" not in text
    else:
        clean = proc.returncode == 0
    return clean, text.strip().splitlines()[-3:]


def run_config(name, cfg, args, kernel, initrd, work, rng):
    fs = cfg[0]
    image = os.path.join(work, f"{name}.img")
    ack_image = os.path.join(work, f"{name}.ack")
    mkfs(fs, image, args.disk_mb)
    cuts = []
    for i in range(args.cuts):
        guest = Guest(kernel, initrd, "write", cfg, image, seed=args.seed + i)
        guest.ready.wait(args.boot_timeout)
        writer_result = guest.result()
        if not guest.saw_ready() or writer_result is not None:
            # A writer that never started, or stopped on its own (mount
            # error, crash, full disk), tested nothing: that is a failure.
            guest.cut()
            cuts.append({"cut": i, "ok": False,
                         "problems": [f"writer did not run: {writer_result or 'no READY'}"],
                         "tail": guest.lines[-3:]})
            print(f"[{name}] cut {i + 1}/{args.cuts}: FAIL writer did not run", flush=True)
            continue
        delay = rng.uniform(args.min_run, args.max_run)
        time.sleep(delay)
        writer_result = guest.result()
        guest.cut()  # the power cut
        acked = acked_state(guest.lines)
        payload = json.dumps(acked).encode()
        problems = []
        if writer_result is not None:
            problems.append(f"writer stopped before the cut: {writer_result}")
        if len(payload) >= ACK_DISK_BYTES:
            cuts.append({"cut": i, "ok": False, "problems": [
                f"ack list of {len(payload)} bytes doesn't fit the ack disk: lower --max-run"]})
            continue
        with open(ack_image, "wb") as fh:
            fh.write(payload + b"\0" * (ACK_DISK_BYTES - len(payload)))
        checker = Guest(kernel, initrd, "check", cfg, image, ack_image=ack_image)
        finished = checker.wait(args.boot_timeout + 120)
        result = checker.result() or {}
        problems += list(result.get("problems", []))
        if not finished:
            problems.append("checker timed out")
        for key in ("mount_error", "crash"):
            if result.get(key):
                problems.append(f"{key}: {result[key]}")
        if not result:
            problems.append("checker printed no result")
        clean, fsck_tail = host_fsck(fs, image)
        if not clean:
            problems.append("fsck after replay not clean: " + " | ".join(fsck_tail))
        cuts.append({"cut": i, "after_seconds": round(delay, 2),
                     "acked_transitions": len(acked["runs"]),
                     "ab_generation": acked["ab"][0] if acked["ab"] else 0,
                     "ok": not problems, "problems": problems})
        print(f"[{name}] cut {i + 1}/{args.cuts} after {delay:.1f}s: "
              f"{'ok' if not problems else 'FAIL ' + '; '.join(problems)[:200]}", flush=True)
    failed = [c for c in cuts if not c["ok"]]
    return {"config": name, "fs": fs, "mount_options": cfg[1].replace(";", ","),
            "sqlite_synchronous": cfg[2], "expected_to_hold": cfg[3],
            "cuts": len(cuts), "failed_cuts": len(failed),
            "held": not failed, "details": cuts}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--configs", default=",".join(CONFIGS))
    parser.add_argument("--cuts", type=int, default=25)
    parser.add_argument("--seed", type=int, default=int(time.time()) % 100000)
    parser.add_argument("--min-run", type=float, default=0.3)
    parser.add_argument("--max-run", type=float, default=6.0)
    parser.add_argument("--disk-mb", type=int, default=256)
    parser.add_argument("--boot-timeout", type=float, default=240)
    parser.add_argument("--kernel", default=None)
    parser.add_argument("--python", default="/usr/bin/python3")
    parser.add_argument("--out", default="powercut.json")
    parser.add_argument("--md", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    args = parser.parse_args()

    kernel = args.kernel or newest_kernel()
    kver = os.path.basename(kernel)[len("vmlinuz-"):]
    if not os.access(kernel, os.R_OK):
        sys.exit(f"{kernel} is not readable: run 'sudo chmod 644 {kernel}'")
    work = tempfile.mkdtemp(prefix="powercut-")
    initrd = os.path.join(work, "initrd.cpio")
    subprocess.run([sys.executable, os.path.join(HERE, "build_initramfs.py"),
                    "--kernel-version", kver, "--python", args.python, "--out", initrd],
                   check=True)
    rng = random.Random(args.seed)
    results = []
    try:
        for name in args.configs.split(","):
            results.append(run_config(name, CONFIGS[name], args, kernel, initrd, work, rng))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    surprises = [r["config"] for r in results if r["held"] != r["expected_to_hold"]]
    report = {"label": "ci-runner", "accel": accel(), "kernel": kver, "seed": args.seed,
              "cuts_per_config": args.cuts, "results": results, "surprises": surprises,
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(args.out, "w") as fh:
        json.dump(report, fh, indent=2)
    lines = [f"## Power-cut pre-screen ({args.cuts} cuts per config, {accel()}, seed {args.seed})",
             "", "Label: ci-runner. A QEMU kill, not a real power cut on a real disk.", "",
             "| Config | Mount options | SQLite sync | Cuts failed | Verdict |",
             "| --- | --- | --- | --- | --- |"]
    for r in results:
        if r["expected_to_hold"]:
            verdict = "✅ held" if r["held"] else "❌ lost or corrupted data"
        else:
            verdict = ("✅ control lost data, as it should" if not r["held"]
                       else "⚠️ control never lost data: the cuts may not be biting")
        lines.append(f"| {r['config']} | `{r['mount_options']}` | {r['sqlite_synchronous']} "
                     f"| {r['failed_cuts']}/{r['cuts']} | {verdict} |")
    text = "\n".join(lines) + "\n"
    if args.md:
        with open(args.md, "a") as fh:
            fh.write(text)
    print(text)
    return 1 if surprises else 0


if __name__ == "__main__":
    sys.exit(main())
