"""Host-side logic of the virtual router fixture (no QEMU needed)."""

import json
import os
import shlex
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "routerlab"))

import image  # noqa: E402
import lab  # noqa: E402


class MigrationOrder(unittest.TestCase):
    def test_farthest_first_wired_last(self):
        self.assertEqual(lab.migration_order({"A": 1, "B": 2}), ["B", "A"])
        self.assertEqual(lab.migration_order({"A": 1, "C": 3, "B": 2, "D": 2}),
                         ["C", "B", "D", "A"])


class Identity(unittest.TestCase):
    REC = {"board": "x", "mac_wired": "52:54:00:c0:00:02", "mac_mesh": "52:54:00:c0:01:02"}

    def test_parse(self):
        out = "board=x\nmodel=QEMU PC\nmac_wired=a\nmac_mesh=b\nleds=0\nnoise\n"
        self.assertEqual(lab.parse_identity(out),
                         {"board": "x", "model": "QEMU PC", "mac_wired": "a",
                          "mac_mesh": "b", "leds": "0"})

    def test_match_needs_every_field(self):
        self.assertTrue(lab.identity_matches(self.REC, dict(self.REC, model="other")))
        self.assertFalse(lab.identity_matches(self.REC, dict(self.REC, mac_mesh="52:54:00:c0:01:01")))
        self.assertFalse(lab.identity_matches(self.REC, {}))
        self.assertFalse(lab.identity_matches({}, {}), "an empty record proves nothing")


class Image(unittest.TestCase):
    def test_pinned_file_and_hash(self):
        self.assertIn(image.VERSION, image.URL)
        self.assertRegex(image.SHA256, r"^[0-9a-f]{64}$")

    def test_parse_sha256sums(self):
        text = (f"{'a' * 64} *{image.FILE}\n{'b' * 64} *other.img\n"
                "garbage line\n")
        self.assertEqual(image.parse_sha256sums(text)[image.FILE], "a" * 64)


class Ubus(unittest.TestCase):
    def test_json_is_one_shell_word(self):
        quoted = lab.ubus_json(ubus_rpc_session="ab", values={"ipaddr": "10.0.0.1"})
        words = shlex.split("ubus call uci set " + quoted)
        self.assertEqual(json.loads(words[-1])["values"], {"ipaddr": "10.0.0.1"})


if __name__ == "__main__":
    unittest.main()
