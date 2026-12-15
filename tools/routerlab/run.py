#!/usr/bin/env python3
"""Virtual router fixture (plan item C3, issues #5 and #8): host driver.

Boots two OpenWrt x86 guests in QEMU, wired like the reference topology
(box -> wired node A == mesh == node B, plus B's service cable), and runs
the node-change scenarios the router playbooks will rely on: identity
check, timed auto-revert, a mesh-wide migration (complete, interrupted, and
recovered from mixed settings through the wired node) and a node power cut
inside the rollback window. Results are labelled ci-runner.

    sudo apt-get install qemu-system-x86 qemu-utils openssh-client
    python3 tools/routerlab/run.py --out routerlab.json

What it does not cover: cable flashing, failed-flash recovery, LEDs, radios
and LibreMesh's own calls. Those stay on the hardware bench (issue #5) and
wait on the pinned router revision (issue #8).
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import image  # noqa: E402
from lab import Lab, accel  # noqa: E402
from scenarios import Runner  # noqa: E402


def markdown(report):
    lines = [f"## Virtual router fixture (OpenWrt {report['openwrt']}, {report['accel']})", "",
             "Label: ci-runner. Two OpenWrt x86 guests; the mesh link's subnet stands in "
             "for the mesh key.", "",
             "| Scenario | Kind | Result | Notes |", "| --- | --- | --- | --- |"]
    for r in report["results"]:
        if r["kind"] == "probe" and r["ok"]:
            verdict = "📝 recorded"
        else:
            verdict = "✅ pass" if r["ok"] else "❌ fail"
        notes = "; ".join(r["problems"]) or r["observed"].get("finding", "")
        lines.append(f"| {r['name']} | {r['kind']} | {verdict} | {notes} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", default=os.path.expanduser("~/.cache/routerlab"))
    parser.add_argument("--rollback", type=int, default=None,
                        help="rollback timeout for one node change, seconds")
    parser.add_argument("--migration", type=int, default=None,
                        help="rollback timeout covering a whole migration, seconds")
    parser.add_argument("--only", default="", help="comma-separated scenario keys")
    parser.add_argument("--keep", action="store_true", help="keep the work dir (logs)")
    parser.add_argument("--out", default="routerlab.json")
    parser.add_argument("--md", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    args = parser.parse_args()

    fast = accel() == "kvm"
    rollback = args.rollback or (40 if fast else 60)
    migration = args.migration or (90 if fast else 150)
    base = image.fetch(args.cache)
    work = tempfile.mkdtemp(prefix="routerlab-")
    lab = Lab(work, base, boot_timeout=180 if fast else 400)
    started = time.time()
    results = []
    try:
        print(f"booting two OpenWrt {image.VERSION} guests ({accel()}), work dir {work}", flush=True)
        try:
            lab.start()
        except Exception as exc:
            results = [{"name": "boot_and_bootstrap", "kind": "check", "ok": False,
                        "problems": [str(exc)], "observed": {}, "seconds": 0}]
        else:
            runner = Runner(lab, rollback, migration,
                            log=lambda m: print(m, flush=True))
            only = {k for k in args.only.split(",") if k}
            results = runner.all(only)
    finally:
        lab.stop()
        if args.keep:
            print(f"logs kept in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)

    # A probe's outcome isn't judged, but a probe that couldn't run (or whose
    # recovery step failed) is a failure like any check.
    failed = [r["name"] for r in results if not r["ok"]]
    report = {"label": "ci-runner", "accel": accel(), "openwrt": image.VERSION,
              "image": image.FILE, "image_sha256": image.SHA256,
              "rollback_s": rollback, "migration_s": migration,
              "results": results, "failed_checks": failed,
              "minutes": round((time.time() - started) / 60, 1),
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(args.out, "w") as fh:
        json.dump(report, fh, indent=2)
    text = markdown(report)
    if args.md:
        with open(args.md, "a") as fh:
            fh.write(text)
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
