"""Two OpenWrt x86 guests in QEMU, wired like the reference topology.

    box (this host) --wired link--> node A ==mesh link== node B
                    --service cable (unplugged unless in use)--> node B

- Node A is the node wired to the box. Its `wired` interface never depends
  on a mesh setting, so the box always reaches it (ADR 0014).
- The mesh link is a QEMU socket link between the two guests. Its subnet
  stands in for the mesh SSID/key: a node on the new subnet loses its link
  to a neighbour still on the old one, which is the property the migration
  order exists for. (A wired x86 guest has no Wi-Fi radio, and LibreMesh's
  own calls wait on issue #8's pinned revision.)
- Node B's service cable is a separate link the box uses only to record the
  node's identity and to recover it. QEMU `set_link` plugs and unplugs it,
  so every other call to B really travels over the mesh through A.

The box reaches nodes over SSH (dropbear), as a playbook executor would,
and uses rpcd's `uci apply` with rollback and `uci confirm` over ubus.
"""

import json
import os
import re
import shlex
import socket
import subprocess
import threading
import time

MESH_OLD = "10.13.0"
MESH_NEW = "10.14.0"
NODE_HOST = {"A": 1, "B": 2}

# A boot hook for the candidate fix the probe compares (see scenarios.py):
# a revert marker on flash that survives a reboot, unlike rpcd's timer.
GUARD_HOOK = (
    "[ -f /etc/cbox-guard/pending ] && { for c in $(cat /etc/cbox-guard/pending); "
    "do cp /etc/cbox-guard/$c /etc/config/$c; done; rm -f /etc/cbox-guard/pending; "
    "sync; logger -t cbox-guard reverted; reload_config; }")


def accel():
    return "kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"


def mesh_ip(node, prefix):
    return f"{prefix}.{NODE_HOST[node]}"


def parse_identity(text):
    """Parse `key=value` lines from the identity command into a dict."""
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("board", "model", "mac_wired", "mac_mesh", "leds"):
            out[key] = value.strip()
    return out


def identity_matches(recorded, seen):
    """A node is the one we flashed only if board id and both MACs match.

    Missing fields never match: a node we can't fully read is not proven."""
    keys = ("board", "mac_wired", "mac_mesh")
    return all(recorded.get(k) and recorded.get(k) == seen.get(k) for k in keys)


def migration_order(nodes_by_hops):
    """Apply order for a mesh-wide change: farthest node first, wired node last.

    `nodes_by_hops` maps node -> hops from the box. Confirmation uses the
    same order (SPEC: Physical topology)."""
    return sorted(nodes_by_hops, key=lambda n: (-nodes_by_hops[n], n))


class Console:
    """The guest's serial console, used once to bootstrap SSH."""

    def __init__(self, path, log_path, timeout=60):
        deadline = time.time() + timeout
        while True:
            try:
                self.sock = socket.socket(socket.AF_UNIX)
                self.sock.connect(path)
                break
            except OSError:
                self.sock.close()
                if time.time() > deadline:
                    raise
                time.sleep(0.2)
        self.buf = b""
        self.lock = threading.Lock()
        self.log = open(log_path, "ab")
        self.n = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                data = self.sock.recv(65536)
            except OSError:
                return
            if not data:
                return
            with self.lock:
                self.buf += data
            self.log.write(data)
            self.log.flush()

    def wait_for(self, pattern, timeout):
        regex = re.compile(pattern)
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                match = regex.search(self.buf)
            if match:
                return match
            time.sleep(0.2)
        raise TimeoutError(f"serial: no {pattern!r} after {timeout}s")

    def run(self, cmd, timeout=60):
        """Run one short command; returns its exit status.

        The console drops input past a few hundred bytes, so keep each
        command short. The marker is split in the typed text so the echo of
        the command line can't match it."""
        self.n += 1
        with self.lock:
            self.buf = b""
        self.sock.sendall(f'{cmd}; echo "__DO""NE_{self.n}__ $?"\n'.encode())
        match = self.wait_for(rb"__DONE_%d__ (\d+)" % self.n, timeout)
        return int(match.group(1))

    def close(self):
        self.sock.close()
        self.log.close()


class Router:
    """One OpenWrt guest: QEMU process, serial console and HMP monitor."""

    def __init__(self, name, work, base_image, ssh_port, mesh_port, listen, memory=256):
        self.name = name
        self.work = work
        self.ssh_port = ssh_port
        self.serial = os.path.join(work, f"{name}.serial")
        self.monitor_path = os.path.join(work, f"{name}.monitor")
        self.disk = os.path.join(work, f"{name}.qcow2")
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", base_image,
                        "-F", "raw", self.disk], check=True)
        idx = 1 if name == "A" else 2
        mesh = (f"socket,id=mesh,listen=127.0.0.1:{mesh_port}" if listen
                else f"socket,id=mesh,connect=127.0.0.1:{mesh_port}")
        self.cmd = [
            "qemu-system-x86_64", "-m", str(memory), "-display", "none", "-no-user-config",
            "-accel", accel(), "-drive", f"file={self.disk},if=virtio",
            "-serial", f"unix:{self.serial},server=on,wait=off",
            "-monitor", f"unix:{self.monitor_path},server=on,wait=off",
            # eth0: the wired link (A) or the service cable (B)
            "-netdev", f"user,id=wired,hostfwd=tcp:127.0.0.1:{ssh_port}-:22",
            "-device", f"virtio-net-pci,netdev=wired,mac=52:54:00:c0:00:{idx:02x}",
            # eth1: the mesh link
            "-netdev", mesh,
            "-device", f"virtio-net-pci,netdev=mesh,mac=52:54:00:c0:01:{idx:02x}",
        ]
        self.proc = None
        self.console = None

    def start(self):
        log = open(os.path.join(self.work, f"{self.name}.qemu.log"), "ab")
        self.proc = subprocess.Popen(self.cmd, stdout=log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL)
        self.console = Console(self.serial, os.path.join(self.work, f"{self.name}.console.log"))

    def monitor(self, command):
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(10)
        sock.connect(self.monitor_path)
        try:
            def until_prompt():
                out = b""
                while b"(qemu)" not in out:
                    data = sock.recv(4096)
                    if not data:
                        raise RuntimeError(f"node {self.name}: QEMU monitor closed")
                    out += data
                return out
            until_prompt()
            sock.sendall(command.encode() + b"\n")
            return until_prompt().decode(errors="replace")
        finally:
            sock.close()

    def cable(self, plugged):
        self.monitor(f"set_link wired {'on' if plugged else 'off'}")

    def power_cut(self):
        """Hard reset: the guest loses its page cache, like a power cut."""
        self.monitor("system_reset")

    def stop(self):
        if self.console:
            self.console.close()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    def bootstrap(self, pubkey, boot_timeout):
        """First boot over the serial console: addresses, SSH key, no firewall."""
        con = self.console
        con.wait_for(rb"Please press Enter to activate this console", boot_timeout)
        deadline = time.time() + 90
        while True:  # askfirst may not be listening yet: keep pressing Enter
            con.sock.sendall(b"\n")
            try:
                con.wait_for(rb"root@OpenWrt", 3)
                break
            except TimeoutError:
                if time.time() > deadline:
                    raise
        ip = mesh_ip(self.name, MESH_OLD)
        steps = [
            "dmesg -n 1",
            f"uci set system.@system[0].hostname=node-{self.name.lower()}",
            "uci -q delete network.lan; uci -q delete network.wan; uci -q delete network.wan6",
            "uci -q delete network.@device[0]; true",
            "uci set network.wired=interface; uci set network.wired.device=eth0",
            "uci set network.wired.proto=static; uci set network.wired.ipaddr=10.0.2.15",
            "uci set network.wired.netmask=255.255.255.0",
            "uci set network.mesh=interface; uci set network.mesh.device=eth1",
            f"uci set network.mesh.proto=static; uci set network.mesh.ipaddr={ip}",
            "uci set network.mesh.netmask=255.255.255.0",
            "uci commit",
            f"echo '{pubkey}' > /etc/dropbear/authorized_keys",
            "chmod 600 /etc/dropbear/authorized_keys",
            "for s in firewall dnsmasq odhcpd; do /etc/init.d/$s disable; /etc/init.d/$s stop; done; true",
            "sync",
            "/etc/init.d/network restart",
        ]
        for step in steps:
            rc = con.run(step, timeout=90)
            if rc != 0:
                raise RuntimeError(f"node {self.name}: bootstrap step failed ({rc}): {step}")


class Box:
    """How the box reaches nodes: SSH over the wired link, the mesh or the cable."""

    def __init__(self, key, port_a, port_b):
        self.key = key
        self.port_a = port_a
        self.port_b = port_b
        self.calls = 0

    def _opts(self, connect_timeout=5):
        return ["-i", self.key, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
                "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                "-o", f"ConnectTimeout={connect_timeout}",
                "-o", "ServerAliveInterval=2", "-o", "ServerAliveCountMax=2"]

    def ssh_cmd(self, route):
        """route: ("wired",) for A, ("cable",) for B's service cable, or
        ("mesh", ip) for a node reached through A over the mesh link."""
        kind = route[0]
        if kind == "wired":
            return ["ssh", *self._opts(), "-p", str(self.port_a), "root@127.0.0.1"]
        if kind == "cable":
            return ["ssh", *self._opts(), "-p", str(self.port_b), "root@127.0.0.1"]
        if kind == "mesh":
            jump = " ".join(shlex.quote(a) for a in
                            ["ssh", *self._opts(), "-p", str(self.port_a), "root@127.0.0.1",
                             "-W", f"{route[1]}:22"])
            return ["ssh", *self._opts(), "-o", f"ProxyCommand={jump}", f"root@{route[1]}"]
        raise ValueError(route)

    def sh(self, route, command, timeout=30):
        self.calls += 1
        try:
            proc = subprocess.run(self.ssh_cmd(route) + [command], capture_output=True,
                                  text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, ""
        return proc.returncode, proc.stdout

    def reachable(self, route):
        return self.sh(route, "true", timeout=15)[0] == 0

    def wait_reachable(self, route, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.reachable(route):
                return True
            time.sleep(2)
        return False

    def identity(self, route):
        rc, out = self.sh(route, (
            "echo board=$(ubus call system board | jsonfilter -e @.board_name);"
            "echo model=$(ubus call system board | jsonfilter -e @.model);"
            "echo mac_wired=$(cat /sys/class/net/eth0/address);"
            "echo mac_mesh=$(cat /sys/class/net/eth1/address);"
            "echo leds=$(ls /sys/class/leds 2>/dev/null | wc -l)"))
        return parse_identity(out) if rc == 0 else {}

    def uci_get(self, route, key):
        rc, out = self.sh(route, f"uci -q get {shlex.quote(key)}")
        return out.strip() if rc == 0 else None


def ubus_json(**fields):
    return shlex.quote(json.dumps(fields, separators=(",", ":")))


class RollbackChange:
    """One node change through rpcd: `uci apply` with rollback, then `confirm`.

    With guard=True it also writes a revert marker on flash first, which a
    boot hook replays (the candidate fix for a reboot inside the window)."""

    def __init__(self, box, node, config, section, values, timeout, guard=False):
        self.box = box
        self.node = node
        self.config = config
        self.section = section
        self.values = values
        self.timeout = timeout
        self.guard = guard
        self.sid = None

    def apply(self, route):
        rc, out = self.box.sh(route, "ubus call session create " + ubus_json(timeout=1800)
                              + " | jsonfilter -e @.ubus_rpc_session")
        sid = out.strip()
        if rc != 0 or not re.fullmatch(r"[0-9a-f]{32}", sid):
            return False
        self.sid = sid
        steps = [
            "ubus call session grant " + ubus_json(
                ubus_rpc_session=sid, scope="uci", objects=[["*", "read"], ["*", "write"]]),
            "ubus call uci set " + ubus_json(ubus_rpc_session=sid, config=self.config,
                                             section=self.section, values=self.values),
        ]
        if self.guard:
            steps.append(f"cp /etc/config/{self.config} /etc/cbox-guard/{self.config}"
                         f" && echo {self.config} > /etc/cbox-guard/pending && sync")
        steps.append("ubus call uci apply " + ubus_json(ubus_rpc_session=sid, rollback=True,
                                                        timeout=self.timeout))
        # One SSH call: the apply returns before the reload that may cut us off.
        rc, _ = self.box.sh(route, " && ".join(steps))
        return rc == 0

    def confirm(self, route):
        steps = ["ubus call uci confirm " + ubus_json(ubus_rpc_session=self.sid)]
        if self.guard:
            # Confirm first: a reboot between the two then reverts to the
            # old, known-good settings, the safe direction.
            steps.append("rm -f /etc/cbox-guard/pending && sync")
        return self.box.sh(route, " && ".join(steps))[0] == 0


class Lab:
    def __init__(self, work, base_image, boot_timeout=300, base_port=None):
        self.work = work
        base = base_port or 22000 + (os.getpid() % 1000) * 10
        self.key = os.path.join(work, "box_key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key],
                       check=True)
        with open(self.key + ".pub") as fh:
            self.pubkey = fh.read().strip()
        self.a = Router("A", work, base_image, base + 1, base + 3, listen=True)
        self.b = Router("B", work, base_image, base + 2, base + 3, listen=False)
        self.box = Box(self.key, base + 1, base + 2)
        self.boot_timeout = boot_timeout

    def start(self):
        self.a.start()
        time.sleep(1)  # A listens on the mesh socket, B connects
        self.b.start()
        errors = []

        def boot(router):
            try:
                router.bootstrap(self.pubkey, self.boot_timeout)
            except Exception as exc:  # reported below
                errors.append(f"node {router.name}: {exc}")

        threads = [threading.Thread(target=boot, args=(r,)) for r in (self.a, self.b)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if errors:
            raise RuntimeError("; ".join(errors))
        for route in (("wired",), ("cable",)):
            if not self.box.wait_reachable(route, 120):
                raise RuntimeError(f"no SSH over {route[0]} after bootstrap")
            # The boot hook goes over SSH: the serial console drops long lines.
            rc, _ = self.box.sh(route, "mkdir -p /etc/cbox-guard && sed -i '/^exit 0/d' "
                                "/etc/rc.local && echo " + shlex.quote(GUARD_HOOK)
                                + " >> /etc/rc.local && echo 'exit 0' >> /etc/rc.local && sync")
            if rc != 0:
                raise RuntimeError(f"could not install the boot hook over {route[0]}")

    def stop(self):
        for r in (self.a, self.b):
            r.stop()
