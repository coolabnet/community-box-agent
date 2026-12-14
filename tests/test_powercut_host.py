"""Host-side logic of the power-cut pre-screen (no QEMU needed)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "powercut"))

import run  # noqa: E402


H1, H2 = "ab" * 32, "cd" * 32  # full-length sha256 hex


class AckParsing(unittest.TestCase):
    def test_last_ack_per_run_and_last_ab_win(self):
        lines = ["READY 3", "ACK b3-r0 PREPARED", "ACK b3-r0 CONFIRMED",
                 f"ABACK 4 b {H1}", "ACK b3-r1 PREPARED", f"ABACK 5 a {H2}",
                 "ACK b3-r1",  # lines the power cut sliced through are ignored
                 "ACK b3-r1 CONF", "ABACK 6 b 12ab"]
        acked = run.acked_state(lines)
        self.assertEqual(acked["runs"], {"b3-r0": "CONFIRMED", "b3-r1": "PREPARED"})
        self.assertEqual(acked["ab"], [5, "a", H2])

    def test_no_acks(self):
        self.assertEqual(run.acked_state(["READY 1"]), {"runs": {}, "ab": None})

    def test_there_is_a_negative_control(self):
        controls = [n for n, c in run.CONFIGS.items() if not c[3]]
        self.assertTrue(controls, "a run with no control can't show the cuts bite")


if __name__ == "__main__":
    unittest.main()
