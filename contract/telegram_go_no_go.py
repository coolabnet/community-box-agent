#!/usr/bin/env python3
"""Run the Telegram gateway suite and report go/no-go per contract case.

Usage:
    python3 contract/telegram_go_no_go.py --gateway native --out report.json [--strict]
    HERMES_AGENT_SRC=... python3 contract/telegram_go_no_go.py --gateway hermes --out report.json

Writes a JSON report and a Markdown table (to --md, or to $GITHUB_STEP_SUMMARY
when that is set). SPEC.md:412: a gateway is "go" only if every case of the
Turn-API contract passes. --strict exits 1 on any failure (the native
adapter's job uses it); without it the exit code is 0 so a Hermes "no-go" is
a recorded result, not a broken pipeline. A broken setup (the gateway won't
import, or no test reaches a case) is verdict "error" and exits 2 always.
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DRIVERS = {
    "native": "contract.gateway_drivers:NativeDriver",
    "hermes": "adapters.telegram.hermes_bridge:HermesDriver",
}

CASES = {
    "case01": "Duplicate delivery",
    "case02": "Replay",
    "case03": "Out-of-order or late message",
    "case04": "Two chats at once",
    "case05": "Missing, malformed or unenrolled identity",
    "case06": "Gateway restart mid-turn",
    "case07": "Stale reply",
    "case08": "Inline buttons",
    "case09": "A message the box sends on its own",
    "case10": "Voice note",
    "case11": "Photo",
}


class Collector(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = []
        self._started = {}

    def startTest(self, test):
        self._started[test.id()] = time.monotonic()
        super().startTest(test)

    def _record(self, test, outcome, detail=""):
        took = time.monotonic() - self._started.get(test.id(), time.monotonic())
        name = test.id().rsplit(".", 1)[-1]
        match = re.match(r"test_(case\d\d)_", name)
        self.outcomes.append({"test": name, "case": match.group(1) if match else None,
                              "outcome": outcome, "seconds": round(took, 2),
                              "detail": detail.strip().splitlines()[-1][:300] if detail else ""})

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "pass")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, "fail", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, "error", self._exc_info_to_string(err, test))

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:  # a failed subtest fails its case
            self._record(test, "fail", self._exc_info_to_string(err, subtest))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "skip", reason)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record(test, "fail", "unexpected success")


def _git_sha(path):
    try:
        return subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gateway", choices=sorted(DRIVERS), default="native")
    parser.add_argument("--out", default="telegram-go-no-go.json")
    parser.add_argument("--md", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    os.environ["TELEGRAM_GATEWAY_DRIVER"] = DRIVERS[args.gateway]
    suite = unittest.defaultTestLoader.loadTestsFromName("contract.test_telegram_gateway")
    runner = unittest.TextTestRunner(resultclass=Collector, verbosity=2, stream=sys.stderr)
    result = runner.run(suite)

    cases = []
    for key, title in CASES.items():
        tests = [o for o in result.outcomes if o["case"] == key]
        status = "pass" if tests and all(o["outcome"] == "pass" for o in tests) else "fail"
        cases.append({"case": key, "title": title, "status": status, "tests": tests})
    go = all(c["status"] == "pass" for c in cases)
    # A broken setup (the driver or Hermes won't import, or every test
    # errors before reaching a case) is not evidence about the gateway.
    unmapped = [o for o in result.outcomes if o["case"] is None]
    broken = (unmapped or not result.outcomes
              or any(not c["tests"] for c in cases)
              or all(o["outcome"] == "error" for o in result.outcomes))
    hermes_src = os.environ.get("HERMES_AGENT_SRC")
    report = {
        "gateway": args.gateway,
        "verdict": "error" if broken else ("go" if go else "no-go"),
        "label": "ci-runner",  # a CI result, never a device measurement
        "cases": cases,
        "agent_sha": _git_sha(ROOT),
        "hermes_agent_sha": _git_sha(hermes_src) if (args.gateway == "hermes" and hermes_src) else None,
        "python": platform.python_version(),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(args.out, "w") as fh:
        json.dump(report, fh, indent=2)

    lines = [f"## Telegram turn-API go/no-go: {args.gateway} → **{report['verdict']}**", ""]
    if report["hermes_agent_sha"]:
        lines += [f"hermes-agent `{report['hermes_agent_sha']}`", ""]
    lines += ["| Case | Result | Failing test (last line) |", "| --- | --- | --- |"]
    for c in cases:
        bad = [o for o in c["tests"] if o["outcome"] != "pass"]
        note = "; ".join(f"`{o['test']}`: {o['detail']}" for o in bad).replace("|", "\\|")
        lines.append(f"| {c['title']} | {'✅' if c['status'] == 'pass' else '❌'} | {note} |")
    text = "\n".join(lines) + "\n"
    if args.md:
        with open(args.md, "a") as fh:
            fh.write(text)
    print(text)
    if broken:
        return 2  # even without --strict: a broken run must not look like a result
    return 1 if (args.strict and not go) else 0


if __name__ == "__main__":
    sys.exit(main())
