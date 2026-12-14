"""Host-side logic of the power-cut pre-screen (no QEMU needed)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "powercut"))

import run  # noqa: E402


class AckParsing(unittest.TestCase):
    def test_last_ack_per_run_and_last_ab_win(self):
        lines = ["READY 3", "ACK b3-r0 PREPARED", "ACK b3-r0 CONFIRMED",
                 "ABACK 4 b abc", "ACK b3-r1 PREPARED", "ABACK 5 a def",
                 "ACK b3-r1"]  # a line cut short by the power cut is ignored
        acked = run.acked_state(lines)
        self.assertEqual(acked["runs"], {"b3-r0": "CONFIRMED", "b3-r1": "PREPARED"})
        self.assertEqual(acked["ab"], [5, "a", "def"])

    def test_no_acks(self):
        self.assertEqual(run.acked_state(["READY 1"]), {"runs": {}, "ab": None})

    def test_every_config_has_a_negative_control(self):
        controls = [n for n, c in run.CONFIGS.items() if not c[3]]
        self.assertTrue(controls, "a run with no control can't show the cuts bite")


if __name__ == "__main__":
    unittest.main()
