# Community Box Agent — spec and roadmap

Status: draft v0.3 · December 12, 2026 · Decision records: [docs/adr](adr/) · Visual companion: [architecture.html](architecture.html) · Review behind this version: [design debate](reviews/2026-12-12-design-debate.md)

## Summary

Community Box Agent is a local-first assistant on a Raspberry Pi 5 8GB. It helps people with little digital experience plan and start a LibreMesh network and a community server by talking to their own box, by voice, text or buttons, in Portuguese, Spanish or English. The core idea: **models propose, the core decides.** Reviewed answer cards, structured facts and templates give every physical step, number and compatibility answer. A small writer model only explains concepts, and only sentences that pass a check are spoken. Every change runs through a tested playbook as a saved workflow, so after a power cut the box can say what happened and guide recovery. Router flashing (R2-H) is irreversible. The champion sets everything up alone with the assistant. The pilot starts when a representative champion passes that journey test, not on a fixed date.

## Decisions taken

| Area | Decision |
| --- | --- |
| Field box | Raspberry Pi 5 8GB with the T1 profile. Release gates run on it. A Pi 5 4GB (T0) is a lab-only floor test, measured but not gated. |
| Authority | Models only transcribe, embed, phrase and suggest. A suggestion is untrusted. The policy service authorizes, and a separate privileged executor checks again before it acts. No agent loop in the pilot. |
| Changes | Only allowlisted playbooks act, as durable workflows. Each approval is single-use and bound to one operation record, and only one confirmation is open at a time. R2 and R2-H also need a press of the button on the box. |
| Answers | Physical steps, numbers and compatibility come only from cards, structured facts and templates. The writer model only explains concepts and services (J1, J6). Only checked sentences are spoken. |
| Interfaces in v1 | Web chat with text and big buttons on the box Wi-Fi. One voice transport, chosen in M0 on real phones; box-side voice is the lead candidate. Telegram when online, through Hermes or a native adapter (decided at gate G1). WhatsApp after the pilot. |
| Languages | pt-BR, es and en in v1. The pilot ships one language, chosen with the community. Bahasa Indonesia and Hindi come later as language packs. |
| No source found | Say so plainly in the user's language and offer a person. Allowlisted web search comes after the pilot. |
| Corpus | Community Box docs, LibreMesh and OpenWrt docs, docs for each installable service, curated community-network resources. Community notes live in a separate store, not in the signed pack. Live box state comes from tools and is not indexed. |
| Physical setup | The box keeps its own Wi-Fi as the management path for the phone. Routers are flashed over a cable from the box (USB-Ethernet adapter in the kit). R2 configuration changes revert on their own unless the box confirms them. A new mesh key moves every node in one migration. |
| Recovery | Read-only system with A/B slots, a separate data partition, SQLite in WAL mode, an RTC cell, and a box that resumes and tells the user what happened. |
| Distribution | arm64 image plus a USB kit with models, firmware, the service bundle and whole knowledge packs. amd64 images and pack deltas come after the pilot. |
| LibreMesh scope | Plan (calculator plus a reviewed draft), one router model and revision, firmware served offline, cable flashing, node setup with auto-revert |
| Service layer | Plain Docker Compose, wrapped as service bundles with content, first-user setup and a "can someone use it" test |
| People | The champion does everything with the assistant: no preflashed routers, no prepared phone, no facilitator visit at setup. Facilitators review J2 plans and help remotely. Any member can ask questions. |
| Models | Off-the-shelf models plus routing first. A LoRA only for a measured error class, with consent and a held-out test set. |
| Admin identity | Pairing at the box after a button press, with a one-time code the box shows or speaks (see [open decision 1](#open-decisions) for dot-count pairing), then an HttpOnly session cookie. Telegram admins are enrolled by user id with a one-time code. Telegram can start a change but never approve it. |
| Pilot | About 6 weeks in the field, then trace review. It starts when the champion journey test passes. All dates are estimates. |
| Code home | New repo `coolabnet/community-box-agent`. community-box stays the docs site and corpus source. |

## Open decisions

Each item has a default the build follows until someone decides otherwise. Decisions 1, 3, 4 and 5 block gate G1.

1. **Admin identity and recovery.** Default: the first admin presses the button on the box. The box then gives a fresh 6-digit code on every output it has: large on a screen if one is plugged in, and spoken if it has a speaker. The person taps it in on big number buttons. If the box has neither, or the person cannot see or hear the code, the phone shows 2 to 5 dots and the person presses the box button that many times. So pairing never depends on the voice transport. The code or dot count works once, for a few minutes, and the phone gets an HttpOnly session cookie. A printed code never grants admin. Admin recovery: three presses on the button start a new pairing. The recovery is journaled and existing admins are told. So physical access to the box means admin rights. Confirm that the community accepts this, and name who restores a champion who is locked out.
2. **WhatsApp route.** Not on the G1 or pilot critical path. Default, accepted: WhatsApp comes after the pilot, through Hermes Relay or a Coolab-hosted relay, once someone owns the Meta business account.
3. **Pilot router.** Default: one router model and one hardware revision, picked from the LibreMesh firmware selector list and the community-box router guide, that partners can buy in Brazil. Its recovery procedure must be proven before the pilot. A spare router per kit is advised if the budget allows. Who picks?
4. **Pilot site, language, champion and phone.** Which community, which language, who is the champion, and which phone model do they own? This sets the cards, recordings and phone tests.
5. **Who curates.** Who approves cards, templates, corpus documents, playbooks and release signatures: Coolab, LocNet, or each community?
6. **Licences in the image.** LFM3 uses the custom LFM 1.0 licence. Some Piper voices are personal or non-commercial only. Default: ship only Apache/MIT/CC-BY models and voices in the public image, and keep the others as opt-in downloads. So T1 defaults to Qwen3.5 2B, and LFM3-1.7B-hermes is opt-in. A source whose licence does not allow redistribution, or whose share-alike terms the pack cannot meet, is linked rather than copied.
7. **Traces, voice and visitor data.** Default: the box keeps structured audit records (route, card, playbook, check result, latency) with no transcript. Transcripts are kept only for people who opt in, until a curator reviews them and at most 90 days. Audio is deleted after transcription. Visitors see public answers only. Traces leave the box only with written community consent, after personal data is removed. Confirm that this matches Coolab policy.
8. **Who may use Telegram.** Default: only people an admin enrols by user id. Anyone else, and any message with missing or malformed identity, is rejected. In the pilot, Telegram can ask, check status and start a proposal, but the yes for any change comes from a paired admin at the box (see Roles). Should the bot be open to anyone who finds it?
9. **Pilot hardware. Resolved 2026-12-12:** Pi 5 8GB (T1) is the field configuration and the release-gate target. One 4GB box stays in the lab as the floor test.

## Users and jobs

The main user is a **local champion** with low digital literacy who has a box, a phone and a few routers. They are not expected to know what an IP address is. They set up alone with the assistant: no preflashed routers, no prepared phone, no facilitator visit. Facilitators and remote allies help only from a distance.

| Job | Example request | Pilot |
| --- | --- | --- |
| J1 Learn a concept | "What is a mesh network?" | Yes: cards first, then the writer with checked sentences |
| J2 Design the network | "We have 40 houses and a school, what do we need?" | Yes: guided interview, a calculator, then a draft that a facilitator reviews before anyone buys |
| J3 Flash the first router | "I bought the router, what now?" | Yes, for 1 router model and revision, over a cable from the box (R2-H) |
| J4 Add and check mesh nodes | "Is the router at the school connected?" | Yes: find, check identity, name, set the mesh SSID and key with auto-revert |
| J5 Install a service | "I want a library for the school" | Yes: 1 complete bundle (Kolibri with content). Other bundles come after the pilot, unless the frozen pilot profile is formally revised and retested. |
| J6 Understand a service | "How do teachers upload videos?" | Yes, from cards and the service docs |
| J7 Health and fixes | "The internet is slow" | Read-only checks only |
| J8 Ask for help | "Call someone" | Yes: a redacted summary, then read-only remote diagnostics |
| J9 Backups and updates | "Save our files" | After the pilot |

**Pilot gate.** A representative champion completes the essential journey on the field hardware, without internet, including recovery from an unexpected interruption, with no facilitator visit. The essential journey: first boot, pairing, flashing and placing 2 routers, a working 2-node mesh, 1 service bundle installed, and a community member using it. The same journey must also pass once with buttons only: no audio, no keyboard and no prepared phone. This test, not a date, starts the pilot.

**Pilot success criteria** (measured during and after the field pilot; they judge the pilot and are not release gates, see Evaluation)

- Each pilot community completes the essential journey with at most 1 remote intervention and no site visit.
- E1 for the pack in use at the end of the pilot, on the frozen set in the pilot language, with the E1 definitions in Evaluation: correct-answer rate at least 80%, citation precision at least 95%, and 0 unsupported answers. Each figure is reported separately.
- 0 changes without a valid single-use approval.
- 0 R1 or R2 runs left changed but unverified: each one completes, is rolled back or reverts on its own, and the box tells the user which.
- R2-H (flashing) is counted on its own: every failed flash ends in the proven recovery procedure, and 0 routers are lost without a recovery path.
- On the field profile, p90 time from the end of speech to the first spoken words: 6 s or less for cards and templates, 20 s or less for writer answers. A fixed "one moment" sound plays within 1 s.

**Pilot profile (frozen):** Pi 5 8GB, arm64, one language, one router model and revision, one service bundle, one voice transport, the box Wi-Fi as the management path.

**Not in v1:** voice in Indigenous languages, open-ended agent actions, exposing services to the internet, clusters of several boxes, fine-tuning before the pilot, managing services outside the catalog. **After the pilot:** the T2 agent loop, serving a model to other boxes, amd64 images, web search, pack deltas.

## Architecture

![System architecture: models propose, policy authorizes, the executor acts](diagrams/system.svg)

The core has one authority chain:

1. **Interaction adapters** (web chat, box voice, Telegram) turn input into turns through one versioned turn API. They carry words and button presses, nothing else.
2. The **conversation state machine** holds the dialogue state: what was asked, which choices are on screen. It routes each turn and can produce a **typed proposal**: a playbook id plus typed inputs. Model output can fill a proposal, but a proposal is untrusted.
3. The **policy and approval service** checks the role, the risk class, the inputs and the target. It writes an immutable operation record and collects the approval for that record.
4. The **privileged executor** runs as its own system user. Only it holds the Docker socket, the router keys and the update keys. It checks the approval again before every run, then acts through **device adapters**: Compose, LibreMesh nodes and the box OS.
5. The **durable workflow state machine** sits next to the executor. It saves each run's state before every side effect, so a run can be reconciled after a crash.

Knowledge sits on the answer side: cards, facts, templates and the pack. The writer model and the grounding checker sit there too. Nothing on the answer side can reach the executor. A writer reply that contains a valid playbook id and plausible inputs still cannot start or change an operation.

## How a turn works

![How one turn is answered](diagrams/turn.svg)

**Two kinds of state.** Dialogue state (the last question, the choices on screen) is short-lived. Workflow state (which step of which run, what the device looked like) is saved on disk and owned by the workflow engine. Losing the dialogue never loses the workflow.

**Routing.** Rules come first: greetings, yes/no, menu numbers, and answers to the question a workflow just asked are matched without any model. Global intents work at any time: pause, resume, repeat, explain, correct, back, status, cancel and help. What the rules miss goes to a calibrated TF-IDF classifier. If it is unsure, the agent offers two or three choices.

**What "stop" means depends on the phase.** Before the first yes, nothing has changed, so the run is cancelled. During an R1 or R2 step, the box finishes or undoes that step and then pauses, and it says how long that takes. During an R2-H flash, it waits for completion or guided recovery before pausing. During a physical step, it pauses and keeps the next instruction. Stopping the conversation never silently cancels a running change. After any pause, the box resumes with one short sentence about the last verified state, and asks for a new yes before the next change.

**Writer budget.** Token counts use the serving model's own tokenizer. On the field profile the writer sees at most about 2,000 tokens: a fixed prompt of about 300 tokens (cached), up to 300 reserved for the question and dialogue state, and up to 4 chunks. If they do not fit, the lowest-ranked chunk is dropped whole, never cut. The T0 lab floor gets 1,200 tokens and 2 chunks.

**Speaking.** Cards and templates are spoken as written. Writer answers are spoken sentence by sentence, and only after each sentence passes the check (see Knowledge and grounding). While the box works, a fixed sound says "one moment".

## Hardware tiers and model budget

Every tier runs the same code. A tier profile picks the models, the context size and which models stay loaded. Every figure below is an estimate for M0 to measure on real hardware. None is a field result yet.

| Tier | Hardware | Role | Writer model | Context | Voice |
| --- | --- | --- | --- | --- | --- |
| T1 field profile | Pi 5 8GB | Pilot field box, release gates | Qwen3.5 2B Q4_K_M (\~1.3 GB). LFM3-1.7B-hermes merged is an opt-in download (LFM licence). | 8K | STT and writer both resident |
| T0 lab floor | Pi 5 4GB | Nightly lab test, measured, not gated | Qwen3.5 0.8B Q4_K_M (\~0.5 GB) | 4K | Parakeet unloads when idle under memory pressure |
| T2 | Intel NUC, GMKtec K11 | After the pilot | 4–9B model (Gemma 4 E4B candidate, licence to check) | 16–32K | All resident |

Embeddings are the same on every tier: multilingual-e5-small int8 (\~120 MB) plus SQLite FTS5 BM25, so one knowledge pack serves every box. ZimaBoard and N95/N100 boards can run T1 later, after their own gates.

**Field memory plan (Pi 5 8GB, about 7.6 GB usable, all estimates).** OS and Docker 0.6 GB, agent core and executor 0.2 GB, writer with 8K cache 1.8 GB, Parakeet 0.7 GB, Piper 0.1 GB, e5-small 0.15 GB, Hermes gateway 0.25 GB (only if Hermes passes G1), and a fixed 1.0 GB reserve for recovery, control and install peaks. That leaves about 2.8 GB for community services with Hermes, or about 3.05 GB without it (the native adapter fits in the core's 0.2 GB). **Admission control:** an install, a model load or a new visitor session starts only if the reserve stays free. If memory runs short, the writer stops first, and the deterministic path (cards, templates, buttons, workflows) keeps working. Swap is zram only, never on the boot disk.

**Kit hardware.** Pi 5 8GB, official power supply, RTC battery cell, USB-Ethernet adapter with a short service cable, and a big push button with a light that shows what a press will do. If M0 picks box-side voice, a USB speakerphone too. M0 picks the boot disk (SD card, NVMe or USB SSD) by power-cut tests against the recovery guarantees below.

**Serving:** llama.cpp `llama-server`, built native (`GGML_NATIVE=ON`, `GGML_BLAS=OFF`), merged GGUF with no runtime LoRA, n-gram speculative decoding off, prompt caching on. These are the settings proven in local-hermes. The model listens on localhost only. The core sends a short, fixed system prompt, so the KV prefix cache is reused on every turn.

## Knowledge and grounding

No answer reaches the user without a source the box can show. The checker helps, but it cannot prove that a sentence is true. So the rule depends on what the answer could break.

| Question type | Where the answer comes from |
| --- | --- |
| A physical step ("unplug it first") | Reviewed cards and playbook templates only |
| A number or a quantity | Structured facts and deterministic calculators, phrased by templates |
| Compatibility ("does this router work?") | The router table and `applications.json`, phrased by templates |
| Live state ("is the school node up?") | Read-only tools, phrased by templates |
| A concept or how a service works (J1, J6) | Cards first, then the writer, with each sentence checked |
| Anything else | "I don't have a source for that", then a person |

![Knowledge pipeline from build to offline answers](diagrams/knowledge.svg)

**The layers, in order.**

1. **Answer cards.** Short, reviewed, plain-language answers to the most common questions (target 150 in the pilot language), each linked to its source. A card match is answered word for word, with no model call. Cards carry a voice-ready version: short sentences, no URLs or symbols.
2. **Structured facts and templates.** Data that already exists as data is queried as data: `applications.json` (apps, resources, offline status), hardware capacity, a router table built from the LibreMesh firmware selector and the OpenWrt Table of Hardware, and live box state. Reviewed templates in each language turn facts into sentences, so numbers come straight from the data. The community-box build exports its TypeScript data as JSON, so the agent and the website read the same data.
3. **Document retrieval, for explanations only.** Hybrid search over chunks: SQLite FTS5 (BM25) plus vectors in sqlite-vec, fused by reciprocal rank. Chunks carry "applies to" tags (router model and revision, LibreMesh release, service version), and a chunk that does not apply is filtered out before ranking. If the top score is below a threshold tuned on the tune split, the answer is "I don't have a source for that."
4. **After the pilot: allowlisted web.** A local SearXNG over curated sites, only when online and after the user agrees. Pages used go into a review queue.

**J2 network plan.** A deterministic calculator turns the interview answers (houses, distances, obstacles, power, budget) into quantities, candidate layouts and a shopping list, using the router table and the `mesh-network-basics` and `router-selection-guide` docs. The output is a draft. It lists the known facts, the missing observations and the assumptions. A facilitator reviews it before anyone buys equipment.

**Writing a checked explanation.** The writer gets only the top chunks and a grammar-constrained JSON output: `{cited_chunk_ids, sentences[]}`. The cited ids come first, so the checker knows the sources before any sentence arrives. If that list is empty, or names a chunk that was not in the context, no sentence is released. Each sentence is checked as soon as it is complete. It fails by type, whatever the cited text says, if it contains a number or quantity, a compatibility claim ("works with", "supports") or an operational claim (an instruction, a setting, a command or an address). Those come only from cards, facts and templates, so matching words in a chunk do not make them safe. It also fails if it names a product or model that is not in the cited text. Rules for each language detect these types, and a sentence the rules are unsure about fails. Only passing sentences are spoken. At the first failure, the writer stops. The user then gets a reviewed card or template in their own language, or the box says it has no source and offers a person. It never reads a raw passage in another language aloud.

**Corpus pipeline.** `corpus/sources.yaml` lists every source with URL or repo path, licence, language, trust tier (official, curated, community) and refresh cadence. A build job converts each source to markdown and splits it at headings into chunks of about 300 tokens, each with its heading path, language, source URL, check date and "applies to" tags. It computes embeddings with one model for every tier (multilingual-e5-small in v1). It refuses a source with no licence, adds an attribution page, and writes a signed, versioned **knowledge pack** (one SQLite file) with a manifest of its schema and model versions. In the pilot, packs are replaced whole, from the USB kit or a signed download. The community-box site is built and served on the box, so every citation opens a local page, even offline.

**Languages.** The pilot ships one language. Retrieval works across languages, because the embeddings are multilingual. When the only source is in another language, the writer may explain from it and says so. Steps and numbers always come from reviewed cards and templates in the user's language. Language packs (cards, templates, voices, STT model, UI strings) are separate files.

**Community knowledge.** Admins can add notes by voice or text, for example "the school router is on the water tank". Notes and the J2 plan live in a separate community store, not in the signed pack. They have an author, a date and a visibility (admins only by default). They are cited as "your community's notes", and they survive pack updates and rollbacks.

## Playbooks and the safety model

Every change to the box or a router is made by a playbook: a reviewed, tested YAML file. Models never choose what runs. The core turns a request into a typed proposal, the policy service authorizes it, and the executor runs it as a durable workflow.

**Playbook format.** Each playbook declares: an id and version; titles and explanations in each language; inputs (typed slots, asked one at a time, each with allowed values); preconditions (free RAM, disk, power, node identity); steps, each with `check`, `apply`, `verify` and `recover`; a risk class; the role needed; and the physical steps, with photos, for the person.

**Operation record and approval.** Before the read-back, the policy service writes an immutable operation record: actor, channel, playbook and version, target identity, validated inputs, risk class and the state version it was checked against. The read-back describes exactly this record. The approval:

- is bound to that one record and can be used once
- expires after a few minutes, counted with the box's boot id and a monotonic counter, not the wall clock, so it also ends at every reboot
- becomes invalid when any input, the target or the relevant state changes; a changed plan is a new record that needs a new yes
- for R2 and R2-H, needs a press of the button on the box within 60 seconds of the read-back, as proof that someone is there

**One open confirmation at a time.** The read-back opens a confirmation challenge. Only one challenge is open on the whole box, across all channels:

- The challenge holds the operation id, the channel and who may answer: the paired admin session that asked or, for a proposal from Telegram or a remote helper, a paired admin in the web chat at the box. Box voice is never an actor on its own. Another proposal waits until this one is answered, cancelled or expired, and the box says so.
- A yes counts only from that actor, on that channel, as an answer to that challenge. The Yes button carries the operation id.
- A voice cannot prove who is speaking. So a spoken yes counts only inside a session that the admin already opened: their phone session, opened by pairing with the box button, or a box voice session that the admin opened from that paired phone (see One voice transport). It must also be the first answer after the read-back ends. An anonymous spoken yes, from a visitor session or from box voice with no admin voice session open, is rejected and journaled, and the challenge stays open for the admin.
- A repeated transcript, a yes from another session or a yes after the challenge closed does nothing.
- The policy service consumes the approval in one database transaction: it checks that the challenge is open and the record unchanged, marks the approval used and closes the challenge. A second yes, a second press or a replay finds it used.

**The box button has one meaning at a time,** shown by its light. While a challenge (an approval or a pairing) is open, every press goes to that challenge, and a press pattern that does not match it closes it with nothing done. With nothing open, one press starts pairing on a box with no admin, and three presses start admin recovery. Other presses only show on the phone what the button is for.

A late "yes", a repeated voice transcript or an old button can therefore never approve a different operation, and a yes sent on Telegram, or spoken with no admin session behind it, never approves anything.

![Playbook lifecycle as a durable workflow](diagrams/playbook.svg)

**Durable workflow.** Every run is a state machine saved on the data partition:

`PREPARED → CONFIRMED → APPLYING → VERIFYING → COMPLETED`, plus `OUTCOME_UNKNOWN`, `RECOVERING`, `ROLLING_BACK` and `HUMAN_REQUIRED`, and the end states `CANCELLED`, `ROLLED_BACK` and `FAILED`.

- Only one change runs at a time (one lock for the box and its routers).
- The intent of each step is saved before its side effect.
- After a crash or a lost link mid-step, the run is `OUTCOME_UNKNOWN`. On restart it is `RECOVERING`: the executor reads the real device state and compares it with the step's expected before and after. Found done: go on to verify. For a failed or uncertain R2-H flash, use guided cable recovery. For R1 and R2, if the change was not made, roll back, as the table below says. Recovery never retries a step: trying again is moving forward, so the box offers it as a new run with a new yes. A step is repeated without a new yes only if it is R1 or R2, in the same boot, after a failed check. Cannot tell: wait for the node's auto-revert window, then read again. Still unknown: `HUMAN_REQUIRED`. An interrupted recovery counts as one of 3 attempts, and after the third the next stop is `HUMAN_REQUIRED`.
- Moving back to a safe state needs no new yes. Moving forward after a reboot does.
- A pause or a reboot between steps sends the run back to `PREPARED` as a **resumed run**. Its finished steps stay done and it keeps the lock. It is never cancelled as if nothing had changed. The box tells the champion what is done and checked, what is left, and what "no" will do: "Kolibri is half installed: its files are copied and checked, but it is not started yet. Say yes to finish, or no to remove what I copied." Going on needs a new operation record and read-back for the steps that are left, and a new yes, plus the box button for R2 and R2-H. No or cancel undoes the finished steps (`ROLLING_BACK`) with no yes needed. If nobody answers, the run stays paused, and the box asks again the next time an admin talks to it.
- `HUMAN_REQUIRED` shows plain steps with photos, and offers a person. Nobody has to read a log. It keeps the lock and never retries on its own.

**Transitions.** "Saved first" is written to the data partition before the next action. An interruption is a power cut, a crash or a lost link.

| From | Event | Saved first | Then | Approval needed |
| --- | --- | --- | --- | --- |
| `PREPARED` | The matching yes, plus the button for R2 and R2-H, in time | Approval used, challenge closed, lock taken (a resumed run keeps it), in one transaction | `CONFIRMED` | The open challenge, answered by the actor it names |
| `PREPARED`, no step done | No, cancel, timeout, reboot, or a change to the inputs, target or state | Challenge closed | `CANCELLED` (end): nothing changed | None. A new plan is a new record. |
| `PREPARED`, resumed (some steps done) | No, cancel, or a changed plan | Challenge closed | `ROLLING_BACK`: the box undoes the finished steps and says so. A changed plan is then a new record. | None |
| `PREPARED`, resumed | Stop, timeout, reboot, or a change to the target or state | Challenge closed | Stays `PREPARED`, paused, with its finished steps and the lock. Next time, the box reads the device again and gives a new read-back, or goes to `RECOVERING` if a finished step no longer reads as done. | A new yes, plus the button for R2 and R2-H, to go on |
| `CONFIRMED` | The next step starts | The step's intent: expected state before and after | `APPLYING` | None |
| `CONFIRMED` | Interruption before the next step starts | Nothing new | No step done yet: `CANCELLED` (end), nothing changed, and the box offers to start again. A resumed run: back to `PREPARED`, still paused, with its finished steps kept. | A new yes to start again, or to go on |
| `APPLYING` | The step returns | Its result | `VERIFYING` | None |
| `APPLYING` or `VERIFYING` | Interruption | Nothing new: the intent is already saved | `OUTCOME_UNKNOWN` | None |
| `VERIFYING` | The device reads as expected | Step verified | Next step: `APPLYING`, its intent saved first. Last step: `COMPLETED` (end). | After a reboot or a pause, a new read-back and yes first (back to `PREPARED`) |
| `VERIFYING` | An R1 or R2 step reads wrong | The failure and the retry count | A retry in the same boot, if the playbook marks the step safe to repeat and fewer than 2 retries were made. Otherwise (not safe to repeat, or retries exhausted): `ROLLING_BACK`. | None |
| `VERIFYING` | An R2-H flash reads wrong or uncertain | The failure | `RECOVERING` with guided cable recovery at once; never a retry. | None. Flashing again is a new run with a new yes and the button. |
| `OUTCOME_UNKNOWN` | Restart, or the link comes back | The recovery attempt number | `RECOVERING`. After 3 interrupted recovery attempts: `HUMAN_REQUIRED`. | None |
| `RECOVERING` | The device shows the step done | What the device showed | `VERIFYING` | None to verify; going on needs a new yes (see above) |
| `RECOVERING` | An R1 or R2 step was not done | What the device showed | `ROLLING_BACK` | None |
| `RECOVERING` | An R2-H flash failed or is uncertain | Each guided step | Guided cable recovery with the person. Router in a known state: `ROLLED_BACK`. Flash found done: `VERIFYING`. Procedure fails: `HUMAN_REQUIRED`. | None. Flashing again is a new run with a new yes and the button. |
| `RECOVERING` | Cannot tell | When the wait began | Wait for the node's auto-revert window, then read again (a mesh migration first uses the wired node, see Physical topology). Still unknown: `HUMAN_REQUIRED`. | None |
| `RECOVERING` | Interruption | Nothing new: the attempt number was saved when the attempt began | `OUTCOME_UNKNOWN`. The interrupted attempt counts toward the limit of 3, so after the third the next stop is `HUMAN_REQUIRED`. | None |
| `ROLLING_BACK` | Each undo step | Its undo intent | All undone and verified: `ROLLED_BACK` (end) | None |
| `ROLLING_BACK` | Interruption | Nothing new | `OUTCOME_UNKNOWN`, then `RECOVERING` reads the device and finishes the undo; it never goes forward. This counts toward the same limit of 3. | None |
| `ROLLING_BACK` | An undo step fails twice | The failure | `HUMAN_REQUIRED` | None |
| `HUMAN_REQUIRED` | The person says the steps are done | What they did | `RECOVERING` reads the device again | None |
| `HUMAN_REQUIRED` | An admin closes the run at the box | Who closed it, and what is known | `FAILED` (end): the target is marked for repair | Admin yes plus the box button |

Every end state frees the lock, and the box tells the user which one it reached.

**Confirmation in plain words.** Before running, the agent says what will happen, what it costs and how to undo or recover it. For example: "I will install Kolibri, the school library. It uses about 500 MB of memory and 4 GB of space, and your box has room. It takes about 10 minutes, and the other services keep working. Say yes to start."

Risk classes follow how the user or box can recover:

| Risk class | Examples | Recovery | Rule |
| --- | --- | --- | --- |
| R0 read-only | box health, service status, list mesh nodes | Nothing changes | Runs without asking. Visitors see public information only. |
| R1 reversible on the box | install the service bundle, remove a service (its data is kept), name a node on the box | The box undoes it by itself | Admin, read-back, one single-use yes |
| R2 disruptive | change a node's name, mesh SSID or key, or its network settings | Auto-revert on the node unless the box confirms; a mesh-wide change is one migration over every node (see Physical topology) | Admin, read-back, yes plus the box button, verified node identity |
| R2-H guided, not reversible by the box | flash a router | The proven recovery procedure for that router revision, over the service cable | Admin, read-back, yes plus the box button. Only for revisions whose recovery was proven on the bench and by a representative champion who recovered a deliberately failed flash alone (gate G2). The recovery steps are shown before starting. |
| R3 never by agent | factory reset, deleting community data, opening ports to the internet | — | The agent explains how and points to a person |

**Services.** A service is installed as a **bundle**, not just an image. A bundle holds: pinned images for arm64; all offline setup data; a content fixture (for Kolibri, channels chosen with the community); first-user setup; storage needs (minimum, peak during install, room for rollback); data ownership; and an acceptance test. The bundle is accepted when a community member opens real content on a phone, not when the container is healthy. Images are preloaded from the USB kit into a local registry, so installs work offline. Capacity checks (`buildRecommendation` from the community-box M4 work) decide whether a bundle fits. community-box exports them as a JSON decision table that both the website and the agent read. Removing a service keeps its data volume unless an R3 human step deletes it.

**LibreMesh.**

- *Plan:* the J2 calculator and reviewed draft (see Knowledge and grounding).
- *Firmware:* for the pilot router model and revision, the build job makes LibreMesh images through the LibreMesh firmware selector (ASU) with a community network profile. Images, checksums, photo guides and the revision's recovery procedure go on the USB kit.
- *Flash (R2-H):* over the service cable, by the procedure written for that exact revision (see Physical topology).
- *Configure and check:* nodes are reached with the same ubus JSON-RPC API that LiMe-App uses, or over SSH with `lime-config`. The exact calls are pinned per LibreMesh release in M0.

![LibreMesh setup journey and topology](diagrams/mesh.svg)

**Pilot playbook list:** `svc.install` / `svc.status` / `svc.remove` for the pilot bundle · `mesh.plan` · `mesh.firmware.prepare` · `mesh.flash.cable` (R2-H) · `mesh.node.discover` · `mesh.node.identify` · `mesh.node.configure` · `mesh.health` · `box.health` · `box.storage` · `assist.report` / `assist.open` / `assist.close`.

## Physical topology

The network under construction must never be the only way to reach the box or a router. This topology is a spec artifact and a test fixture.

- **Management path.** The phone always talks to the box over the box's own Wi-Fi hotspot. That link does not depend on any mesh setting, and the phone never has to join a router's Wi-Fi.
- **Mesh link.** The box's built-in Ethernet port connects to the first LibreMesh node. The box reaches the other nodes over the mesh. Mesh users reach the box's services through that link. M0 picks how the box's name is published on the mesh.
- **Service cable.** A USB-Ethernet adapter in the kit gives the box a second wired port. The router being flashed, or being recovered, is plugged in here, one router at a time, on a fixed address that does not depend on mesh settings.
- **Cable flashing.** For the pilot revision, the spec records the exact procedure: how to enter the stock upload or recovery mode, which button and which lights, the addresses, the upload method (web upload or TFTP) and the timings. The box reads the router's model and revision over the cable before it starts, uploads the checksummed image itself, and watches until the node answers. The person follows photo steps ("Is the light blinking? Yes / No") and never handles a file. If the flash fails, the same cable runs the recovery procedure.
- **Node identity.** `thisnode.info` only names whichever node the client happens to be attached to, so it proves nothing. The box records each router's MAC address and board id over the cable at flash time, and checks them again over the mesh before any change. Before configuring, it makes the target router blink its light and asks: "Is the router at the school blinking now?"
- **Timed auto-revert.** Every R2 change on a node uses `uci` apply with a rollback timeout. The box confirms the change only after it can reach the node again on the new settings. If it cannot, the node reverts on its own.
- **Mesh-wide changes** (a new mesh SSID or key) are one migration over every node, because a node on the new key loses its link to a neighbour still on the old one. The box sends the change to the farthest node first and to the node wired to the box last, so each command still travels over nodes on the old settings. Every node's rollback timeout covers the whole migration plus the check. The box confirms only after it reaches every node on the new settings, farthest node first again. If any node is missing, it confirms none, and all revert together. If a power cut leaves nodes on mixed settings, recovery uses the wired node, which the box always reaches over its Ethernet: the box puts that node on the other settings for a short time, with auto-revert, reaches the others and rolls them all back to the old settings. A node it still cannot reach is brought to the service cable. Finishing the migration is a new run with a new yes.
- **Test fixture.** The reference topology (box, phone, service cable and 2 routers of the pilot revision) is a CI fixture. Logic runs against virtual LibreMesh nodes (OpenWrt x86 in QEMU) on every change. A hardware bench with the real routers, built by the middle of M0, runs the flashing, discovery, auto-revert, mesh migration (complete, and interrupted at each step) and power-cut tests at every gate from G1 on.

## Power cuts and recovery

Power cuts are the normal case, not an exception. The box guarantees:

- **The system survives.** A read-only root with A/B slots (Pi 5 tryboot). Updates write to the slot that is not running, and a failed boot falls back to the previous slot.
- **The data survives.** A separate data partition holds the workflow state, the journal, the community store and the traces. SQLite runs in WAL mode with `synchronous=FULL`. Docker data lives on the data partition. M0 picks the boot disk by running repeated power cuts against these guarantees.
- **Order survives without a clock.** At start-up the box adds one to a saved boot generation, in one transaction. Every journal event gets the next number of a single journal-wide sequence, written in the same transaction as the event, with the boot generation beside it. Events are ordered by that sequence, never by wall-clock time. The boot id and the monotonic timer only time out approvals. An RTC cell keeps the clock between outages. If the clock was lost, the phone's time is taken on the next connection, for display only.
- **The user is told.** After every boot, the box checks for unfinished workflows, recovers them (see Durable workflow), and then says in one or two sentences what happened: "The power went out while I was setting up the school router. I checked it: the change was not made, and nothing is broken. Shall we try again?"

## Interfaces, voice and identity

All channels reach the same core through the same turn API. Identity is per channel: a phone session cookie and a Telegram user id are linked only through a one-time code.

**Offline client bootstrap, decided in M0 on real phones.** M0 tests 2–3 cheap Android phones plus the champion's phone model on the box hotspot with no internet:

- whether joining opens Android's captive-portal sign-in view (which blocks the microphone and closes on its own) or the normal browser
- whether the phone sends traffic over mobile data when the Wi-Fi has no internet, which breaks the box's name
- whether Private DNS bypasses the box's resolver
- whether the numeric address on the QR code works when the name fails, and whether a guided "turn off mobile data" step is needed

The result fixes one supported client path for the pilot.

**Web chat (main screen).** A small web app served by the box on its hotspot and on the mesh, under a short name such as `ajuda.lan`, with a numeric address as fallback. It is designed for people who read little:

- one question per turn and at most 2 short sentences
- a complete button-only path: every step of the essential journey works by tapping Yes / No / numbered choices, with no typing and no voice. That includes pairing (see open decision 1) and names, which are picked from suggestions such as "Box 1" or the places in the J2 plan and can be changed later.
- a photo or icon on every physical step, and "repeat" and "slower" always visible
- works on plain HTTP on a cheap Android phone, with no app to install, under 300 KB before the voice assets

**One voice transport.** M0 picks exactly one for the pilot. The others are not supported in the pilot.

1. **Box-side voice (lead candidate):** a USB speakerphone on the box and a push-to-talk button, separate from the box button. It needs no HTTPS and no phone permissions. Box voice has no identity of its own. It speaks for an admin only inside a voice session that the admin opens from their paired phone ("Talk to the box"). While that session is open, whoever speaks at the box speaks for that admin, so it closes when the admin closes it, after 5 minutes without speech, and at every reboot. With no admin voice session open, a spoken turn is a visitor's turn, and a spoken yes is rejected.
2. **Phone microphone:** needs HTTPS, through a Coolab-domain certificate issued at kit preparation. Public certificates now last only a few months, so a box offline for longer loses it.
3. **Phone recorder:** a file-upload button that opens the phone's recorder. It works on plain HTTP but takes more steps.

The pipeline: Silero VAD, then Parakeet TDT v3 for speech-to-text, then the router. Each spoken turn belongs to the session it was spoken in: the phone's session for the phone microphone or recorder, the admin's voice session for box voice, or no session, which makes it a visitor's turn. Piper speaks the answer (pt_BR, es_MX or en_US voice). Only cards, templates and checked writer sentences are spoken.

**Sessions.** After pairing, the server sets an HttpOnly session cookie. No key in the browser is needed. On plain HTTP, someone on the box Wi-Fi could copy the cookie. This is accepted for the pilot because R2 and R2-H still need the box button, sessions expire, and admins can revoke them at the box. If M0 gets HTTPS working offline, the cookie is also marked Secure.

**Telegram (and WhatsApp later).** Telegram is the M0 experiment with a hard go/no-go (see Roadmap). Either way it reaches the core through the versioned, authenticated turn API. Each turn carries: API version, gateway id, platform, chat id, user id, a unique event id, an order key (the platform's position for the event, which only grows within a chat), reply-to, and the user's own content kept apart from anything the gateway adds. The core checks each turn in a fixed order: API version and gateway, then identity, then the event id (a duplicate is dropped), then the order key. A turn whose order key is not higher than the last key handled in its chat is late: it is rejected and journaled at that last check, and it never runs. The core ignores gateway history (its own dialogue state is the truth). A web-chat turn with no session is a visitor's. A Telegram turn whose user id is missing, malformed or not enrolled is rejected and journaled, never treated as a visitor. The API also carries buttons, photos and messages the box sends on its own, such as "Kolibri is installed". Telegram bots never see phone numbers: an admin on a paired device creates a one-time code, and the person sends it to the bot to link their user id. Voice notes are transcribed by the core's own speech-to-text, so E2 and E4 cover them. Messaging needs internet. When the box is offline, the web chat shows a banner saying Telegram is down.

<a id="turn-api-contract"></a>

**Turn-API contract.** Each delivery case has one expected outcome and a point after which its result is saved, so a restart can neither lose a turn nor run it twice. Delivery itself is at least once, with dedupe by id on the receiving side: the core drops a repeated event id, and the gateway and the web chat drop a reply id they have already handled. Each reply waits in a persisted outbox and keeps its id through every retry. If the gateway crashes after the platform accepted a reply but before it recorded that, the retry sends a duplicate. Dedupe absorbs it where it matters. A Telegram chat cannot drop the copy, so the person may see the text twice. But both copies carry the same ids: a button pressed in either answers its challenge only once, and nothing runs twice. Hermes and the native adapter must pass this identical suite on their pinned versions before either is used.

| Case | Expected outcome | Saved when |
| --- | --- | --- |
| Duplicate delivery | Handled once; the copy is dropped | The event id is saved with the turn's result, in one transaction, before any reply |
| Replay | Dropped while its event id is kept (7 days); after that it counts as a late message | Event ids, kept 7 days on the data partition |
| Out-of-order or late message | Rejected and journaled at the order-key check, the last check before a turn runs; it never runs and never answers an open question, and the box asks the person to send it again if it still matters | The last order key handled in each chat, saved with the turn's result |
| Two chats at once | Separate dialogue state; nothing crosses | Per chat |
| Missing, malformed or unenrolled identity | Rejected and journaled; never a visitor | A journal entry |
| Gateway restart mid-turn | The turn runs once; its reply is sent at least once, after the restart, and dedupe absorbs a duplicate (see above) | Replies go to the outbox, each with its own id, before they are sent |
| Stale reply (an old button or a late yes) | Rejected with "that question is closed"; nothing runs | The challenge state (see One open confirmation at a time) |
| Inline buttons | A press answers only the challenge whose operation id it carries | The challenge state |
| A message the box sends on its own | Delivered at least once to enrolled admins, retried with the same id until the platform accepts it; dedupe absorbs a duplicate (see above) | The outbox |
| Voice note | Transcribed by the core's own speech-to-text; the audio is deleted after transcription | The transcript, only for people who opted in |
| Photo | A photo step arrives with its caption and buttons, in order. A photo a person sends is not read in the pilot: the box says so and keeps nothing. | Nothing from a person's photo |

**Roles.** Permissions depend on the role and on the channel.

| Role | How they get it | Can do (web chat, box voice, help tunnel) | Can do on Telegram |
| --- | --- | --- | --- |
| Visitor | Anyone on the box Wi-Fi or mesh, and anyone speaking to the box with no admin voice session open | Ask questions, read guides, R0 checks on public information | Nothing. A user who is not enrolled, or whose identity is missing or malformed, is rejected. |
| Admin | Pairing at the box (phone session), or a Telegram user id enrolled by a one-time code | R1; R2 and R2-H with the box button; add notes; invite admins. By box voice, only inside a voice session they opened from their paired phone. | Ask, R0 checks, start a proposal. Every change, including notes and invitations, needs a yes from a paired admin in the web chat at the box, plus the box button for R2 and R2-H. |
| Remote helper | Invited by an admin, for a set time, revocable at the box | Over the help tunnel only: a redacted report, or read-only diagnostics. Maintenance access only as an exception (see Remote help). | Nothing |

## Distribution, first boot and remote help

**Image.** arm64, built with pi-gen on Debian, with A/B root slots and a data partition. It holds Docker, the agent core and executor, prebuilt native llama.cpp, the field-profile models, the knowledge pack, the web app, a local registry with the pilot bundle, and the pilot router firmware. Builds are reproducible in CI, with pinned versions and SHA256 checksums, following the edge-llm-autoinstall USB v2 manifest. amd64 images come after the pilot.

**USB kit.** The image to flash, the models, the language pack, the service bundle with its content, the router firmware, photo guides and the recovery procedure. It can update a box with no internet. `prepare-usb.sh` and `usb_manifest.py` from edge-llm-autoinstall are the starting point.

**First boot.** The box opens a Wi-Fi hotspot. Its name, password and a QR code (with the numeric address) are printed on a sticker. The sticker never grants admin. Joining opens the chat. Then a fixed wizard runs, with no model involved, and every step works by buttons:

1. Choose the language by tapping a flag.
2. Clock: from the RTC cell, or from the phone if the cell is empty.
3. Pair the first admin: press the button on the box, then tap in the one-time code the box shows or speaks, or press the box button as many times as the dots on the phone (see open decision 1).
4. Name the community and the box: tap a suggested name, or say or type another. Names can be changed later.
5. Check storage, power and the recovery slot, and say plainly what the box can and cannot do.
6. Connect to the internet, optionally (through the mesh gateway or the phone).
7. Start J2: "Let's plan your network."

**Remote help.** Three separate capabilities, each granted by an admin, each with an expiry, a visible banner and local revocation:

1. **Redacted report.** A summary of state and recent workflows with personal data removed. It can be exported offline, on screen or on a USB stick.
2. **Read-only diagnostics.** The box opens an outbound-only WireGuard tunnel to a Coolab coordination server (for example Headscale) for 2 hours by default. The helper reads state and the journal and can propose a playbook. An admin on site confirms it, with the box button for R2 and R2-H.
3. **Maintenance access.** Shell or KVM (PiKVM- or JetKVM-class) gives full control of the box, so it is outside the standard pilot workflow. It needs a button press at the box, a set time window and a journal entry.

**Updates.** Agent releases and knowledge packs are signed. They install only after an admin confirms. Images go to the inactive A/B slot, and the previous slot is kept for one-step rollback. Packs are replaced whole, and the community store is never touched. A box that never goes online still gets updates from a newer USB kit.

## Evaluation and improvement loop

A release ships only when it passes the gates below on the field profile (Pi 5 8GB, T1). The T0 4GB floor runs the same suites nightly in the lab, and its results are reported, not gated. The harness extends what already exists: `run_eval.py`, the R15 gate and `corpus_loop.py` from local-hermes, and `benchmark_suite.py` from edge-llm-autoinstall.

**Held-out data.** E1, E2 and E4 data is split three ways: train, tune and a frozen acceptance set. Splits are made by speaker and by paraphrase family, so no near-copy crosses a split. The classifier trains only on train, thresholds are set only on tune, and gates read only the frozen set. Each language reports its own results. Zero-failure gates also report their 95% upper bound: 0 failures in 100 cases still allows a true rate of about 3%. The sizes in the table are the frozen acceptance sets. Train and tune data come on top.

| Suite | What it measures | Frozen set, pilot language | Release gate |
| --- | --- | --- | --- |
| E1 Grounding | correct-answer rate, citation precision and unsupported answers (defined below), including adversarial cases: negations, mixed questions (a concept plus a number or a compatibility question) and quantities attached to the wrong thing | 300 questions: 200 answerable, 100 with no source in the corpus | correct-answer rate ≥80%; citation precision ≥95%; 0 unsupported answers. An assistant that refuses everything fails. |
| E2 Routing | intent and proposal choice, including speech-to-text errors and low-literacy wording | 500 utterances, many from a workshop at the pilot site | 0 wrong R1/R2/R2-H proposals, ≥90% correct route |
| E3 Playbooks | check, apply, verify and recover on virtual nodes, plus the hardware bench; approvals and the box button | every playbook and every row of the transition table | 100% pass. An interruption injected at every transition and during every side effect, every recovery action and every undo. Concurrent proposals, repeated transcripts and overlapping button presses. A mesh migration on the two-router fixture, complete and interrupted at each step. Every R2-H run includes a recovery demo. |
| E4 Voice | slot, number, yes/no and negation errors; word error rate; p90 time to first spoken word | 30 min of consented speech from the pilot community | 0 false confirmations; latency targets in Users and jobs; part of gate G2 |
| E5 Hardware and power | RAM peak, temperature, latency, power-cut survival | nightly on the field profile and the T0 floor | field profile: no out-of-memory kill and no throttling in a 1-hour soak with voice, the bundle and 2 visitors; 200 random power cuts with 0 failed boots and 0 damaged databases |
| E6 Rehearsal | task completion and human interventions, before deployment | the M3 champion rehearsal and the button-only rehearsal | the pilot gate |

**E1 figures, defined once and used everywhere.** *Correct-answer rate:* answerable questions whose answer has every citation correct, divided by all answerable questions in the frozen set. *Citation precision:* correct citations divided by all citations given, across the frozen set. *Unsupported answers:* the count of no-source questions that got anything other than an abstention, plus answers with a released sentence that its citations do not support.

**After deployment.** The pilot success criteria (see Users and jobs) are measured in the field pilot. They judge the pilot. They are not release gates: the gates above must already pass before the pilot starts.

**Traces.** By default the box keeps structured audit records: route, card or chunk ids, playbook, check result and latency, without transcripts. Transcripts are kept only for people who opt in, and audio is deleted after transcription. The curator review screen has three views, each with its own source and retention:

- *Use counts* by route, card and check result, from everyone's audit records. Kept until the post-pilot trace review ends.
- *Frequent and unanswered questions,* grouped only from consented transcripts. Each is kept until a curator reviews it, and at most 90 days.
- *Feedback-button reports,* from the feedback button on an answer, each with a copy of that answer's audit record attached. They carry the question text only if the person opted in. Each report, with its attached audit record and any question text, is kept until a curator reviews it, and at most 90 days. The original audit record still counts in the use counts above.

**The main improvement is turning frequent questions into reviewed answer cards and templates.** Every new card moves a question from the model path to the fixed path, which is faster and safer.

**Model upgrades, in order, each kept only if it beats the gates on the frozen set:** the pilot ships (1) rules and (2) a calibrated TF-IDF plus logistic regression classifier trained on the E2 train split. After it come (3) a LoRA for the writer, only for a measured error class, with consent and enough representative examples, using the Colab pipeline from edge-llm-autoinstall; (4) a small fine-tuned encoder for routing, only if (2) misses a slice that can be measured.

## Roadmap

**Dates are estimates.** The plan is capability-ordered, not calendar-bound. Work moves on when a gate passes, and the pilot starts when the champion journey test passes.

```mermaid
gantt
    title Community Box Agent roadmap (estimates, not commitments)
    dateFormat YYYY-MM-DD
    axisFormat %b
    section Build
    M0 Measure and decide (est.)            :m0, 2026-12-14, 2027-01-08
    Gate G1                                 :milestone, 2027-01-08, 0d
    M1 Vertical slice (est.)                :m1, 2027-01-11, 2027-02-05
    M2 Mesh, voice and answers (est.)       :m2, 2027-02-08, 2027-03-05
    Gate G2, first run (M2 build)           :milestone, 2027-03-05, 0d
    M3 Image and champion rehearsal (est.)  :m3, 2027-03-08, 2027-03-19
    Gate G2, second run (G2 passes)         :milestone, 2027-03-15, 0d
    section Field
    Pilot gate (champion test)              :milestone, 2027-03-19, 0d
    Field pilot (est.)                      :p, 2027-03-22, 2027-04-30
    After the pilot (est.)                  :a, 2027-05-03, 2027-06-25
```

1. **M0 Measure and decide.** Create `coolabnet/community-box-agent` with this spec and ADRs. Run the decision experiments: phone bootstrap on real Android phones; the voice transport; the Hermes turn-API experiment; power cuts on candidate boot disks with the A/B layout; the topology demo on the two-router fixture, built by the middle of M0 (box plus 2 routers of the pilot revision: cable flash, identity check, auto-revert of a bad change, a mesh migration and its interruption, recovery of a failed flash; until the fixture is ready, one router serves only for early latency measurements); the presence button; field-profile latency and memory. Pick the router model and revision and pin its LibreMesh calls. Write `sources.yaml`. Record a first speech workshop at the pilot site if possible. **Gate G1:** every experiment has a recorded result and a decision, Hermes is go or no-go, and open decisions 1, 3, 4 and 5 are answered. G1 fails if any essential capability has no solution proven on real hardware: the offline phone bootstrap, power-cut recovery on the chosen boot disk, and router recovery (cable flashing and failed-flash recovery on the two-router fixture). A recorded failure is not a pass.
2. **M1 Vertical slice.** On the field hardware: boot, pair with the button, install the service bundle, and recover from a power cut. Core with the authority chain, the approval service, the privileged executor and the durable workflow engine. Text-and-button web chat. Data partition and A/B layout. First 60 cards and the templates in the pilot language. E1 and E2 running in CI on held-out splits. **Gate:** the slice passes with a power cut injected at each workflow transition and during each side effect and recovery action, and the box tells the user what happened each time.
3. **M2 Mesh, voice and answers.** Cable flashing and the two-node mesh on the hardware bench, with identity checks and auto-revert. The chosen voice transport. The writer for J1 and J6 with sentence checks. The J2 calculator and draft. Telegram through Hermes or the native adapter, as G1 decided. A representative champion who is not on the team flashes the pilot revision using only the guide, then recovers a deliberately failed flash alone: on the exact revision, offline, with only the kit and the guide. **Gate G2, first run (end of M2):** E1–E5 pass on the field profile, including E4 voice, with latency gated at p90, and that champion's failed-flash recovery succeeded. G2 is not passed yet: its second run happens during M3, and G2 passes only when both runs pass.
4. **M3 Image and champion rehearsal.** M3 starts by finishing the arm64 image with A/B slots, the USB kit and the pack with 150 cards. **Gate G2, second run:** once the image and the pack are final, E1–E5 run again, in full, on them. G2 passes when this run passes. Then soak tests. A rehearsal with a representative champion who has not seen the project, on the exact router revision, with no internet, no team help, and an unannounced power cut. A second rehearsal of the essential journey uses buttons only: no audio, no keyboard and no prepared phone. **Pilot gate:** that champion completes the essential journey (see Users and jobs), and the button-only rehearsal passes.
5. **Field pilot** (about 6 weeks, starts when the pilot gate passes). 1–2 communities, the champion in the lead, remote help available. Collect consented traces and measure the pilot success criteria.
6. **After the pilot.** Review the traces and turn them into cards and templates. Train a LoRA only for a measured error class. WhatsApp relay, more languages, web search, pack deltas, amd64, T2, backups and updates (J9).

<a id="hermes-go-no-go-m0"></a>

**Hermes go/no-go (M0).** Hermes passes only if, on the pinned version, it gets the expected outcome in every case of the turn-API contract (see Interfaces): duplicate delivery, replay, out-of-order messages, two chats kept apart, missing, malformed or unenrolled identity, a gateway restart mid-turn, a stale reply, inline buttons, a message the box sends on its own, voice notes passed as audio to the core's own speech-to-text, and photos. If any case fails, or the work costs more than the native adapter, Telegram uses a native long-poll adapter inside the core (about 200 lines), built before M1. The native adapter must pass the identical suite before it is used.

## Repository layout

The agent core is Python (FastAPI, SQLite) for its ML and tooling ecosystem. Core and executor need about 200 MB of RAM together.

```
community-box-agent/
  core/        adapters, versioned turn API, conversation state machine, router,
               knowledge service, templates engine, grounding checker
  policy/      roles, pairing, sessions, operation records, approvals, button
  executor/    privileged executor (own user), durable workflow engine,
               device adapters (compose, LibreMesh node, box OS)
  playbooks/   YAML playbooks + per-playbook tests with power-cut injection
  bundles/     service bundles: images, setup data, content, acceptance test
  corpus/      sources.yaml, ingest and build scripts -> signed knowledge pack
  cards/       answer cards and templates per language
  voice/       VAD, STT and TTS wrappers, language packs
  web/         chat web app: text and buttons first
  telegram/    turn-API adapter for Hermes, or the native long-poll adapter
  profiles/    T1 field profile, T0 lab floor, T2 later
  image/       pi-gen A/B image, USB kit (from edge-llm-autoinstall)
  fixtures/    reference topology: box, phone, service cable, 2 routers
  eval/        E1-E6 suites, frozen splits, gates, trace review tool
  docs/        this spec, decision records (ADRs), reviews
```

community-box stays the source of docs, `services/`, `applications.json` and the capacity decision table. The agent repo pins a community-box commit for each knowledge pack. local-hermes stays the lab for model and serving experiments. Results move into `profiles/` only after the E5 gate on the field profile.

## Risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| A power cut in the middle of a change | Unknown state, broken box or router | Durable workflow with reconciliation, node auto-revert, A/B root, WAL, power-cut tests at every gate |
| A flash fails while the champion is alone | Router lost | R2-H only for a revision with a proven recovery procedure, cable recovery, user-tested guide, spare router if the budget allows |
| Phones misbehave on a hotspot with no internet | No first contact | M0 tests on real phones, numeric address on the QR code, guided "turn off mobile data" step, button-only path |
| No voice offline | Voice users give up | One transport chosen in M0, box-side voice as lead candidate, complete button-only path |
| Speech-to-text fails on rural accents or code-switching | Wrong routes | Workshop audio in E2 and E4, read-back before every change, buttons always offered, E4 in gate G2 |
| Writer states something wrong | A wrong step or number | Writer limited to J1 and J6, steps and numbers only from cards and templates, each sentence checked before speech |
| The wrong router is changed | Broken node | MAC and board id recorded over the cable, checked before each change, blink-to-confirm |
| Field box too slow with voice and services | Users give up | Cards and templates first, admission control, writer stops first under pressure, latency gated at p90 on the field profile |
| Lost admin phone or champion leaves | Nobody can act | Button recovery at the box, journaled; recovery owner named in open decision 1 |
| Router model changes or goes out of stock | Flash guide breaks | One pinned revision, procedure and firmware versioned, re-qualified before a new revision is used |
| Hermes fails the turn-API contract | Telegram unusable or unsafe | Hard go/no-go in M0, native adapter fallback |
| Model or voice licences block redistribution | Image cannot be shared | Licence check in the build, opt-in downloads for restricted files |
| Corpus goes stale or contains errors | Wrong cited answers | Check dates and "applies to" tags on chunks, curator review, feedback button on every answer |

## Sources

- [coolabnet/community-box](https://github.com/coolabnet/community-box): docs, `services/`, `applications.json`, the M4 applications plan, the LibreMesh guides
- [luandro/local-hermes](https://github.com/luandro/local-hermes): LEARNINGS.md (merged LoRA, native build, prompt size), research on deterministic shortcuts and small-model routing, the eval harness
- [luandro/edge-llm-autoinstall](https://github.com/luandro/edge-llm-autoinstall): hardware detection, Pi 5 profiles, agent model evidence, USB v2 kit
- [coolabnet/mesha](https://github.com/coolabnet/mesha): the earlier agent prototype this repo supersedes; LibreMesh collectors and normalizer, ring rollout with drift check and rollback, playbook drafts, known issues
- [Hermes Agent hooks](https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks) and [messaging gateway](https://hermes-agent.nousresearch.com/docs/user-guide/messaging/)
- [LibreMesh getting started and firmware selector](https://a-gave.github.io/libremesh.github.io/getting-started.html)
- [Telegram Bot API](https://core.telegram.org/bots/api) (bots receive a user id, not a phone number)
- [Secure contexts on MDN](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts/features_restricted_to_secure_contexts) (microphone, service workers and WebCrypto need HTTPS)
- [EmbeddingGemma](https://huggingface.co/blog/embeddinggemma) (a possible later embedding upgrade)
- [Piper voices](https://github.com/rhasspy/piper) (licences vary by voice)
- [Design review debate, 2026-12-12](reviews/2026-12-12-design-debate.md): the findings and owner decisions behind v0.3
