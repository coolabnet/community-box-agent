"""Scenarios for the virtual router fixture (plan item C3, issues #5 and #8).

Each scenario is a `check` (a property the router playbooks will rely on;
a failure fails the run) or a `probe` (a platform fact recorded for the
spec; its outcome is reported, not judged).
"""

import time

from lab import (MESH_NEW, MESH_OLD, RollbackChange, identity_matches, mesh_ip,
                 migration_order)

HOPS = {"A": 1, "B": 2}  # hops from the box: A is wired, B is behind A


class Scenario:
    def __init__(self, name, kind):
        self.name = name
        self.kind = kind
        self.problems = []
        self.observed = {}
        self.started = time.time()

    def expect(self, condition, message):
        if not condition:
            self.problems.append(message)
        return condition

    def result(self):
        ok = not self.problems
        return {"name": self.name, "kind": self.kind, "ok": ok,
                "problems": self.problems, "observed": self.observed,
                "seconds": round(time.time() - self.started, 1)}


class Runner:
    def __init__(self, lab, rollback_s, migration_s, log=print):
        self.lab = lab
        self.box = lab.box
        self.t = rollback_s
        self.t_mig = migration_s
        self.records = {}
        self.log = log

    # --- helpers -----------------------------------------------------------

    def route(self, node, prefix):
        return ("wired",) if node == "A" else ("mesh", mesh_ip("B", prefix))

    def node_prefix(self, node, route=None):
        """The mesh prefix the node's committed config says it is on."""
        ip = self.box.uci_get(route or self.route(node, MESH_OLD), "network.mesh.ipaddr")
        return ip.rsplit(".", 1)[0] if ip else None

    def b_reachable_on(self, prefix, timeout=0):
        route = ("mesh", mesh_ip("B", prefix))
        if timeout:
            return self.box.wait_reachable(route, timeout)
        return self.box.reachable(route)

    def verified(self, node, prefix, sc):
        """Identity check before any change or confirm (ADR 0014)."""
        seen = self.box.identity(self.route(node, prefix))
        return sc.expect(identity_matches(self.records.get(node, {}), seen),
                         f"node {node} identity did not match over {prefix}.x: {seen}")

    def change(self, node, values, timeout, guard=False):
        return RollbackChange(self.box, node, "network", "mesh", values, timeout, guard)

    def wait_until(self, deadline):
        time.sleep(max(0.0, deadline - time.time()))

    def at_baseline(self):
        return (self.box.uci_get(("wired",), "network.mesh.ipaddr") == mesh_ip("A", MESH_OLD)
                and self.box.uci_get(("mesh", mesh_ip("B", MESH_OLD)), "network.mesh.ipaddr")
                == mesh_ip("B", MESH_OLD))

    def restore_baseline(self):
        """Force both nodes back to the old mesh settings, over the wired
        link and B's service cable. Used only between scenarios."""
        if self.at_baseline():
            return True
        self.log("restoring baseline over the wired link and the service cable")
        cmd = ("uci set network.mesh.ipaddr={ip} && uci commit network && "
               "rm -f /etc/cbox-guard/pending && sync && reload_config")
        self.box.sh(("wired",), cmd.format(ip=mesh_ip("A", MESH_OLD)))
        self.lab.b.cable(True)
        try:
            if self.box.wait_reachable(("cable",), 60):
                self.box.sh(("cable",), cmd.format(ip=mesh_ip("B", MESH_OLD)))
        finally:
            self.lab.b.cable(False)
        return self.b_reachable_on(MESH_OLD, 60) and self.at_baseline()

    # --- scenarios ---------------------------------------------------------

    def identity(self):
        sc = Scenario("identity_check", "check")
        b = self.lab.b
        self.records["A"] = self.box.identity(("wired",))
        b.cable(True)
        sc.expect(self.box.wait_reachable(("cable",), 60), "B not reachable over its service cable")
        self.records["B"] = self.box.identity(("cable",))
        b.cable(False)
        sc.observed["recorded"] = self.records
        for node in ("A", "B"):
            sc.expect(all(self.records[node].get(k) for k in ("board", "mac_wired", "mac_mesh")),
                      f"node {node}: identity incomplete over the cable")
        sc.expect(not self.box.reachable(("cable",)),
                  "B still answers on the service cable after it was unplugged")
        sc.expect(self.records["A"] != self.records["B"], "the two nodes look identical")
        seen_b = self.box.identity(self.route("B", MESH_OLD))
        sc.expect(identity_matches(self.records["B"], seen_b),
                  f"B over the mesh does not match its cable record: {seen_b}")
        # The box meant B but reached A (the thisnode.info failure mode).
        wrong = self.box.identity(("mesh", mesh_ip("A", MESH_OLD)))
        sc.expect(wrong and not identity_matches(self.records["B"], wrong),
                  "A was accepted as B")
        sc.observed["leds_on_virtual_node"] = self.records["B"].get("leds")
        sc.observed["note"] = "blink-to-confirm needs a real LED; it stays a bench test"
        return sc.result()

    def auto_revert_bad_change(self):
        sc = Scenario("auto_revert_bad_change", "check")
        old = mesh_ip("B", MESH_OLD)
        if self.verified("B", MESH_OLD, sc):
            c = self.change("B", {"ipaddr": "10.99.0.2"}, self.t)
            applied_at = time.time()
            sc.expect(c.apply(self.route("B", MESH_OLD)), "apply with rollback failed")
            time.sleep(min(10, self.t / 3))
            sc.observed["reachable_on_bad_settings"] = self.box.reachable(("mesh", "10.99.0.2"))
            sc.observed["reachable_on_old_before_timeout"] = self.b_reachable_on(MESH_OLD)
            sc.expect(not sc.observed["reachable_on_old_before_timeout"],
                      "the bad change never took effect")
            # The box never reaches B on the new settings, so it never confirms.
            sc.expect(self.b_reachable_on(MESH_OLD, self.t + 120),
                      "B did not come back on the old settings after the timeout")
            sc.observed["back_after_s"] = round(time.time() - applied_at, 1)
            sc.expect(self.box.uci_get(("mesh", old), "network.mesh.ipaddr") == old,
                      "B's committed config is not the old one after the revert")
        return sc.result()

    def good_change_confirmed(self):
        sc = Scenario("good_change_confirmed", "check")
        for frm, to in (("10.13.0.2", "10.13.0.3"), ("10.13.0.3", "10.13.0.2")):
            if not self.box.reachable(("mesh", frm)):
                sc.expect(False, f"B not reachable at {frm} before the change")
                break
            c = self.change("B", {"ipaddr": to}, self.t)
            applied_at = time.time()
            sc.expect(c.apply(("mesh", frm)), f"apply {frm} -> {to} failed")
            reached = self.box.wait_reachable(("mesh", to), 60)
            sc.expect(reached, f"B not reachable at {to} after the change")
            seen = self.box.identity(("mesh", to))
            if reached and sc.expect(identity_matches(self.records["B"], seen),
                                     f"identity mismatch at {to}"):
                sc.expect(c.confirm(("mesh", to)), f"confirm at {to} failed")
            self.wait_until(applied_at + self.t + 15)
            sc.expect(self.box.uci_get(("mesh", to), "network.mesh.ipaddr") == to,
                      f"confirmed change to {to} did not stay")
        return sc.result()

    def migrate(self, frm, to, sc, stop_after=None):
        """Mesh-wide change, SPEC order. stop_after in {None, 'apply:B',
        'apply:A', 'confirm:B'} models the box dying at that point."""
        order = migration_order(HOPS)
        changes = {}
        for node in order:
            if not self.verified(node, frm, sc):
                return False
        for node in order:  # farthest first: each command travels over old settings
            changes[node] = self.change(node, {"ipaddr": mesh_ip(node, to)}, self.t_mig)
            if not sc.expect(changes[node].apply(self.route(node, frm)), f"apply on {node} failed"):
                return False
            if stop_after == f"apply:{node}":
                return True
        # Reach every node on the new settings before confirming any.
        for node in order:
            if node == "B":
                ok = self.b_reachable_on(to, 90)
            else:
                ok = self.node_prefix("A") == to
            if not sc.expect(ok, f"node {node} not reached on the new settings: confirmed none"):
                return False
            if not self.verified(node, to, sc):
                return False
        for node in order:  # confirm farthest first again
            sc.expect(changes[node].confirm(self.route(node, to)), f"confirm on {node} failed")
            if stop_after == f"confirm:{node}":
                return True
        return True

    def migration_complete(self):
        sc = Scenario("mesh_migration_complete", "check")
        sc.observed["order"] = migration_order(HOPS)
        for frm, to in ((MESH_OLD, MESH_NEW), (MESH_NEW, MESH_OLD)):
            start = time.time()
            if not self.migrate(frm, to, sc):
                break
            self.wait_until(start + self.t_mig + 15)
            sc.expect(self.node_prefix("A") == to, f"A not on {to}.x after the rollback window")
            sc.expect(self.b_reachable_on(to, 30) and self.node_prefix("B", self.route("B", to)) == to,
                      f"B not on {to}.x after the rollback window")
        return sc.result()

    def migration_interrupted(self):
        sc = Scenario("mesh_migration_interrupted", "check")
        for stop in ("apply:B", "apply:A"):
            start = time.time()
            self.migrate(MESH_OLD, MESH_NEW, sc, stop_after=stop)
            self.wait_until(start + self.t_mig + 5)
            back = self.b_reachable_on(MESH_OLD, 120) and self.node_prefix("A") == MESH_OLD
            sc.observed[f"stopped_after_{stop}"] = "all reverted" if back else "not reverted"
            sc.expect(back, f"box stopped after {stop}: nodes did not all revert")
            if not back and not self.restore_baseline():
                break
        return sc.result()

    def mixed_state_recovery(self):
        sc = Scenario("mixed_state_recovery_via_wired_node", "check")
        start = time.time()
        self.migrate(MESH_OLD, MESH_NEW, sc, stop_after="confirm:B")
        self.wait_until(start + self.t_mig + 5)
        deadline = time.time() + 60
        while self.node_prefix("A") != MESH_OLD and time.time() < deadline:
            time.sleep(3)
        mixed = self.node_prefix("A") == MESH_OLD and not self.b_reachable_on(MESH_OLD)
        sc.observed["mixed_after_cut"] = mixed
        if not sc.expect(mixed, "the cut between confirms did not leave mixed settings"):
            return sc.result()
        # Recovery: the wired node goes to the other settings for a short
        # time, the box reaches B, rolls B back, and A reverts on its own.
        temp = self.change("A", {"ipaddr": mesh_ip("A", MESH_NEW)}, self.t)
        temp_at = time.time()
        if not sc.expect(temp.apply(("wired",)), "temporary change on A failed"):
            return sc.result()
        if not sc.expect(self.b_reachable_on(MESH_NEW, 60), "B not reachable through A on new"):
            return sc.result()
        if not self.verified("B", MESH_NEW, sc):
            return sc.result()
        back = self.change("B", {"ipaddr": mesh_ip("B", MESH_OLD)}, self.t * 2 + 60)
        sc.expect(back.apply(self.route("B", MESH_NEW)), "rollback change on B failed")
        # A is never confirmed: it reverts, and B is then reachable on old.
        sc.expect(self.b_reachable_on(MESH_OLD, self.t + 90), "B not reachable on old after A reverted")
        sc.observed["recovered_after_s"] = round(time.time() - temp_at, 1)
        if self.verified("B", MESH_OLD, sc):
            sc.expect(back.confirm(self.route("B", MESH_OLD)), "confirm of B's rollback failed")
        self.wait_until(temp_at + self.t * 2 + 75)  # past B's rollback window
        sc.expect(self.at_baseline(), "nodes not both on the old settings after recovery")
        return sc.result()

    def node_power_cut(self, guard):
        name = "node_power_cut_in_window_" + ("with_boot_guard" if guard else "uci_rollback_only")
        sc = Scenario(name, "check" if guard else "probe")
        if not self.verified("B", MESH_OLD, sc):
            return sc.result()
        c = self.change("B", {"ipaddr": "10.99.0.2"}, self.t, guard=guard)
        applied_at = time.time()
        sc.expect(c.apply(self.route("B", MESH_OLD)), "apply failed")
        time.sleep(8)
        self.lab.b.power_cut()
        self.wait_until(applied_at + self.t + 10)
        back = self.b_reachable_on(MESH_OLD, 150)
        sc.observed["reverted_after_node_power_cut"] = back
        if guard:
            sc.expect(back, "with the boot guard, B kept the unconfirmed change after a power cut")
        else:
            sc.observed["finding"] = (
                "rpcd keeps its rollback snapshot and timer in RAM, so a node that loses "
                "power inside the window keeps the unconfirmed change"
                if not back else "the node reverted on its own")
        if not back:
            # A node the box can't reach is brought to the service cable.
            self.lab.b.cable(True)
            try:
                cable = self.box.wait_reachable(("cable",), 60)
                sc.expect(cable, "B not reachable on the service cable")
                if cable:
                    sc.observed["settings_seen_on_cable"] = self.box.uci_get(("cable",), "network.mesh.ipaddr")
                    seen = self.box.identity(("cable",))
                    if sc.expect(identity_matches(self.records["B"], seen), "cable identity mismatch"):
                        self.box.sh(("cable",), f"uci set network.mesh.ipaddr={mesh_ip('B', MESH_OLD)}"
                                    " && uci commit network && rm -f /etc/cbox-guard/pending"
                                    " && sync && reload_config")
            finally:
                self.lab.b.cable(False)
            recovered = self.b_reachable_on(MESH_OLD, 60)
            sc.observed["recovered_over_service_cable"] = recovered
            sc.expect(recovered, "service-cable recovery did not bring B back on the mesh")
        return sc.result()

    def all(self, only=None):
        plan = [("identity", self.identity),
                ("auto_revert", self.auto_revert_bad_change),
                ("good_change", self.good_change_confirmed),
                ("migration", self.migration_complete),
                ("interrupted", self.migration_interrupted),
                ("mixed", self.mixed_state_recovery),
                ("power_cut_raw", lambda: self.node_power_cut(False)),
                ("power_cut_guard", lambda: self.node_power_cut(True))]
        results = []
        for key, fn in plan:
            if only and key not in only and key != "identity":
                continue
            self.log(f"--- {key}")
            try:
                res = fn()
            except Exception as exc:  # a crash is a failed scenario, not a dead run
                res = {"name": key, "kind": "check", "ok": False,
                       "problems": [f"crashed: {exc!r}"], "observed": {}, "seconds": 0}
            self.log(f"{res['name']}: {'ok' if res['ok'] else 'FAIL ' + '; '.join(res['problems'])}")
            results.append(res)
            if key != "identity" and not self.restore_baseline():
                results.append({"name": "baseline_restore", "kind": "check", "ok": False,
                                "problems": [f"could not restore the baseline after {key}"],
                                "observed": {}, "seconds": 0})
                break
        return results
