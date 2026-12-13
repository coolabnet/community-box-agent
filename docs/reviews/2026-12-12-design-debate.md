# Design review debate — Codex GPT-6.3-Astra × Claude Opus 5.5

Date: 2026-12-12 · Input: SPEC.md v0.2 + ADRs 0001–0010 · Effort: Codex medium, Opus high · Mode: 2 rounds (independent, then cross-examination) · Orchestrated from the Hermes default profile.

Historical references below refer to the v0.2 tree at commit `04061bc`.

Verdicts: Round 1 Codex 7 BLOCKER / 13 MAJOR / 4 MINOR · Opus 4 BLOCKER / 10 MAJOR / 7 MINOR.
Round 2 cross-exam: Opus 18 AGREE / 6 PARTLY / 0 DISAGREE; Codex 11 AGREE / 9 PARTLY / 1 DISAGREE (mesh.svg already specifies the box↔router flashing cable — the gap is the model-specific procedure, not hardware). Codex retracted 2 findings and downgraded 2 after checking the diagrams.

**Joint verdict: conditional go for M0; no unconditional go for M1 under spec v0.2.** The architecture's foundation (deterministic core, playbooks, local knowledge) is sound; the gaps are unresolved operational contracts and gates that promise more than the mechanisms establish.

## Consensus findings (agreed by both reviewers)

### BLOCKER-class

1. **No crash-recovery contract.** Step idempotency (ADR 0004) does not survive "the change succeeded and cut off the router, then the box lost power". The runner needs a durable state machine (`PREPARED → CONFIRMED → APPLYING → VERIFYING → COMPLETED` + `OUTCOME_UNKNOWN` / `RECOVERING` / `ROLLING_BACK` / `HUMAN_REQUIRED`), reconciliation against real device state, and recovery instructions a champion can follow without logs.
2. **Network under construction = control channel.** No specified topology for reaching a node while the mesh is rebuilt, no stable node-identity verification (`thisnode.info` proves nothing about which physical router you talk to), and mesh-credential changes can sever the management path. Fix: permanent management path independent of mesh config, kit includes USB-Ethernet, timed auto-revert for disruptive changes; the two-node physical topology is a first-class test fixture.
3. **Authority contradiction.** ADR 0001 says the model only phrases; SPEC:116 says it "can choose a playbook and fill its blanks". Fix: one authority contract — models produce untrusted proposals; only the core validates inputs, resolves targets and authorizes; the executor re-validates. Drop the T2 loop from the pilot scope.
4. **Confirmations not bound to operations.** A delayed Telegram "yes" or a re-asked question can authorize the wrong operation; the sticker pairing code is static and grants admin forever. Fix: single-use approvals bound to an immutable operation record (actor, target, params, state version, non-wall-clock expiry); rotating one-time pairing; physical button press as proof of presence for R2; admin recovery path defined.
5. **Grounding checker cannot verify truth.** Token-overlap passes negations ("unplug before" → "do not unplug before"), computed J2 numbers always fail, translations change number formats. The "cannot add facts" claim (ADR 0003) must be removed. Fix: physical/numerical/compatibility answers only from cards, structured facts and templates; writer limited to low-consequence explanation (J1/J6); J2 becomes a deterministic calculator + facilitator-reviewed draft.
6. **Offline interaction bootstrap.** getUserMedia, service workers and WebCrypto device keys all need HTTPS; both cert options degrade offline. Plus Android captive-portal behaviour on a no-internet hotspot, cellular-over-Wi-Fi routing breaking `ajuda.lan`, and Private DNS bypass. Fix: M0 tests real phones; box-side voice (USB speakerphone + button) as the candidate primary; complete button-only path; HttpOnly session cookie instead of WebCrypto key.
7. **Nothing survives power loss.** SD card + Docker overlay2 + clock reset on every outage. Fix: recovery guarantees specified (read-only rootfs or A/B slots, separate data partition, SQLite WAL, boot-ID/monotonic sequence for ordering instead of wall clock, RTC cell, resume-and-tell-the-user flow). Storage technology chosen against those guarantees.

### MAJOR-class (agreed)

- Gates run on 4GB/T0 but the field runs 8GB/T1 — gate the field profile; 4GB is a lab floor test.
- Hermes-as-model-endpoint lacks delivery semantics (event IDs, dedupe, ordering, history separation). Needs a versioned authenticated turn API with an envelope; M0 must demo duplicate/replay/malformed-identity cases.
- Flashing is not reversible but sits in R2 — success criterion "0 non-reversible runs" fails by design. Split risk classes by recovery capability (R2 config-change vs R2-H guided-irreversible flashing with proven recovery demo).
- Evals leak: E2 trains the classifier and gates it; E1 sets its own threshold; zero-failure on 60 samples ⇒ ~4.9% upper bound. Held-out splits, E4 as a G2 gate, gate on p90 not median.
- KVM remote help contradicts the playbook-only privilege model — separate diagnostics / read-only / exceptional maintenance capabilities with expiry and revocation.
- Offline service install ≠ container healthy: bundles need init data, content fixtures, first-user provisioning, storage headroom; acceptance = a teacher can use it.
- R0 describes mutation risk, not confidentiality — visitor access model, trace consent and voice-audio retention unspecified.
- Chat-completions transport can't carry buttons/photos/proactive messages; Telegram bots never see phone numbers (enrol by `user_id` via one-time code); "speech after first sentence" bypasses the checker (speak only validated sentences: `{cited_chunk_ids, sentences[]}` schema); T0 token budget (300 prompt + 3×300 chunks) leaves nothing for the question itself; the "T1/T2 serves the model" risk mitigation contradicts the v1 exclusion of multi-box clusters.

## Owner decisions (recorded 2026-12-12)

| Decision | Owner's answer | Consequence |
| --- | --- | --- |
| Date vs scope | Dates are provisional — speculation for now | Roadmap becomes capability-ordered, not calendar-bound; the pilot gate is the champion essential-journey test, not a date |
| Preflashed routers / prepared phone / facilitator visit | **No — the champion must do everything with the assistant's guidance** | Raises recovery, bootstrap and guided-flashing contracts from "nice mitigation" to hard requirements; guided flashing must be validated with a representative user on the exact router revision |
| Field hardware | Pi 5 8GB (T1) in the field; 4GB stays as lab-only floor test | Release gates run on the field profile; T0 compatibility measured, not field-gated |
| Telegram / Hermes | Keep in M0 as an experiment with a hard go/no-go | M0 defines the turn-API contract (identity, event id, dedupe, ordering); if the full channel contract fails, fall back to a native adapter before M1 |

## Joint top-5 changes before M1

1. **Execution & approval contract** — durable workflow state machine, dialogue state separate from workflow state, model-proposes/policy-authorizes, single-use op-bound approvals, presence proof for R2.
2. **Physical topology as spec artifact** — management path independent of mesh, node identity verification, cable flashing procedure per router revision, timed auto-revert; topology is a CI test fixture.
3. **Offline client bootstrap decided on real hardware** — one voice transport, complete button-only path, Android hotspot behaviour tested, clock via RTC/boot-ID.
4. **Grounding honesty** — operational content only from reviewed sources; validate-before-speech; checker-failure fallback in the user's language or abstain; remove the "cannot add facts" claim.
5. **Frozen pilot profile + capability-ordered plan** — 8GB, one language, one router revision, one complete service bundle; vertical slice (boot → pair → install → power-cut recovery) first; held-out evals; E4 gate; defer T2 loop, cross-box serving, amd64, SearXNG, pack deltas.

Codex's go/no-go criterion, adopted as the pilot gate: **a representative champion completes the essential journey on the actual field hardware, without internet, including recovery from an unexpected interruption — with no facilitator visit.** Under the champion-solo constraint this gate is the whole pilot thesis.

The full round 1 and 2 transcripts were temporary session artifacts and are not included in this repository. This document preserves the findings, verdicts and owner decisions.

## v0.3 convergence loop (2026-12-12, after this debate)

Opus 5.5 drafted spec v0.3 (SPEC.md rewrite, ADRs 0001–0010 amended, new ADRs 0011–0018, diagrams.py + template rewritten, page and SVGs regenerated). Codex GPT-6.3-Astra then review-gated it:

- Round 3 (draft review): 11 MUST-FIX / 5 NICE — REJEITA. Render clean (byte-identical re-run).
- Fix pass 1: 16/16 applied (owner defaults accepted: G2 runs twice — second run during M3, immediately after the image and pack are final; new `FAILED` end state closed by an admin at the box; fresh yes to resume a paused run; event ids 7 d, opted-in transcripts ≤ 90 d, ≤ 2 retries per step, 3 recovery attempts before asking for a person).
- Round 4 (verify): 11 PASS / 5 FAIL — voice-as-authenticator gap, retry-vs-rollback table conflict, outbox exactly-once claim, G2 roadmap placement, feedback-report retention.
- Fix pass 2: 5/5 applied + R2-H diagram label corrected (cable recovery, then a new run with a new yes).
- Round 5 (verify): 6 PASS / 0 FAIL — **VERDICT: APROVA**.

Result: spec v0.3 merged. M0 may proceed. M1 acceptance requires the power-cut-tested vertical slice. Failed-flash recovery is required in M2, and the offline champion journey and buttons-only rehearsal gate the field pilot in M3.

## Consistency audit (2026-12-12, after v0.3)

GPT-6.3-Astra audited all docs for cross-document consistency: 12 MUST-FIX + 7 NICE found (post-review drift between SPEC, ADRs, diagrams and the architecture page; duplicate contract text risking future drift). All 19 applied (Opus drafted most; Astra finished C-18 and the final caption after the Opus weekly limit) and verified by Astra: 19/19 PASS. Canonical-text rule adopted: the SPEC holds the detailed contract; ADRs keep rationale + invariants and point at SPEC sections. Historical references in this record refer to the v0.2 tree at commit `04061bc`.
