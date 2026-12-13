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
    d = D("sys", 1240, 1010, "Models propose, policy authorizes, the executor acts; a durable workflow records every change", y0=50)
    d.grp(250, 60, 680, 930, "Community Box · Pi 5 8GB field profile · works offline")
    # people
    d.box(20, 100, 200, "Visitor's phone", ["box Wi-Fi", "public answers only"], h=70)
    d.box(20, 200, 200, "Admin's phone", ["session cookie after pairing", "confirms R1"], h=70)
    # interaction adapters
    d.box(270, 100, 190, "Web chat", ["text and big buttons", "plain HTTP, cookie", "voice if M0 picks phone"], h=86)
    d.box(480, 100, 220, "Box voice and button", ["USB speakerphone", "push to talk", "VAD, Parakeet, Piper"], h=86)
    d.box(720, 100, 190, "Telegram adapter", ["Hermes or native", "chosen at gate G1"], h=86)
    # core
    d.grp(260, 214, 660, 642, "Agent core · models propose, policy authorizes, the executor acts", cls="core")
    d.box(270, 254, 640, "Conversation state machine", ["dialogue state only · rules, then TF-IDF router · pause, repeat, stop, help at any time"], h=70, cls="b2")
    # answer side (left)
    d.box(270, 350, 190, "Knowledge service", ["1 answer cards, templates", "2 facts and live state", "3 pack: FTS5 + sqlite-vec", "community store, local docs"], h=102, cls="b2")
    d.box(270, 478, 190, "Models (localhost)", ["STT, embedder, writer", "Qwen3.5 2B, 8K context", "output is untrusted"], h=86)
    d.box(270, 590, 190, "Grounding checker", ["checks every sentence", "only checked ones spoken", "fails: card or a person"], h=86, cls="b2")
    d.box(270, 702, 190, "Data partition", ["read-only root, A/B slots", "workflow state, journal", "community store, traces", "SQLite WAL, sync FULL"], h=102)
    # authority chain (centre)
    d.box(480, 350, 220, "Typed proposal", ["playbook id + typed inputs", "untrusted until checked"], h=70, cls="b2")
    d.box(480, 446, 220, "Policy and approval", ["roles · pairing · sessions", "single-use approval bound", "to one operation record"], h=86, cls="b2")
    d.box(480, 558, 220, "Privileged executor", ["own user; holds the keys", "re-checks the approval", "one change at a time"], h=86, cls="b2")
    d.box(480, 766, 430, "Device adapters", ["compose (service bundles) · box OS and storage", "LibreMesh node: mesh link or service cable"], h=70, cls="b2")
    # state and presence (right)
    d.box(720, 350, 190, "Online-only links", ["Telegram, when online", "signed update sync", "WireGuard for help"], h=86)
    d.box(720, 446, 190, "Presence button", ["pressed at the box", "pairing, recovery, R2, R2-H"], h=70, cls="b2")
    d.box(720, 558, 190, "Durable workflow", ["saved before each change", "PREPARED → CONFIRMED", "→ APPLYING → VERIFYING", "→ COMPLETED",
                                              "power cut: OUTCOME_UNKNOWN", "→ RECOVERING (reads device)", "→ ROLLING_BACK or", "HUMAN_REQUIRED"], h=182, cls="b2")
    # what the executor touches
    d.box(270, 880, 190, "Local docs site", ["community-box guides", "citations open offline"], h=86)
    d.box(480, 880, 220, "Service bundle", ["Kolibri + content fixture", "first user set up", "test: can someone use it?"], h=86)
    d.box(720, 880, 190, "Firmware and guides", ["pilot router revision", "checksums, photo steps", "recovery procedure"], h=86)
    # outside, right
    d.box(960, 90, 260, "Telegram user", ["enrolled by user id + code"], h=56)
    d.box(960, 180, 260, "Internet, when online", ["Telegram Bot API", "Coolab: signed updates", "Coolab coordination server,", "e.g. Headscale, for help"], h=100)
    d.box(960, 310, 260, "Remote helper", ["invited, time-limited, revocable", "1 redacted report", "2 read-only diagnostics", "3 maintenance: rare, button"], h=102)
    d.box(960, 740, 260, "LibreMesh routers", ["mesh link: box Ethernet", "service cable: USB-Ethernet", "identity: MAC + board ID + blink", "node changes auto-revert"], h=102)
    # arrows - people and adapters
    d.line("M220 135H270"); d.lbl(245, 128, "Wi-Fi")
    d.line("M220 235H246V165H270"); d.lbl(240, 190, "paired", "end")
    d.line("M365 186V214"); d.line("M590 186V214"); d.line("M815 186V214")
    d.lbl(598, 204, "turn API v1: event id, identity", "start")
    # answer side
    d.line("M365 324V350"); d.lbl(373, 341, "ask", "start")
    d.line("M365 452V478"); d.lbl(373, 469, "top chunks", "start")
    d.line("M365 564V590"); d.lbl(373, 581, "sentences", "start")
    d.line("M460 633H470V324"); d.vlbl(470, 400, "checked only")
    # authority chain
    d.line("M590 324V350"); d.lbl(598, 341, "proposes", "start")
    d.line("M590 420V446"); d.lbl(598, 437, "checked", "start")
    d.line("M590 532V558"); d.lbl(598, 549, "authorized op", "start")
    d.line("M590 644V766"); d.lbl(598, 710, "re-checked op", "start")
    d.line("M720 481H700")
    d.line("M700 601H720", start=True)
    # executor reach
    d.line("M590 836V880"); d.line("M815 836V880")
    d.line("M910 790H960"); d.lbl(935, 783, "config")
    d.line("M910 923H944V820H960")
    # internet (dashed)
    d.line("M1090 146V180", net=True); d.lbl(1098, 166, "messages", "start")
    d.line("M960 228H938V143H910", net=True); d.vlbl(950, 186, "long poll")
    d.line("M910 393H948V250H960", net=True, start=True)
    d.line("M1090 310V280", net=True); d.lbl(1098, 296, "joins tunnel", "start")
    return d

# ---------------------------------------------------------------- 2. turn
def turn():
    d = D("turn", 1200, 960, "Most turns never reach the model; when it writes, each sentence is checked before it is spoken")
    d.box(450, 16, 300, "User speaks, types or taps", ["box voice: VAD + Parakeet first"], h=56)
    d.dia(600, 132, 150, 34, "Workflow waiting for a reply?")
    d.box(900, 104, 250, "Fill the blank", ["rules: yes/no, numbers, names"], h=56)
    d.box(380, 200, 440, "Router", ["rules: greetings, menu numbers, repeat, pause, stop, help", "then calibrated TF-IDF; unsure: offer 2–3 choices"], h=70, cls="b2")
    L = [20, 252, 484, 716, 948]; W = 210; C = [x + W / 2 for x in L]
    heads = [("Answer card", ["reviewed, word for word", "voice-ready version"]),
             ("Fact tool", ["apps, router table, box state", "J2: deterministic calculator"]),
             ("Concept question", ["J1 and J6 only", "hybrid search, ≤4 T1 / ≤2 T0"]),
             ("No card or fact", ["step, number, compatibility:", "the writer never answers"]),
             ("Action request", ["becomes a typed proposal", "the model cannot run it"])]
    for i, hd in enumerate(heads):
        d.box(L[i], 320, W, hd[0], hd[1], h=70)
    # facts lane: templates, never the writer
    d.box(L[1], 420, W, "Template", ["reviewed wording, per language", "numbers straight from the data"], h=70)
    # concept lane: writer, checked sentence by sentence
    d.dia(C[2], 450, 110, 32, "Score above threshold?")
    d.box(L[2], 520, W, "Writer drafts JSON", ["cited ids first, then", "sentences[], one by one"], h=70)
    d.dia(C[2], 650, 110, 32, "Sentence passes check?")
    d.box(L[2], 730, W, "Stop the writer", ["card or template in the", "user's language, or abstain"], h=70)
    # no-source lane
    d.box(L[3], 430, W, "No source", ["say so plainly", "offer a person or helper"], h=70)
    # action lane
    d.box(L[4], 420, W, "Ask the blanks", ["typed slots, one at a time", "buttons offered"], h=70)
    d.box(L[4], 510, W, "Final policy check", ["role, risk, target, inputs,", "RAM, disk; record written"], h=70, cls="b2")
    d.box(L[4], 600, W, "Read plan aloud", ["what, cost, time, undo", "R2-H: how to recover"], h=70)
    d.dia(C[4], 715, 110, 32, "Yes? R2, R2-H: button")
    d.box(L[4], 776, W, "Durable workflow runs it", ["approval used once", "state saved before each step"], h=70, cls="b2")
    d.box(20, 878, 1160, "Only reviewed or checked words reach the user", ["cards and templates as written · writer sentences one at a time, after the check · source named · audit record kept"], h=64)
    # arrows
    d.line("M600 72V98")
    d.line("M750 132H900"); d.lbl(825, 124, "yes")
    d.line("M600 166V200"); d.lbl(608, 188, "no", "start")
    d.line("M1150 132H1172V545H1158"); d.lbl(1166, 300, "next blank", "end")
    d.line("M600 270V296"); d.line(f"M{C[0]} 296H{C[4]}", end=False)
    for i in range(5): d.line(f"M{C[i]} 296V320")
    d.line(f"M{C[0]} 390V878")
    d.line(f"M{C[1]} 390V420"); d.line(f"M{C[1]} 490V878")
    d.line(f"M{C[2]} 390V418")
    d.line(f"M{C[2]} 482V520"); d.lbl(C[2] + 8, 506, "yes", "start")
    d.line(f"M{C[2]+110} 450H{L[3]}"); d.lbl(707, 442, "no")
    d.line(f"M{C[2]} 590V618")
    d.line(f"M{C[2]} 682V730"); d.lbl(C[2] + 8, 712, "fail", "start")
    d.line(f"M{C[2]+110} 650H705V878"); d.lbl(C[2] + 112, 642, "pass: spoken", "start")
    d.line(f"M{C[2]} 800V878")
    d.line(f"M{C[3]} 390V430"); d.line(f"M{C[3]} 500V878")
    d.line(f"M{C[4]} 390V420"); d.line(f"M{C[4]} 490V510"); d.line(f"M{C[4]} 580V600"); d.line(f"M{C[4]} 670V683")
    d.line(f"M{C[4]} 747V776"); d.lbl(C[4] + 8, 765, "yes", "start")
    d.lbl(C[3] + 17, 740, "no before the first yes:", "start")
    d.lbl(C[3] + 17, 754, "nothing runs. Resumed run:", "start")
    d.lbl(C[3] + 17, 768, "no undoes, stop pauses", "start")
    d.line(f"M{C[4]} 846V878")
    return d

# ---------------------------------------------------------------- 3. knowledge
def knowledge():
    d = D("kn", 1200, 660, "Reviewed cards and facts answer first; the writer only explains, and each sentence is checked")
    d.grp(10, 10, 420, 640, "Build (CI, online)")
    d.grp(450, 10, 200, 640, "Ship")
    d.grp(670, 10, 520, 640, "On the box")
    steps = [("Sources", ["sources.yaml: URL or repo, licence,", "language, trust tier, refresh"]),
             ("Fetch and convert", ["community-box at a pinned commit,", "LibreMesh, OpenWrt, service docs"]),
             ("Licence gate", ["no licence: refuse; unmet redistribution terms: link", "attribution page added"]),
             ("Chunk and tag", ["split at headings, ~300 tokens; path,", "language, URL, date, applies-to tags"]),
             ("Embed and index", ["multilingual-e5-small, every tier;", "FTS5 + sqlite-vec"]),
             ("Add cards, templates, facts", ["reviewed cards and templates per language;", "apps, capacity table, routers as JSON"]),
             ("Sign and version", ["one SQLite file plus a manifest", "of schema and model versions"])]
    y = 46
    for i, (t, ls) in enumerate(steps):
        d.box(30, y, 380, t, ls, h=72)
        if i < len(steps) - 1: d.line(f"M220 {y+72}V{y+86}")
        y += 86
    last_y = 46 + 86 * 6 + 36
    for j, (t, ls) in enumerate([("Flashable image", ["arm64; amd64 later"]), ("USB kit", ["whole pack, offline"]), ("Whole-pack update", ["no deltas in the pilot"])]):
        d.box(470, 250 + j * 110, 160, t, ls, h=56)
    d.line(f"M410 {last_y}H440V278H470", end=True); d.line("M440 388H470"); d.line("M440 498H470")
    d.line("M630 278H650V498H630", end=False); d.line("M630 388H650", end=False); d.line("M650 374H690")
    # answer order on the box
    d.box(690, 60, 480, "Review queue", ["frequent questions from consented traces · feedback button", "curators approve new cards, templates and sources"], h=68)
    order = [("1 Answer card", ["reviewed, per language", "said word for word"]),
             ("2 Fact + template", ["apps, routers, live box state", "J2: calculator, then review"]),
             ("3 Pack search", ["for J1 and J6 explanations", "writer; each sentence checked"]),
             ("4 No source", ["say so in the user's language", "and offer a person"])]
    for k, (t, ls) in enumerate(order):
        d.box(940, 160 + 90 * k, 230, t, ls, h=68, cls="b2" if k < 2 else "b")
    d.line("M1055 228V250"); d.lbl(1063, 243, "no card", "start")
    d.line("M1055 318V340"); d.lbl(1063, 333, "no fact", "start")
    d.line("M1055 408V430"); d.lbl(1063, 423, "nothing found", "start")
    d.box(690, 340, 230, "Pack on the box", ["signature checked", "read-only; previous kept"], h=68)
    d.line("M920 374H940")
    d.line("M805 340V194H940"); d.line("M805 284H940")
    d.box(690, 430, 230, "Community store", ["notes and plans, mutable", "visible to admins by default", "kept across pack updates"], h=86)
    d.line("M920 473H930V392H940")
    d.line("M1055 160V128"); d.lbl(1063, 148, "consented traces", "start")
    d.line("M690 94H410"); d.lbl(550, 86, "approved cards, templates, sources")
    d.box(690, 560, 480, "Not in the pilot", ["allowlisted web search · pack deltas · serving a model to other boxes"], h=56)
    return d

# ---------------------------------------------------------------- 4. playbook
def playbook():
    d = D("pb", 1200, 780, "Every change is a saved workflow: approved once, applied step by step, recovered after a power cut")
    xs = [20, 254, 488, 722, 956]
    row1 = [("Typed proposal", ["from the router or a button", "the model cannot run it"]),
            ("Role check", ["role and risk class", "visitor: explain only"]),
            ("Ask the blanks", ["typed slots, one at a time", "buttons offered"]),
            ("Final policy check", ["inputs, target, RAM, disk,", "power, node identity"]),
            ("Read plan aloud", ["what, cost, time, undo", "record saved: PREPARED"])]
    for x, (t, ls) in zip(xs, row1): d.box(x, 40, 214, t, ls, h=70)
    for i in range(4): d.line(f"M{xs[i]+214} 75H{xs[i+1]}")
    d.box(254, 150, 214, "Explain instead", ["who can do it, how to ask"], h=56, cls="bw")
    d.box(722, 150, 214, "Say what is missing", ["nothing has changed"], h=56, cls="bw")
    d.line("M361 110V150"); d.lbl(369, 134, "not allowed", "start")
    d.line("M829 110V150"); d.lbl(837, 134, "fails", "start")
    d.dia(1063, 330, 110, 36, "Yes? R2, R2-H: button")
    d.line("M1063 110V294")
    d.box(956, 410, 214, "Cancelled", ["before the first yes:", "nothing has changed;", "resumed run: no undoes the", "done steps; stop pauses"], h=100, cls="bw")
    d.line("M1063 366V410"); d.lbl(1071, 392, "no", "start")
    d.box(956, 540, 214, "R2-H: flashing", ["only revisions with a proven", "recovery procedure; steps", "shown first. Failed or", "uncertain flash: no retry,", "guided cable recovery, then", "a new run with a new yes"], h=132)
    d.box(20, 295, 214, "Approval record", ["actor, target, inputs, risk", "class and state version;", "used once; ends on reboot", "or timeout (boot id + counter)"], h=100)
    # durable workflow state machine
    d.grp(250, 230, 680, 445, "Durable workflow · state saved before every side effect")
    d.box(780, 295, 140, "CONFIRMED", ["approval used once", "change lock taken"], h=70, cls="b2")
    d.box(610, 295, 140, "APPLYING", ["intent saved first", "then one change"], h=70, cls="b2")
    d.box(440, 295, 140, "VERIFYING", ["reads the device,", "not the journal"], h=70, cls="b2")
    d.box(270, 295, 140, "COMPLETED", ["all steps verified", "user told plainly"], h=70, cls="b2")
    d.box(610, 465, 140, "OUTCOME_UNKNOWN", ["power cut or lost", "link mid-step"], h=70, cls="bw")
    d.box(440, 465, 140, "RECOVERING", ["reads the real", "device state"], h=70)
    d.box(270, 465, 140, "ROLLING_BACK", ["R1/R2: undo steps", "or node auto-revert"], h=70)
    d.box(440, 585, 140, "HUMAN_REQUIRED", ["plain steps and", "photos; a person"], h=70, cls="bw")
    d.box(270, 585, 140, "ROLLED_BACK", ["nothing half-done", "user told plainly"], h=70)
    d.box(610, 585, 140, "FAILED", ["closed by an admin", "target needs repair"], h=70, cls="bw")
    d.line("M953 330H920"); d.lbl(936, 322, "yes")
    d.line("M780 330H750"); d.line("M610 330H580"); d.line("M440 330H410")
    d.line("M510 295V278H680V295"); d.lbl(595, 272, "next step; after a reboot, a new yes first")
    # VERIFYING reads wrong: three separate branches (SPEC transition table)
    d.line("M566 365V392H630V365"); d.lbl(598, 406, "R1/R2: retry,"); d.lbl(598, 419, "same boot, ≤2")
    d.line("M452 365V420H340V465"); d.lbl(444, 412, "R1/R2, retries exhausted", "end")
    d.line("M490 365V465"); d.lbl(482, 436, "R2-H: guided", "end"); d.lbl(482, 449, "cable recovery", "end")
    d.line("M530 465V365"); d.lbl(538, 455, "change found", "start")
    d.line("M690 365V465"); d.lbl(698, 420, "power cut", "start")
    d.line("M610 500H580")
    d.line("M440 500H410")
    d.line("M490 535V585"); d.lbl(482, 564, "cannot tell", "end")
    d.line("M550 585V535"); d.lbl(558, 564, "steps done", "start")
    d.line("M580 620H610")
    d.line("M340 535V585")
    d.box(20, 700, 1150, "Journal", ["every state change, who approved, what changed · admins read it · helpers see it only during a help session"], h=60)
    return d

# ---------------------------------------------------------------- 5. libremesh
def mesh():
    d = D("mesh", 1200, 530, "From a plan to a working mesh: the phone stays on the box Wi-Fi, and routers are flashed over a cable from the box")
    cols = ["Plan", "Buy", "Cable up", "Flash", "Place", "Configure", "Check"]
    person = [["Answers: houses,", "distance, power,", "budget"], ["Buys the pinned", "router model and", "revision"], ["Plugs the cable", "from the box into", "the router"],
              ["Gives yes + button", "at the box; follows", "photo steps"], ["Powers the router", "at its spot"], ["Says yes, presses", "the box button"], ["Asks: is the", "school connected?"]]
    box = [["Calculator: nodes,", "models, list; a", "facilitator reviews"], None, ["Reads model and", "revision over", "the cable"],
           ["R2-H: uploads the", "image; recovery", "mode if it fails"], ["Finds the node;", "identity: MAC +", "board ID + blink"], ["R2: name, SSID,", "key; auto-revert", "unless confirmed"], ["Reads neighbours", "and signal,", "read-only"]]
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
    d.lbl(600, 332, "Each box step is a playbook: checks are R0; flashing is R2-H; configuring a node is R2 with auto-revert.")
    # topology during setup
    d.add('<text class="gt" x="20" y="368">Topology during setup: the phone stays on the box Wi-Fi; the box reaches routers by cable or over the mesh</text>')
    d.box(20, 395, 170, "Phone", ["box Wi-Fi only", "never joins a router"], h=70)
    d.box(280, 380, 220, "Box (Pi 5 8GB)", ["own Wi-Fi: management path", "built-in Ethernet: mesh link", "USB-Ethernet: service cable"], h=100, cls="b2")
    d.box(600, 380, 220, "Router being flashed", ["stock firmware, on the cable", "identity read: MAC, board", "recovery mode if a flash fails"], h=100)
    d.box(920, 380, 250, "Mesh nodes", ["first node: wired to the box", "changes auto-revert unless", "the box confirms them", "identity: MAC + board ID + blink"], h=100)
    d.line("M190 430H280", start=True); d.lbl(235, 423, "box Wi-Fi")
    d.line("M500 415H600"); d.lbl(550, 408, "service cable")
    d.line("M820 430H920"); d.lbl(870, 423, "flashed")
    d.line("M390 480V505H1045V480"); d.lbl(720, 498, "mesh link: the box's own Ethernet")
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
