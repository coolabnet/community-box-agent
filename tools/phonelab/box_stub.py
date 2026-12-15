"""A stand-in for the box's web chat, for the phone platform probes (plan C4).

The real web chat doesn't exist yet. This stub serves only what the
offline-bootstrap questions in issue #1 and ADR 0015 need to know about the
phone's browser: what works on a plain-HTTP numeric origin, and whether a
pairing cookie (HttpOnly, as SPEC: Sessions requires) is kept. Stdlib only.

    GET  /probe      the probe page; it reports to /report
    POST /pair       sets the session cookie (a stand-in for a real pairing)
    GET  /whoami     says whether the session cookie came back
    POST /report     the page's findings, kept in memory
    GET  /generate_204, /portal   answers for Android's connectivity check
"""

import http.server
import json
import secrets
import threading
from urllib.parse import parse_qs, urlparse

PROBE_PAGE = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Caixa: teste</title></head>
<body><h1 id="state">...</h1>
<script>
(async function () {
  var phase = new URLSearchParams(location.search).get("phase") || "1";
  var r = {phase: phase, ua: navigator.userAgent, origin: location.origin,
           secure_context: window.isSecureContext,
           service_worker: "serviceWorker" in navigator,
           webcrypto_subtle: !!(window.crypto && window.crypto.subtle),
           get_user_media: !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
           local_storage: false, fetch: typeof fetch === "function"};
  try { localStorage.setItem("probe", "1"); r.local_storage = localStorage.getItem("probe") === "1"; }
  catch (e) { r.local_storage_error = String(e); }
  try {
    if (phase === "1" || phase === "3") {
      var p = await fetch("/pair", {method: "POST", credentials: "same-origin"});
      r.pair_status = p.status;
    }
    var w = await (await fetch("/whoami", {credentials: "same-origin"})).json();
    r.session_seen_by_box = w.session;
    r.cookie_visible_to_js = document.cookie.indexOf("cbox_session=") >= 0;
  } catch (e) { r.cookie_error = String(e); }
  await fetch("/report", {method: "POST", headers: {"Content-Type": "application/json"},
                          body: JSON.stringify(r)});
  document.getElementById("state").textContent = "ok " + phase;
})();
</script></body></html>
"""


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.reports = []
        self.sessions = set()
        self.connectivity_mode = "204"  # or "portal"
        self.connectivity_hits = 0
        self.probe_bytes = len(PROBE_PAGE.encode())


def make_handler(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "cbox-stub"

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body=b"", ctype="text/plain", headers=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _cookie_session(self):
            for part in self.headers.get("Cookie", "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "cbox_session":
                    return v
            return None

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/probe":
                self._send(200, PROBE_PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/whoami":
                with state.lock:
                    ok = self._cookie_session() in state.sessions
                self._send(200, json.dumps({"session": ok}).encode(), "application/json")
            elif path in ("/generate_204", "/portal"):
                with state.lock:
                    state.connectivity_hits += 1
                    mode = state.connectivity_mode
                if mode == "204":
                    self._send(204)
                else:  # a captive portal: 200 with a page, not 204
                    self._send(200, b"<html><body>Caixa</body></html>", "text/html")
            elif path == "/state":
                with state.lock:
                    body = json.dumps({"reports": state.reports,
                                       "connectivity_hits": state.connectivity_hits}).encode()
                self._send(200, body, "application/json")
            else:
                self._send(404)

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length else b""
            if path == "/pair":
                sid = secrets.token_hex(16)
                with state.lock:
                    state.sessions.add(sid)
                self._send(204, headers=[("Set-Cookie", f"cbox_session={sid}; HttpOnly; "
                                          "SameSite=Strict; Path=/; Max-Age=86400")])
            elif path == "/report":
                try:
                    report = json.loads(body)
                except ValueError:
                    return self._send(400)
                with state.lock:
                    state.reports.append(report)
                self._send(204)
            elif path == "/mode":
                mode = parse_qs(urlparse(self.path).query).get("m", ["204"])[0]
                with state.lock:
                    state.connectivity_mode = mode
                self._send(204)
            else:
                self._send(404)

    return Handler


def serve(host="0.0.0.0", port=8080):
    state = State()
    server = http.server.ThreadingHTTPServer((host, port), make_handler(state))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state
