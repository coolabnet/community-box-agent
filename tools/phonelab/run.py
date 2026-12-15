#!/usr/bin/env python3
"""Phone bootstrap probes on an Android emulator, offline (plan item C4).

Boots an AVD with no route to the internet, serves a stand-in for the box's
web chat on the emulator's host address (http://10.0.2.2:8080, a plain-HTTP
numeric origin like the box's fallback address) and records what the
phone's own browser and network stack do. It answers, per API level, the
parts of issue #1 and ADR 0015 an emulator can answer:

- does the stock browser load the page and run the pairing round trip on
  plain HTTP, and is the HttpOnly session cookie kept across a browser
  restart (checks: the web chat depends on them)
- which of service workers, WebCrypto subtle and getUserMedia the page gets
  on that origin (probes: ADR 0015 assumes they need HTTPS)
- what Android concludes about a Wi-Fi with no internet, and when the box
  answers the connectivity check with 204 or with a portal page: validated,
  captive portal, which network is the default (probes)

Real phones still decide #1: captive-portal UI, vendor Private DNS, mobile
data fallback on a real SIM and the microphone. Results are labelled
ci-runner. Run it inside a network namespace with only loopback
(tools/phonelab/offline.sh) so the phone really has no internet.
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import box_stub  # noqa: E402

PORT = 8080
BOX = f"http://10.0.2.2:{PORT}"  # the emulator's alias for the host loopback


def host_is_offline():
    """True when this process can reach neither a public IP nor public DNS."""
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=3).close()
        return False
    except OSError:
        pass
    try:
        socket.getaddrinfo("connectivitycheck.gstatic.com", 443)
        return False
    except OSError:
        return True


def parse_networks(dumpsys):
    """Summarise `dumpsys connectivity`: one entry per network agent."""
    nets = []
    default_id = None
    m = re.search(r"Active default network: (\d+)", dumpsys)
    if m:
        default_id = m.group(1)
    for line in dumpsys.splitlines():
        if "NetworkAgentInfo{" not in line:
            continue
        net_id = re.search(r"network\{(\d+)\}|netId[:=] ?(\d+)", line)
        nid = next((g for g in (net_id.groups() if net_id else ()) if g), None)
        transports = re.search(r"Transports: ([A-Z_|]+)", line)
        nets.append({
            "net_id": nid,
            "transports": transports.group(1) if transports else None,
            "default": nid is not None and nid == default_id,
            "validated": "&VALIDATED" in line or " VALIDATED" in line,
            "captive_portal": "CAPTIVE_PORTAL" in line,
            "partial_connectivity": "PARTIAL_CONNECTIVITY" in line,
        })
    return {"default_net_id": default_id, "networks": nets}


class Adb:
    def __init__(self, serial):
        self.serial = serial

    def __call__(self, *args, timeout=60, check=False):
        proc = subprocess.run(["adb", "-s", self.serial, *args], capture_output=True,
                              text=True, timeout=timeout)
        if check and proc.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)}: {proc.stderr.strip()}")
        return proc.stdout.strip()

    def shell(self, cmd, timeout=60):
        return self("shell", cmd, timeout=timeout)


def boot(avd, port, accel, log_path, timeout):
    cmd = ["emulator", "-avd", avd, "-port", str(port), "-no-window", "-no-audio",
           "-no-boot-anim", "-no-snapshot", "-gpu", "swiftshader_indirect",
           "-camera-back", "none", "-camera-front", "none", "-accel", accel]
    log = open(log_path, "wb")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    adb = Adb(f"emulator-{port}")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"emulator exited with {proc.returncode}; see {log_path}")
        try:
            if adb.shell("getprop sys.boot_completed", timeout=10) == "1":
                return proc, adb
        except subprocess.TimeoutExpired:
            pass
        time.sleep(3)
    proc.kill()
    raise RuntimeError(f"no boot after {timeout}s; see {log_path}")


def wait_settled(adb, url, timeout):
    """sys.boot_completed comes before the package and network services are
    usable (minutes before, under TCG). Wait until a browser resolves an
    http URL and the phone has a non-loopback IPv4 address."""
    start = time.time()
    while time.time() - start < timeout:
        try:
            resolved = adb.shell("cmd package resolve-activity --brief "
                                 f"-a android.intent.action.VIEW -d {url}", timeout=30)
            addrs = adb.shell("ip -4 -o addr show", timeout=30)
        except subprocess.TimeoutExpired:
            resolved, addrs = "", ""
        lines = resolved.splitlines()
        has_browser = bool(lines) and "/" in lines[-1] and not lines[-1].startswith("android/")
        has_ip = any("inet " in l and " lo " not in l for l in addrs.splitlines())
        if has_browser and has_ip:
            return round(time.time() - start, 1)
        time.sleep(5)
    return None


def wait_report(state, phase, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with state.lock:
            for r in state.reports:
                if r.get("phase") == phase:
                    return r
        time.sleep(1)
    return None


def browser_probe(adb, state, out_dir, api, timeout):
    url = f"{BOX}/probe"
    resolved = adb.shell(f"cmd package resolve-activity --brief -a android.intent.action.VIEW "
                         f"-c android.intent.category.BROWSABLE -d {url}").splitlines()
    component = resolved[-1].strip() if resolved and "/" in resolved[-1] else None
    if component and component.startswith("android/"):
        component = None  # the chooser: no default browser to test
    result = {"browser_component": component}
    if not component:
        result["error"] = "no browser resolves an http URL on this image"
        return result
    pkg = component.split("/")[0]
    version = re.search(r"versionName=(\S+)", adb.shell(f"dumpsys package {pkg}"))
    result["browser_version"] = version.group(1) if version else None
    if pkg == "com.android.chrome":
        # Skip Chrome's first-run screens, which would block the page.
        adb.shell("echo '_ --disable-fre --no-default-browser-check --no-first-run' "
                  "> /data/local/tmp/chrome-command-line")
        adb.shell("am set-debug-app --persistent com.android.chrome")
    # 1 pairs, the browser is killed 2 s later, 2 looks for the session.
    # 3 pairs again, the browser gets 45 s (Chrome writes its cookie store
    # to disk about every 30 s), is killed, and 4 looks again.
    for phase in ("1", "2", "3", "4"):
        if phase in ("2", "4"):
            if phase == "4":
                time.sleep(45)
            adb.shell(f"am force-stop {pkg}")
            time.sleep(2)
        adb.shell(f"am start -W -n {component} -a android.intent.action.VIEW "
                  f"-d '{url}?phase={phase}'", timeout=90)
        report = wait_report(state, phase, timeout)
        if report is None:
            subprocess.run(f"adb -s {adb.serial} exec-out screencap -p > "
                           f"{os.path.join(out_dir, f'probe-api{api}-phase{phase}.png')}",
                           shell=True, timeout=30)
            result[f"phase{phase}"] = None
            break
        result[f"phase{phase}"] = report
    adb.shell(f"am force-stop {pkg}")
    return result


def connectivity_probe(adb, state, mode):
    """mode: 'stock' (Android's own check URLs, unreachable offline), or the
    box answering them with '204' or a 'portal' page."""
    if mode == "stock":
        for key in ("captive_portal_http_url", "captive_portal_https_url"):
            adb.shell(f"settings delete global {key}")
    else:
        with state.lock:
            state.connectivity_mode = mode
            state.connectivity_hits = 0
        for key in ("captive_portal_http_url", "captive_portal_https_url"):
            adb.shell(f"settings put global {key} {BOX}/generate_204")
    adb.shell("svc wifi disable")
    time.sleep(4)
    adb.shell("svc wifi enable")
    time.sleep(25)  # association plus validation
    dump = adb.shell("dumpsys connectivity", timeout=60)
    out = parse_networks(dump)
    with state.lock:
        out["box_check_hits"] = state.connectivity_hits if mode != "stock" else None
    out["private_dns_mode"] = adb.shell("settings get global private_dns_mode")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--avd", required=True)
    parser.add_argument("--port", type=int, default=5554)
    parser.add_argument("--accel", default="auto")
    parser.add_argument("--boot-timeout", type=int, default=900)
    parser.add_argument("--page-timeout", type=int, default=120)
    parser.add_argument("--settle-timeout", type=int, default=600)
    parser.add_argument("--attach", default=None,
                        help="use this running device (adb serial) instead of booting --avd")
    parser.add_argument("--allow-online", action="store_true",
                        help="don't require the offline namespace (local debugging)")
    parser.add_argument("--out-dir", default="phonelab-out")
    parser.add_argument("--md", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    checks, probes = {}, {}
    offline = host_is_offline()
    checks["host_offline"] = offline
    if not offline and not args.allow_online:
        sys.exit("this namespace reaches the internet: run under tools/phonelab/offline.sh")

    server, state = box_stub.serve("127.0.0.1", PORT)
    subprocess.run(["adb", "start-server"], capture_output=True, timeout=60)
    emu, report = None, {}
    try:
        if args.attach:
            adb = Adb(args.attach)
        else:
            emu, adb = boot(args.avd, args.port, args.accel,
                            os.path.join(args.out_dir, "emulator.log"), args.boot_timeout)
        adb("root", timeout=30)
        time.sleep(3)
        adb("wait-for-device", timeout=60)
        settled = wait_settled(adb, f"{BOX}/probe", args.settle_timeout)
        probes["settle_after_boot_s"] = settled
        checks["phone_settled"] = settled is not None
        api = adb.shell("getprop ro.build.version.sdk")
        probes["api_level"] = api
        probes["build"] = adb.shell("getprop ro.build.fingerprint")
        # ICMP through the emulator's user-mode network is unreliable (one
        # API 30 run lost a ping to the box whose page then loaded fine), so
        # pings are only recorded. Offline is guaranteed by host_offline:
        # the namespace has no route out. Reaching the box is the page check.
        ping = "ping -c 1 -W 3 {} >/dev/null 2>&1 && echo up || echo down"
        probes["ping_public_ip"] = adb.shell(ping.format("1.1.1.1"))
        probes["ping_box"] = adb.shell(ping.format("10.0.2.2"))

        browser = browser_probe(adb, state, args.out_dir, api, args.page_timeout)
        probes["browser"] = browser
        p1, p2 = browser.get("phase1") or {}, browser.get("phase2") or {}
        p4 = browser.get("phase4") or {}
        checks["page_loads_on_plain_http"] = bool(p1)
        checks["pairing_cookie_round_trip"] = p1.get("session_seen_by_box") is True
        checks["session_cookie_is_httponly"] = bool(p1) and p1.get("cookie_visible_to_js") is False
        checks["session_survives_browser_restart"] = p4.get("session_seen_by_box") is True
        # Cheap phones kill the browser often; a kill right after pairing
        # may beat the cookie store's write to disk.
        probes["session_survives_kill_2s_after_pairing"] = p2.get("session_seen_by_box")
        for key in ("secure_context", "service_worker", "webcrypto_subtle", "get_user_media",
                    "local_storage"):
            probes[f"page_{key}"] = p1.get(key)

        for mode in ("stock", "204", "portal"):
            probes[f"connectivity_{mode}"] = connectivity_probe(adb, state, mode)
    except Exception as exc:
        checks["harness"] = False
        report["error"] = str(exc)
    finally:
        if emu:
            emu.kill()
            emu.wait()
        server.shutdown()

    failed = [k for k, v in checks.items() if v is not True]
    report.update({"label": "ci-runner", "avd": args.avd, "box_origin": BOX,
                   "page_bytes": state.probe_bytes, "checks": checks, "probes": probes,
                   "failed_checks": failed,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    path = os.path.join(args.out_dir, f"phonelab-{args.avd}.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=2)
    lines = [f"## Phone bootstrap probes ({args.avd}, API {probes.get('api_level', '?')})", "",
             "Label: ci-runner. An emulator, not a real phone; the phone had no internet.", "",
             "| Check | Result |", "| --- | --- |"]
    lines += [f"| {k} | {'✅' if v is True else '❌'} |" for k, v in checks.items()]
    lines += ["", "| Probe | Value |", "| --- | --- |"]
    for k, v in probes.items():
        if k.startswith(("page_", "ping_")) or k in ("api_level",
                                                    "session_survives_kill_2s_after_pairing"):
            lines.append(f"| {k} | {v} |")
        elif k.startswith("connectivity_"):
            nets = ", ".join(f"{n['transports']}{' (default)' if n['default'] else ''}"
                             f"{' validated' if n['validated'] else ''}"
                             f"{' captive' if n['captive_portal'] else ''}"
                             f"{' partial' if n['partial_connectivity'] else ''}"
                             for n in v["networks"]) or "none"
            lines.append(f"| {k} | {nets} |")
    if report.get("error"):
        lines += ["", f"Error: {report['error']}"]
    text = "\n".join(lines) + "\n"
    if args.md:
        with open(args.md, "a") as fh:
            fh.write(text)
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
