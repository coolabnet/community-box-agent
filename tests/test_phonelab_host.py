"""Host-side logic of the phone probes: the box stub and dumpsys parsing."""

import http.client
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "phonelab"))

import box_stub  # noqa: E402

# Loaded under its own name: tools/powercut also has a run.py, and unittest
# discovery imports both test modules into one process.
_spec = importlib.util.spec_from_file_location(
    "phonelab_run", os.path.join(ROOT, "tools", "phonelab", "run.py"))
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)


class Stub(unittest.TestCase):
    def setUp(self):
        self.server, self.state = box_stub.serve("127.0.0.1", 0)
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp, resp.read()

    def test_pairing_cookie_is_httponly_and_recognised(self):
        resp, _ = self.req("POST", "/pair")
        cookie = resp.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        sid = cookie.split(";")[0]
        _, body = self.req("GET", "/whoami", headers={"Cookie": sid})
        self.assertEqual(json.loads(body), {"session": True})
        _, body = self.req("GET", "/whoami", headers={"Cookie": "cbox_session=forged"})
        self.assertEqual(json.loads(body), {"session": False})

    def test_connectivity_answers(self):
        resp, _ = self.req("GET", "/generate_204")
        self.assertEqual(resp.status, 204)
        self.req("POST", "/mode?m=portal")
        resp, body = self.req("GET", "/generate_204")
        self.assertEqual(resp.status, 200)
        self.assertTrue(body)
        self.assertEqual(self.state.connectivity_hits, 2)

    def test_reports_are_kept(self):
        self.req("POST", "/report", body=json.dumps({"phase": "1"}),
                 headers={"Content-Type": "application/json"})
        self.assertEqual(run.wait_report(self.state, "1", 1), {"phase": "1"})
        self.assertIsNone(run.wait_report(self.state, "2", 0.1))

    def test_probe_page_is_small(self):
        resp, body = self.req("GET", "/probe")
        self.assertEqual(resp.status, 200)
        self.assertLess(len(body), 300 * 1024, "SPEC: web chat under 300 KB")


class Dumpsys(unittest.TestCase):
    def test_parse_networks(self):
        text = ("Active default network: 101\n"
                "  NetworkAgentInfo{network{101}  handle{1} ni{WIFI CONNECTED extra: } "
                "score{...}  nc{[ Transports: WIFI Capabilities: NOT_METERED&INTERNET&"
                "NOT_RESTRICTED&TRUSTED&NOT_VPN&VALIDATED&NOT_ROAMING ...]}}\n"
                "  NetworkAgentInfo{network{100}  handle{2} ni{MOBILE CONNECTED} "
                "nc{[ Transports: CELLULAR Capabilities: INTERNET&NOT_RESTRICTED&"
                "PARTIAL_CONNECTIVITY ...]}}\n")
        out = run.parse_networks(text)
        self.assertEqual(out["default_net_id"], "101")
        wifi, cell = out["networks"]
        self.assertEqual((wifi["transports"], wifi["default"], wifi["validated"]),
                         ("WIFI", True, True))
        self.assertEqual((cell["transports"], cell["default"], cell["validated"],
                          cell["partial_connectivity"]), ("CELLULAR", False, False, True))


if __name__ == "__main__":
    unittest.main()
