#!/usr/bin/env python3
"""Generate the Community Box Agent architecture page (static HTML + inline SVG)."""
import html, sys

WARN = []
def esc(s): return html.escape(s, quote=True)

def tw(s, size):  # rough text width
    k = {13: 7.4, 11.5: 6.3, 11: 6.0, 12: 6.7, 14: 8.0}[size]
    return len(s) * k

class D:
    def __init__(self, name, w, h, label, y0=0):
        self.name, self.w, self.h, self.label, self.y0 = name, w, h, label, y0
        self.parts = []
    def add(self, s): self.parts.append(s)
    def grp(self, x, y, w, h, title, cls="grp", anchor="start"):
        self.add(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/>')
        tx = x + 16 if anchor == "start" else x + w - 16
        self.add(f'<text class="gt" x="{tx}" y="{y+22}" text-anchor="{anchor}">{esc(title)}</text>')
    def box(self, x, y, w, title, lines=(), cls="b", h=None, center=True):
        n = len(lines)
        need = 36 + 16 * n if n else 44
        h = h or need
        if h < need: WARN.append(f"{self.name}: box '{title}' too short {h}<{need}")
        if tw(title, 13) > w - 16: WARN.append(f"{self.name}: title '{title}' too wide for {w}")
        for l in lines:
            if tw(l, 11.5) > w - 16: WARN.append(f"{self.name}: line '{l}' too wide for {w}")
        if x + w > self.w or y + h > self.h: WARN.append(f"{self.name}: box '{title}' outside frame")
        self.add(f'<g><rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')
        cx, anc = (x + w / 2, "middle") if center else (x + 12, "start")
        y0 = y + 40
        if title:
            self.add(f'<text class="t" x="{cx}" y="{y+22}" text-anchor="{anc}">{esc(title)}</text>')
        else:
            y0 = y + h / 2 - 8 * (n - 1) + 4
        for i, l in enumerate(lines):
            self.add(f'<text class="s{" ink" if not title else ""}" x="{cx}" y="{y0+16*i}" text-anchor="{anc}">{esc(l)}</text>')
        self.add('</g>')
        return (x, y, w, h)
    def dia(self, cx, cy, hw, hh, text, cls="b"):
        self.add(f'<g><polygon class="{cls}" points="{cx-hw},{cy} {cx},{cy-hh} {cx+hw},{cy} {cx},{cy+hh}"/>')
        if tw(text, 11.5) > hw * 1.3: WARN.append(f"{self.name}: diamond text '{text}' tight")
        self.add(f'<text class="s ink" x="{cx}" y="{cy+4}" text-anchor="middle">{esc(text)}</text></g>')
    def line(self, d, net=False, end=True, start=False):
        c = "ln net" if net else "ln"
        m = f'{self.name}-{"n" if net else "a"}'
        me = f' marker-end="url(#{m})"' if end else ""
        ms = f' marker-start="url(#{m})"' if start else ""
        self.add(f'<path class="{c}" d="{d}"{me}{ms}/>')
    def lbl(self, x, y, text, anchor="middle"):
        self.add(f'<text class="lbl" x="{x}" y="{y}" text-anchor="{anchor}">{esc(text)}</text>')
    def vlbl(self, x, y, text):
        self.add(f'<text class="lbl" x="{x}" y="{y}" text-anchor="middle" transform="rotate(-90 {x} {y})">{esc(text)}</text>')
    def svg(self):
        n = self.name
        defs = (f'<defs><marker id="{n}-a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="mk" d="M0 0L10 5L0 10z"/></marker>'
                f'<marker id="{n}-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="mkn" d="M0 0L10 5L0 10z"/></marker></defs>')
        return (f'<svg class="d" viewBox="0 {self.y0} {self.w} {self.h-self.y0}" role="img" aria-label="{esc(self.label)}">'
                + defs + "".join(self.parts) + "</svg>")

# ---------------------------------------------------------------- 1. system map
def system_map():
    d = D("sys", 1240, 890, "One agent core decides every turn; models only transcribe, search and phrase", y0=50)
    # container
    d.grp(260, 60, 660, 810, "Community Box · Pi 5 4GB floor · works offline")
    # left column
    d.box(20, 105, 200, "Visitor's phone", ["box Wi-Fi or the mesh", "asks, reads guides"])
    d.box(20, 205, 200, "Admin's phone", ["paired device key", "confirms R1 and R2"])
    d.box(20, 400, 200, "Bigger box on the mesh", ["T2: NUC or K11", "4–9B writer model", "optional"])
    # channels
    d.box(280, 100, 200, "Web chat (PWA)", ["big buttons, read aloud", "HTTPS or Android app"], h=86)
    d.box(500, 100, 200, "Voice", ["Silero VAD", "Parakeet speech-to-text", "Piper text-to-speech"], h=86)
    d.box(720, 100, 180, "Hermes gateway", ["Telegram now", "WhatsApp later", "+ identity plugin"], h=86)
    # core
    d.grp(280, 214, 620, 256, "Agent core · the only part that decides", cls="core", anchor="start")
    xs = [290, 495, 700]
    d.box(xs[0], 252, 190, "Router", ["rules, then TF-IDF", "unsure: offer 2–3 choices"], h=86, cls="b2")
    d.box(xs[1], 252, 190, "Session and roles", ["visitor · admin · helper", "pairing + allowlist"], h=86, cls="b2")
    d.box(xs[2], 252, 190, "Turn API", ["web and voice turns", "OpenAI-style endpoint"], h=86, cls="b2")
    d.box(xs[0], 362, 190, "Grounding checker", ["cited ids were in context", "numbers, commands match"], h=86, cls="b2")
    d.box(xs[1], 362, 190, "Policy", ["risk classes R0–R3", "confirm, codes, snapshots"], h=86, cls="b2")
    d.box(xs[2], 362, 190, "Playbook runner", ["check · apply · verify", "rollback, journal"], h=86, cls="b2")
    # row C
    d.box(280, 500, 200, "Knowledge", ["1 answer cards (pt/es/en)", "2 facts: apps, routers, state", "3 pack: FTS5 + sqlite-vec", "community notes"], h=112)
    d.box(500, 500, 200, "Models (localhost)", ["llama-server writer", "T0: Qwen3.5 0.8B, 4K", "e5-small query embedder", "unload under pressure"], h=112)
    d.box(720, 500, 180, "Online-only helpers", ["SearXNG, on demand", "pack and update sync", "WireGuard client"], h=112)
    # row D
    d.box(280, 650, 200, "Compose services", ["Kolibri · FileBrowser Q", "Kiwix + small ZIMs", "local image registry"], h=100)
    d.box(500, 650, 200, "Local docs site", ["community-box guides", "every citation opens here", "even offline"], h=100)
    d.box(720, 650, 180, "Firmware store", ["LibreMesh images", "checksums, photo guides", "TFTP for recovery"], h=100)
    # row E
    d.box(280, 786, 620, "On-box data", ["journal · traces without personal data · signed knowledge pack · community notes"], h=66)
    # right column
    d.box(960, 90, 260, "Telegram user", ["allowlisted number"], h=56)
    d.box(960, 190, 260, "Internet, when online", ["Telegram Bot API", "allowlisted sites for search", "Coolab: signed updates", "Coolab: Headscale for help"], h=112)
    d.box(960, 340, 260, "Remote helper", ["invited by an admin", "2-hour window"], h=72)
    d.box(960, 650, 260, "LibreMesh routers", ["ubus JSON-RPC or SSH", "lime-config, thisnode.info", "flashed with box firmware"], h=100)
    # arrows - local
    d.line("M220 143H280"); d.lbl(250, 136, "HTTPS")
    d.line("M220 243H246V172H280"); d.lbl(248, 196, "paired", "end")
    d.line("M480 143H500"); d.lbl(490, 136, "audio")
    d.line("M380 186V214"); d.lbl(388, 204, "turns", "start")
    d.line("M600 186V214"); d.lbl(608, 204, "text", "start")
    d.line("M810 186V214"); d.lbl(818, 204, "turn + sender id", "start")
    d.line("M380 470V500"); d.lbl(388, 490, "retrieve", "start")
    d.line("M600 470V500"); d.lbl(592, 490, "phrase, ≤1,200 tokens", "end")
    d.line("M810 470V500"); d.lbl(818, 490, "only after a yes", "start")
    d.line("M280 443H220"); d.lbl(250, 436, "writer", "middle")
    # runner bus to services and routers
    d.line("M710 448V630H380V650", end=True); d.lbl(560, 624, "compose up / down")
    d.line("M710 630H944V682H960"); d.lbl(870, 624, "ubus / SSH config")
    d.line("M900 712H960"); d.lbl(930, 705, "images")
    # internet (dashed)
    d.line("M1090 146V190", net=True); d.lbl(1098, 172, "messages", "start")
    d.line("M960 232H930V143H900", net=True); d.vlbl(946, 190, "long poll")
    d.line("M900 556H942V286H960", net=True, start=True); d.vlbl(953, 470, "search, updates, tunnel")
    d.line("M1090 340V302", net=True); d.lbl(1098, 326, "joins tunnel", "start")
    return d

# ---------------------------------------------------------------- 2. turn
def turn():
    d = D("turn", 1200, 960, "Most turns never reach the model; when it writes, a checker verifies it")
    d.box(450, 16, 300, "User speaks or types", ["VAD + Parakeet first if voice"], h=56)
    d.dia(600, 132, 150, 34, "Playbook waiting for an answer?")
    d.box(900, 104, 250, "Fill the blank", ["rules: yes/no, numbers, names"], h=56)
    d.box(380, 200, 440, "Router", ["rules: greetings, menu numbers, repeat, stop", "then calibrated TF-IDF; unsure: offer 2–3 choices"], h=70, cls="b2")
    L = [20, 252, 484, 716, 948]; W = 210; C = [x + W / 2 for x in L]
    heads = [("Answer card", ["reviewed text", "voice-ready version"]),
             ("Fact tool", ["apps.json, router table", "live box state"]),
             ("Hybrid search", ["FTS5 + vectors, fused", "3 chunks on T0"]),
             None,
             ("Pick a playbook", ["visitor: explain only", "admin: continue"])]
    for i, hd in enumerate(heads):
        if hd: d.box(L[i], 320, W, hd[0], hd[1], h=70)
    # facts lane
    d.box(L[1], 420, W, "Template or writer", ["phrases the facts only", "numbers checked"], h=70)
    # knowledge lane
    d.dia(C[2], 450, 100, 32, "Score above threshold?")
    d.box(L[2], 520, W, "Writer drafts JSON", ["answer + cited chunk ids", "grammar-constrained"], h=70)
    d.dia(C[2], 650, 100, 32, "Checker passes?")
    d.box(L[2], 730, W, "Show source passage", ["simplified by a template", "\"read the full guide?\""], h=70)
    # no-source lane
    d.dia(C[3], 450, 100, 32, "Online, user says yes?")
    d.box(L[3], 520, W, "Allowlisted search", ["local SearXNG", "site and date named"], h=70)
    d.box(L[3], 640, W, "No source", ["say so plainly", "offer a person or helper"], h=70)
    # action lane
    d.box(L[4], 420, W, "Preconditions", ["RAM, disk, router model", "internet if needed"], h=70)
    d.box(L[4], 510, W, "Ask the blanks", ["one at a time", "buttons offered"], h=70)
    d.box(L[4], 600, W, "Read plan aloud", ["what, cost, time", "how to undo"], h=70)
    d.dia(C[4], 715, 100, 32, "Yes (R2: + code)?")
    d.box(L[4], 776, W, "Run the playbook", ["snapshot (R2), check, apply", "verify; roll back on failure"], h=70)
    d.box(20, 878, 1160, "Answer shown and spoken, with its source", ["first sentence spoken early · source named · trace logged · frequent questions become new cards"], h=64)
    # arrows
    d.line("M600 72V98")
    d.line("M750 132H900"); d.lbl(825, 124, "yes")
    d.line("M600 166V200"); d.lbl(608, 188, "no", "start")
    d.line("M1150 132H1172V545H1158"); d.lbl(1166, 300, "next blank", "end")
    d.line("M600 270V296"); d.line(f"M{C[0]} 296H{C[4]}", end=False)
    for i in (0, 1, 2, 4): d.line(f"M{C[i]} 296V320")
    d.line(f"M{C[0]} 390V878")
    d.line(f"M{C[1]} 390V420"); d.line(f"M{C[1]} 490V878")
    d.line(f"M{C[2]} 390V418")
    d.line(f"M{C[2]} 482V520"); d.lbl(C[2] + 8, 506, "yes", "start")
    d.line(f"M{C[2]+100} 450H{C[3]-100}"); d.lbl(705, 442, "no")
    d.line(f"M{C[2]} 590V618")
    d.line(f"M{C[2]} 682V730"); d.lbl(C[2] + 8, 712, "fail", "start")
    d.line(f"M{C[2]+100} 650H705V878"); d.lbl(C[2] + 104, 642, "pass", "start")
    d.line(f"M{C[2]} 800V878")
    d.line(f"M{C[3]} 482V520"); d.lbl(C[3] + 8, 506, "yes", "start")
    d.line(f"M{L[3]} 555H{L[2]+W}"); d.lbl(705, 548, "web")
    d.line(f"M{C[3]+100} 450H937V675H{L[3]+W}"); d.lbl(927, 444, "no", "start")
    d.line(f"M{C[3]} 710V878")
    d.line(f"M{C[4]} 390V420"); d.line(f"M{C[4]} 490V510"); d.line(f"M{C[4]} 580V600"); d.line(f"M{C[4]} 670V683")
    d.line(f"M{C[4]} 747V776"); d.lbl(C[4] + 8, 765, "yes", "start")
    d.lbl(C[4] - 104, 748, "no: nothing runs", "end")
    d.line(f"M{C[4]} 846V878")
    return d

# ---------------------------------------------------------------- 3. knowledge
def knowledge():
    d = D("kn", 1200, 660, "Curated sources become one signed knowledge pack; what the box learns goes back through review")
    d.grp(10, 10, 420, 640, "Build (CI, online)")
    d.grp(450, 10, 200, 640, "Ship")
    d.grp(670, 10, 520, 640, "On the box")
    steps = [("Sources", ["sources.yaml: URL or repo, licence,", "language, trust tier, refresh"]),
             ("Fetch and convert", ["community-box at a pinned commit,", "LibreMesh, OpenWrt, service docs"]),
             ("Licence gate", ["no licence: refused; share-alike:", "linked; attribution page added"]),
             ("Chunk", ["split at headings, ~300 tokens;", "heading path, language, URL, date"]),
             ("Embed and index", ["multilingual-e5-small, every tier;", "FTS5 + sqlite-vec"]),
             ("Add cards and facts", ["reviewed answer cards; apps,", "capacity, router table as JSON"]),
             ("Sign and version", ["one SQLite file: the knowledge pack", "pinned to its sources"])]
    y = 46
    for i, (t, ls) in enumerate(steps):
        d.box(30, y, 380, t, ls, h=72)
        if i < len(steps) - 1: d.line(f"M220 {y+72}V{y+86}")
        y += 86
    last_y = 46 + 86 * 6 + 36
    for j, (t, ls) in enumerate([("Flashable image", ["arm64 and amd64"]), ("USB kit", ["all tiers, offline"]), ("Signed delta", ["when online"])]):
        d.box(470, 250 + j * 110, 160, t, ls, h=56)
    d.line(f"M410 {last_y}H440V278H470", end=True); d.line("M440 388H470"); d.line("M440 498H470")
    d.line("M630 278H650V388H630", end=False); d.line("M650 498H630", end=False); d.line("M650 388H690")
    d.box(690, 360, 230, "Pack on the box", ["signature checked", "previous version kept"], h=68)
    d.box(940, 360, 230, "Query time", ["embed query, BM25 + vectors", "fuse, then threshold"], h=68)
    d.line("M920 394H940")
    d.box(690, 480, 230, "Community notes", ["added by admins", "cited as your notes"], h=68)
    d.box(940, 480, 230, "Web chunks", ["temporary, allowlisted", "site and date named"], h=68)
    d.line("M920 514H930V412H940")
    d.line("M1055 480V428")
    d.box(690, 60, 480, "Review queue", ["traces grouped by frequent question · web pages used · feedback button", "curators approve new cards and sources"], h=68)
    d.line("M1180 514H1186V94H1170"); d.lbl(1182, 250, "pages used", "end")
    d.line("M690 94H410"); d.lbl(550, 86, "approved cards and sources")
    d.line("M1055 360V128"); d.lbl(1063, 250, "traces", "start")
    return d

# ---------------------------------------------------------------- 4. playbook
def playbook():
    d = D("pb", 1200, 560, "Every change runs through the same checked, confirmed and reversible path")
    xs = [20, 254, 488, 722, 956]
    row1 = [("Chosen", ["by router or a button"]), ("Role check", ["admin for R1 and R2"]), ("Preconditions", ["RAM, disk, model, internet"]),
            ("Ask the blanks", ["typed slots, one at a time"]), ("Read plan aloud", ["what, cost, time, undo"])]
    for x, (t, ls) in zip(xs, row1): d.box(x, 40, 214, t, ls, h=56)
    for i in range(4): d.line(f"M{xs[i]+214} 68H{xs[i+1]}")
    d.box(254, 140, 214, "Explain instead", ["who can do it, how to ask"], h=56, cls="bw")
    d.box(488, 140, 214, "Say what is missing", ["nothing has changed"], h=56, cls="bw")
    d.line("M361 96V140"); d.lbl(369, 122, "not admin", "start")
    d.line("M595 96V140"); d.lbl(603, 122, "fails", "start")
    d.dia(1063, 250, 110, 36, "Yes? R2: + code")
    d.line("M1063 96V214")
    d.box(956, 330, 214, "Cancelled", ["nothing runs"], h=56, cls="bw")
    d.line("M1063 286V330"); d.lbl(1071, 312, "no", "start")
    d.box(700, 222, 200, "Snapshot", ["R2 only: config backup"], h=56)
    d.line("M953 250H900"); d.lbl(926, 242, "yes")
    d.grp(180, 200, 480, 110, "Step loop, idempotent")
    d.box(196, 236, 140, "check", ["already done?"], h=56, cls="b2")
    d.box(350, 236, 140, "apply", ["one change"], h=56, cls="b2")
    d.box(504, 236, 140, "verify", ["did it work?"], h=56, cls="b2")
    d.line("M336 264H350"); d.line("M490 264H504")
    d.line("M700 250H660")
    d.box(20, 222, 140, "Done", ["all steps verified"], h=56)
    d.line("M180 250H160")
    d.box(330, 360, 214, "Roll back", ["undo steps in reverse"], h=56, cls="bw")
    d.line("M574 310V388H544"); d.lbl(582, 350, "verify fails", "start")
    d.box(20, 360, 214, "Report plainly", ["what failed, nothing lost"], h=56)
    d.line("M330 388H234")
    d.box(20, 470, 1150, "Journal", ["every state, who confirmed, what changed · admins read it · remote helpers see it during a help session"], h=60)
    return d

# ---------------------------------------------------------------- 5. libremesh
def mesh():
    d = D("mesh", 1200, 360, "From a plan to a working mesh, the person acts and the box guides and checks")
    cols = ["Plan", "Buy", "Get firmware", "Flash", "Discover", "Configure", "Check"]
    person = [["Answers: houses,", "distance, power,", "budget"], ["Buys the 2", "pinned router", "models"], ["Connects router", "to the box", "by cable"],
              ["Follows photo", "steps, answers", "yes or no"], ["Powers router", "at its spot"], ["Says yes plus", "the code (R2)"], ["Asks: is the", "school connected?"]]
    box = [["Drafts nodes,", "models, places,", "shopping list"], None, ["Serves the right", "LibreMesh image", "and checksum"],
           ["Checks what it", "can; TFTP if", "recovery needed"], ["Finds the node", "at thisnode.info"], ["Sets name, SSID", "and key, ubus", "or SSH"], ["Reads neighbours", "and signal,", "read-only"]]
    x0, w, g = 140, 138, 14
    d.add('<text class="gt" x="20" y="118">Person</text><text class="gt" x="20" y="250">Box</text>')
    for i, c in enumerate(cols):
        x = x0 + i * (w + g)
        d.add(f'<text class="t" x="{x+w/2}" y="40" text-anchor="middle">{i+1}. {esc(c)}</text>')
        d.box(x, 60, w, "", person[i], h=100, center=True)
        if box[i]: d.box(x, 200, w, "", box[i], h=100, cls="b2")
        if i < len(cols) - 1:
            d.line(f"M{x+w} 110H{x+w+g}")
            if box[i] and box[i+1]: d.line(f"M{x+w} 250H{x+w+g}")
        if box[i]: d.line(f"M{x+w/2} 160V200", start=True)
    d.lbl(600, 340, "Each box step is a playbook: R0 checks run freely; configuring a node is R2 (confirmation, code, snapshot).")
    return d


SVG_STYLE = """<style>
text{font-family:Inter,Helvetica,Arial,sans-serif;fill:#10131a}
.t{font-size:13px;font-weight:600}.s{font-size:11.5px;fill:#4a5160}.s.ink{fill:#10131a}
.gt{font-size:13px;font-weight:600;fill:#4a5160}
.lbl{font-size:11px;fill:#4a5160;paint-order:stroke;stroke:#fff;stroke-width:4px;stroke-linejoin:round}
.b{fill:#fff;stroke:#6b7280;stroke-width:1.2}.b2{fill:#fff;stroke:#0b4f8a;stroke-width:1.2}
.bw{fill:#fbefef;stroke:#c1121f;stroke-width:1.2}.grp{fill:#f4f5f7;stroke:#c9ccd3}
.core{fill:#eaf2fa;stroke:#0b4f8a;stroke-width:2}.ln{fill:none;stroke:#6b7280;stroke-width:1.3}
.ln.net{stroke:#c1121f;stroke-dasharray:5 4}.mk{fill:#6b7280}.mkn{fill:#c1121f}
</style>"""

def standalone(d):
    s = d.svg()
    s = s.replace('<svg class="d" ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    s = s.replace('<defs>', f'<rect x="0" y="{d.y0}" width="{d.w}" height="{d.h-d.y0}" fill="#ffffff"/>' + SVG_STYLE + '<defs>', 1)
    return s

def write_svgs(outdir):
    import os
    os.makedirs(outdir, exist_ok=True)
    for name, f in [("system", system_map), ("turn", turn), ("knowledge", knowledge), ("playbook", playbook), ("mesh", mesh)]:
        open(f"{outdir}/{name}.svg", "w").write(standalone(f()))

if __name__ == "__main__":
    out = {k: f().svg() for k, f in [("sys", system_map), ("turn", turn), ("kn", knowledge), ("pb", playbook), ("mesh", mesh)]}
    for w in WARN: print("WARN", w, file=sys.stderr)
    tpl = open(sys.argv[1]).read()
    for k, v in out.items(): tpl = tpl.replace("{{" + k + "}}", v)
    open(sys.argv[2], "w").write(tpl)
    print("ok", len(tpl))
    write_svgs("docs/diagrams")
