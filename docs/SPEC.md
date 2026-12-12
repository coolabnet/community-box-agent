# Community Box Agent — spec and roadmap

Status: draft v0.2 · December 12, 2026 · Decision records: [docs/adr](adr/) · Visual companion: [architecture.html](architecture.html)

## Summary

Community Box Agent is a local-first assistant that runs on a Pi 5 4GB or larger. It lets people with little digital experience plan and start a LibreMesh network and a community server by talking to their own box, by voice or text, in Portuguese, Spanish or English. It answers only from cited sources. It acts only through tested playbooks, and only after the person says yes in plain words. The core idea: **the small model writes the sentences, it does not decide what happens.** A deterministic router, retrieval and playbooks do most of the work, so a 1–2B model on a Pi can be useful. The first field pilot is March 2027.

## Decisions taken

| Area | Decision |
| --- | --- |
| Smallest box | Raspberry Pi 5 4GB has every feature. Bigger boxes are faster and use larger models. |
| Harness | Deterministic core in front. Hermes Agent is the messaging gateway on every tier. On T2 only, an optional Hermes agent loop helps with open-ended planning, limited to playbook and read-only tools. |
| Authority | Only allowlisted playbooks act, with plain-words confirmation and rollback. The model never writes free shell commands. |
| Interfaces in v1 | Web chat over the box Wi-Fi, voice in and out, Telegram when online. WhatsApp follows after the pilot (open decision 2). |
| Languages | pt-BR, es, en in v1. Bahasa Indonesia and Hindi come later as language packs. |
| No source found | Say so plainly, then offer an approved web search or a human contact. Never answer from model memory. |
| Web search | Curated allowlist only, through a local SearXNG. Reviewed results are added to the corpus. |
| Corpus | Community Box docs, LibreMesh and OpenWrt docs, docs for each installable service, curated community-network resources, the community's own notes. Live box state comes from tools and is not indexed. |
| Distribution | Flashable image per architecture, plus a USB kit with models, firmware and the corpus |
| LibreMesh scope | Plan the network, choose routers, serve firmware offline, guide flashing, configure nodes through playbooks |
| Service layer | Plain Docker Compose, using `services/*` and `applications.json` from community-box |
| People | A local champion leads setup with the assistant. Facilitators help. Any member can ask questions. Allies can help remotely, including over KVM. |
| Models | Off-the-shelf models plus routing first. A task LoRA is trained once there are 300+ reviewed traces. |
| Admin identity | Messaging allowlist of Telegram numbers (WhatsApp later), plus pairing at the box for offline use (open decision 1) |
| Pilot | About 3 months, March 2027, narrow scope |
| Code home | New repo `coolabnet/community-box-agent`. community-box stays the docs site and corpus source. |

## Open decisions

Each item has a default the build follows until someone decides otherwise. The first two block milestone M1.

1. **Admin identity when offline.** A messaging allowlist needs internet, but the box must work offline over local web chat. Default: the first admin pairs at the box, by reading a 6-digit code from the box screen, its sticker or the voice prompt. That gives their phone browser a device key. Telegram numbers on the allowlist can enrol more devices when online. Admins can invite others both ways.
2. **WhatsApp route.** The WhatsApp Cloud API needs a verified Meta business account, internet and a public webhook. A box behind NAT cannot take webhooks without a relay. Default: Telegram ships in v1 (long polling works behind NAT). WhatsApp comes through Hermes Relay or a Coolab-hosted relay after the pilot, once someone owns the Meta account.
3. **Pilot routers.** Default: 2 router models, picked from the LibreMesh firmware selector list and the community-box router guide, that partners can buy in Brazil. Who picks?
4. **Pilot site and language.** Which community, which language first, and who is the local champion?
5. **Who curates.** Who approves the web allowlist, new corpus documents and playbooks: Coolab, LocNet, or each community?
6. **Licences in the image.** LFM3 uses the custom LFM 1.0 licence. Some Piper voices are personal or non-commercial only. Default: ship only Apache/MIT/CC-BY models and voices in the public image, and keep the others as opt-in downloads. So T1 defaults to Qwen3.5 2B, and LFM3-1.7B-hermes is opt-in. Corpus sources follow the same rule: a source whose licence does not allow redistribution, or whose share-alike terms the pack cannot meet, is linked rather than copied.
7. **Sharing traces.** Traces stay on the box. Default: traces are shared for LoRA training only with written community consent, after personal data is removed. Confirm that this matches Coolab policy.
8. **Who may use Telegram.** Default: only community members whose numbers an admin adds can talk to the bot. Admin rights are a separate list kept by the agent core. Should the bot be open to anyone who finds it?
9. **Pilot hardware.** The 4GB floor works on paper but leaves little room (see the T0 memory plan). Default: buy Pi 5 8GB boxes for the pilot, and keep one 4GB box in the lab as the tested floor.

## Users and jobs

The main user is a **local champion** with low digital literacy who has a box, a phone and a few routers. They are not expected to know what an IP address is. Facilitators and remote allies help with first boot. After that, the agent should guide the next steps.

| Job | Example request | Pilot (Mar 2027) |
| --- | --- | --- |
| J1 Learn a concept | "What is a mesh network?" | Yes |
| J2 Design the network | "We have 40 houses and a school, what do we need?" | Yes: guided interview, then a printable plan |
| J3 Flash the first router | "I bought the router, what now?" | Yes, for 1 router model |
| J4 Add and check mesh nodes | "Is the router at the school connected?" | Yes: discover, name, set the mesh SSID and key |
| J5 Install a service | "I want a library for the school" | Yes: Kolibri, FileBrowser Quantum, Kiwix |
| J6 Understand a service | "How do teachers upload videos?" | Yes, from the service docs in the corpus |
| J7 Health and fixes | "The internet is slow" | Read-only checks only |
| J8 Ask for help | "Call someone" | Yes: share a summary, open remote assist |
| J9 Backups and updates | "Save our files" | After the pilot |

**Pilot success criteria**

- The champion installs 1 service and brings up 2 mesh nodes, with at most 1 human intervention.
- At least 90% of answers on the eval set cite a correct source, and 0 make up an answer when no source exists.
- 0 playbook runs that are not confirmed or not reversible.
- On a Pi 5 4GB, median time to first spoken word: 6 s or less for routed answers and 20 s or less for answers the model writes.

**Not in v1:** voice in Indigenous languages, open-ended agent actions, exposing services to the internet, clusters of several boxes, fine-tuning before the pilot, managing services outside the catalog.

## Architecture

![System architecture: one agent core decides every turn](diagrams/system.svg)

The agent core is the only part that decides. Channels only carry words in and out. Models only transcribe, embed and phrase. Playbooks are the only way to change the box or a router. Hermes is the messaging gateway on every tier. On T2 it can also run an agent loop for open-ended planning, such as drafting a network plan. That loop gets only playbook and read-only tools, and its answers still pass the grounding checker. Hermes calls the core as if it were the model (an OpenAI-compatible endpoint). So the same rules apply on every channel, and the core can answer without calling the model at all.

## How a turn works

![How one turn is answered](diagrams/turn.svg)

The router is rules first: greetings, yes/no, menu numbers, "repeat", and answers to the question a playbook just asked are matched without any model. What the rules miss goes to a calibrated TF-IDF classifier, and if it is unsure, the agent asks the user to pick from two or three choices. The writer model sees at most about 1,200 tokens on T0: a fixed prompt of about 300 tokens, cached, plus 3 chunks. On T1 and up it sees about 2,000. So a T0 box answers in seconds, not minutes, and M0 measures whether that fits the 20-second target. An ongoing playbook keeps control of the conversation until it finishes or the user says "stop".

## Hardware tiers and model budget

Every tier runs the same code. A tier profile, detected at boot, picks the models, the context size and which models stay loaded. Larger boxes on the same mesh can serve their model to smaller ones. Every figure below is an estimate for M0 to measure on real hardware. None is a field result yet.

| Tier | Hardware | Writer model | Context | Embeddings | Voice | Agent mode |
| --- | --- | --- | --- | --- | --- | --- |
| T0 floor | Pi 5 4GB | Qwen3.5 0.8B Q4_K_M (\~0.5 GB). LFM3-1.7B-hermes merged Q4_K_M is an A/B candidate. | 4K | multilingual-e5-small int8 (\~120 MB) and SQLite FTS5 BM25 | Parakeet TDT v3 int8 and Piper, unloaded when idle under memory pressure | Deterministic core only |
| T1 | Pi 5 8GB, ZimaBoard 8GB, N95/N100 16GB | Qwen3.5 2B Q4_K_M (\~1.3 GB). LFM3-1.7B-hermes merged is an opt-in download (LFM licence). | 8K | Same model as T0 (one knowledge pack for every tier) | STT and LLM both resident | Deterministic core, with bigger models |
| T2 | Intel NUC, GMKtec K11 | 4–9B model (Gemma 4 E4B safe default from edge-llm-autoinstall, licence to check) | 16–32K | Same model as T0, plus a small reranker | All resident | Core, plus an optional Hermes loop with playbook and read-only tools only. Can serve its model to T0 boxes over the mesh through the agent core's authenticated endpoint. |

**T0 memory plan (about 3.7 GB usable, all estimates).** OS and Docker 0.5 GB, agent core 0.15 GB, writer model with 4K KV cache 0.8 GB, Parakeet 0.7 GB and Piper 0.1 GB: 2.25 GB for the assistant. That leaves about 1.0 GB for community services, which the catalog capacity data enforces. Hermes gateway (about 0.25 GB) runs only while Telegram is on. SearXNG (about 0.2 GB) starts only for a web search and stops after it. When memory pressure (PSI) rises, Parakeet unloads after 5 idle minutes. If that is not enough, T0 switches to a smaller speech model. Swap is zram only, never on the SD card, as the edge-llm-autoinstall Pi guidance says. **This is tight, so the pilot buys Pi 5 8GB boxes (open decision 9).**

**Serving:** llama.cpp `llama-server`, built native (`GGML_NATIVE=ON`, `GGML_BLAS=OFF`), merged GGUF with no runtime LoRA, n-gram speculative decoding off, prompt caching on. These are the settings proven in local-hermes. The model listens on localhost only. Other boxes reach it only through the agent core's authenticated endpoint. The agent core sends a short, fixed system prompt, so the KV prefix cache is reused on every turn.

## Knowledge and grounding

No answer reaches the user without a source the box can show. Knowledge comes in four layers. Each is checked in order, and each is cheaper and safer than the next.

1. **Answer cards.** Short, reviewed, plain-language answers to the most common questions (target 150 for the pilot), each in pt/es/en, each linked to its source chunk. A card match is answered word for word, with no model call. Cards also carry a voice-ready version: short sentences, no URLs or symbols.
2. **Structured facts.** Data that already exists as data is queried as data: `applications.json` (apps, resources, offline status, evidence), `hardwareCapacity.ts`, a router table built from the LibreMesh firmware selector and OpenWrt Table of Hardware, and live box state. Tools return facts. The model only phrases them. The community-box build exports its TypeScript data (apps, hardware capacity) as JSON, so the agent and the website read the same data.
3. **Document retrieval (RAG).** Hybrid search over chunks: SQLite FTS5 (BM25) plus vectors in sqlite-vec, fused by reciprocal rank. If the top score is below a threshold set on the eval set, the answer is "I don't have a source for that."
4. **Allowlisted web.** Only when online and only after the user agrees. A local SearXNG searches allowlisted domains only (libremesh.org, openwrt.org, the service projects' docs, Coolab, LocNet and other curated network sites). Pages are fetched and cleaned with trafilatura, then chunked as temporary "web" sources. The answer names the site and the date. Each page used goes into a review queue so curators can add it to the corpus.

![Knowledge pipeline: build, ship, on the box](diagrams/knowledge.svg)

**Corpus pipeline.** `corpus/sources.yaml` lists every source with URL or repo path, licence, language, trust tier (official, curated, community, web) and refresh cadence. A build job converts each source to markdown and splits it at headings into chunks of about 300 tokens, each with its heading path, language, source URL and check date. It computes embeddings with one model for every tier (multilingual-e5-small in v1), so one pack serves every box, and changing the model means rebuilding the pack. It refuses a source with no licence, adds an attribution page, and writes a signed, versioned **knowledge pack** (one SQLite file). The pack ships in the image and on the USB, and boxes pull deltas when online. The community-box site is also built and served on the box, so every citation opens a local page, even offline.

**Writing a grounded answer.** The writer model gets only the top chunks (3 on T0, 5 on T1 and up) and a grammar-constrained JSON output: `{answer, cited_chunk_ids, needs_followup}`. A deterministic checker then rejects the answer if a cited id was not in the context, or if a number, command, IP address or product name does not appear in the cited text. If it fails, the user gets the best source passage itself, simplified by a template, plus "want me to read the full guide?" So the model can make the wording worse, but it cannot add facts.

**Languages.** Retrieval works across languages, because the embeddings are multilingual and community-box already ships pt/es copies. When the only source is in another language, the answer says it was translated. Language packs (cards, voices, STT model, UI strings) are separate files, so Bahasa and Hindi can be added without code changes.

**Community knowledge.** Admins can add notes by voice or text, for example "the school router is on the water tank". Notes are stored in the community tier with author and date, and cited as "your community's notes". The network plan from J2 is saved there too.

## Playbooks and the safety model

Every change to the box or a router is made by a playbook: a reviewed, tested YAML file that a plain runner executes. The model can choose a playbook and fill its blanks. It never writes commands.

**Playbook format.** Each playbook declares: an id; titles and explanations in each language; inputs (typed slots, asked one at a time, each with allowed values); preconditions (checks such as free RAM, disk, architecture, internet, router model); steps, each with `check`, `apply`, `verify` and `rollback`; a risk class; and the role needed. Steps are idempotent, so a playbook can be rerun after a power cut. Every run is written to a journal that admins can read and that remote helpers can see when assisting.

![Playbook lifecycle](diagrams/playbook.svg)

**Confirmation in plain words.** Before running, the agent says what will happen, what it costs and how to undo it. For example: "I will install Kolibri, the school library. It uses about 500 MB of memory and 4 GB of space, and your box has room. It takes about 10 minutes, and the other services keep working. Say yes to start." For R1, one clear "yes" after the read-back, or a button press, is enough. R2 also needs the short code.

| Risk class | Examples | Rule |
| --- | --- | --- |
| R0 read-only | box health, service status, list mesh nodes | Runs without asking |
| R1 reversible | install a catalog service, rename a node | Admin, plus confirmation |
| R2 disruptive | change mesh SSID or key, flash a router, remove a service | Admin, confirmation, snapshot first, plus a spoken or typed code |
| R3 never by agent | factory reset, deleting community data, opening ports to the internet | The agent explains how and points to a person |

**Services.** Playbooks wrap the compose files in `community-box/services/*` and the entries in `applications.json`. Images for the pilot services are preloaded on the USB kit into a local registry, so installs work offline. The capacity checks from the M4 work (`buildRecommendation`) decide whether a service fits before the agent offers it. They are ported to Python and tested against the same fixtures as community-box, so the website and the agent always agree. Kiwix has no compose file in community-box yet. M2 adds one, with small pt/es/en ZIM files chosen to fit the storage. Removing a service keeps its data volume unless an R3 human step deletes it.

**LibreMesh.**

- *Plan:* the J2 interview asks about houses, distances, obstacles, power and budget, then uses the router table and the `mesh-network-basics` and `router-selection-guide` docs to draft a plan: number of nodes, models, where to place them, and a shopping list. The plan is saved as a printable page and a community note.
- *Firmware:* for each pilot router model, the build job makes LibreMesh images through the LibreMesh firmware selector (ASU) with a community network profile. The images, checksums and photo guides go into the knowledge pack. The box serves them locally, and runs a TFTP server for recovery flashing where the model needs it.
- *Flash:* a guided checklist with photos, one step per screen ("Is the light blinking? Yes / No"). The box checks results it can see, for example a new node answering at `thisnode.info`.
- *Configure and check:* nodes are reached over the mesh with the same ubus JSON-RPC API that LiMe-App uses, or over SSH with `lime-config`. The exact calls are pinned per LibreMesh release in M0 and covered by tests against a virtual LibreMesh node in CI.

![LibreMesh setup journey](diagrams/mesh.svg)

**Pilot playbook list:** `svc.install` / `svc.status` / `svc.remove` for Kolibri, FileBrowser Quantum and Kiwix · `mesh.plan` · `mesh.firmware.prepare` · `mesh.flash.guide` · `mesh.node.discover` · `mesh.node.configure` · `mesh.health` · `box.health` · `box.storage` · `assist.open` / `assist.close`.

## Interfaces, voice and identity

All channels reach the same agent core. An admin whose Telegram number and phone are paired keeps one session across both, so they can start on Telegram and finish on the box Wi-Fi.

**Web chat (main channel).** A small installable web app (PWA) served by the box on its hotspot and on the mesh, under a short name such as `ajuda.lan`. It is designed for people who read little:

- one question per turn and at most 2 short sentences, with every answer read aloud automatically
- a large hold-to-talk button, plus quick-reply buttons (Yes / No / numbered choices) in place of typing
- a photo or icon on every physical step, and "repeat" and "slower" always visible
- runs on a cheap Android phone with no app to install, and stays under 300 KB before the voice assets

**Voice.** Silero VAD, then Parakeet TDT v3 for speech-to-text (pt, es, en), then the router. Piper reads the answer (pt_BR, es_MX, en_US voices). Speech starts after the first sentence is ready, so the user hears something early. Language is detected on the first turn and can be changed by saying it. For later packs, Piper has a hi_IN voice. Indonesian voices need a licence check, and STT for both languages needs a Whisper-class model.

**Microphone needs HTTPS.** Phone browsers only allow the microphone on HTTPS pages. Option A: each box gets a name under a Coolab domain with a real certificate, renewed when the box is online. Public certificates now last only a few months, so a box offline for longer loses HTTPS. Option B: a small Android app (a WebView wrapper) that the box serves for install, since an app can use the microphone without HTTPS. Last resort: the phone's own recorder app. This must be tested in M0, because it decides whether voice works offline for months.

**Telegram (and WhatsApp later).** Hermes gateway runs the messaging channels, including voice notes. Hermes sends each message to the agent core's model endpoint, so the same router, cards and playbooks answer there too. The core never returns tool calls to Hermes, so each message takes one hop. A model endpoint does not receive the sender's identity, so a small Hermes plugin adds the platform and user id to each turn, and the core checks it against the admin list. M0 confirms this on the pinned Hermes version. Hermes memory stays off, because facts come only from the knowledge pack. Messaging needs internet. When the box is offline, Telegram users get no reply, and the web chat shows a banner saying so.

**Roles.**

| Role | How they get it | Can do |
| --- | --- | --- |
| Visitor | Anyone on the box Wi-Fi or mesh | Ask questions, read guides, R0 checks |
| Admin | Pairing code at the box, or an allowlisted Telegram number | R1 and R2 playbooks, add notes, invite admins |
| Remote helper | Invited by an admin for a set time | Read the journal and state, suggest playbooks for an admin to confirm, use the KVM link if one is set up |

## Distribution, first boot and remote help

**Image.** One image per architecture: arm64 built with pi-gen, amd64 built with mkosi or live-build, both on Debian. Each holds Docker, the agent core, prebuilt native llama.cpp, the T0 models, the knowledge pack, the web app, a local registry with the pilot service images, and the pilot router firmware. Builds are reproducible in CI, with pinned versions and SHA256 checksums, following the edge-llm-autoinstall USB v2 manifest.

**USB kit.** The same contents for both architectures, plus the T1 and T2 models, all language packs and the photo guides. The kit carries the images to flash from a laptop, can install onto an existing Debian, and can update a box with no internet. `prepare-usb.sh` and `usb_manifest.py` from edge-llm-autoinstall are the starting point.

**First boot.** The box opens a Wi-Fi hotspot whose name and QR code are printed on a sticker. Joining it opens the chat. Then a fixed wizard runs, with no model involved:

1. Choose the language by tapping a flag or saying it.
2. Set the clock from the phone. Without its optional battery, the Pi 5 clock resets when power is lost, and certificates and logs need the right time.
3. Pair the first admin with the code shown on the box (a sticker or an HDMI screen).
4. Name the community and the box.
5. Check the hardware tier, storage and power, and say plainly what the box can and cannot do.
6. Connect to the internet, optionally (cable, Starlink or the phone).
7. Start J2: "Let's plan your network."

**Remote help.** An admin can say "call for help". The box then opens an outbound-only WireGuard tunnel to a Coolab coordination server (for example Headscale) for a set time, 2 hours by default. A banner stays visible while a helper is connected, and the tunnel closes on its own. Allies who ship a KVM device (PiKVM- or JetKVM-class) get a runbook to plug it in and use the same tunnel. Helpers can see the journal and suggest playbooks, but an admin on site still confirms R2 actions.

**Updates.** Agent releases and knowledge packs are signed. They install only after an admin confirms, and the previous version is kept for one-step rollback. A box that never goes online still gets updates from a newer USB kit.

## Evaluation and improvement loop

A release ships only when it passes the gates below on real T0 hardware. The harness extends what already exists: `run_eval.py`, the R15 gate and `corpus_loop.py` from local-hermes, and `benchmark_suite.py` from edge-llm-autoinstall.

| Suite | What it measures | Size for the pilot | Release gate |
| --- | --- | --- | --- |
| E1 Grounding | correct citation, saying "no source" when there is none | 300 questions (100 per language), 60 with no answer in the corpus | ≥90% correct citations, 0 invented answers |
| E2 Routing | intent and playbook choice, including speech-to-text errors and low-literacy wording | 500 utterances, many collected in partner workshops | 0 wrong R1/R2 triggers, ≥90% correct route |
| E3 Playbooks | check / apply / verify / rollback in an arm64 VM and on virtual LibreMesh nodes (OpenWrt x86 in QEMU) | every playbook | 100% pass, rollback tested |
| E4 Voice | word error rate and time to first spoken word | 30 min of recorded speech per language, recorded with consent | Time to first word within the targets in Users and jobs |
| E5 Hardware | RAM peak, swap, temperature, latency per tier | nightly, on a lab Pi 5 4GB, Pi 5 8GB and a NUC | no out-of-memory kill, no throttling under a 1-hour soak test |
| E6 Field | task completion and human interventions | pilot sessions | the pilot success criteria |

**Traces.** Each turn is logged on the box: transcript, route, chunks used, playbook, checker result and latency, with personal data removed. Curators see a review screen that groups frequent questions. **The main improvement is turning frequent questions into reviewed answer cards.** Every new card moves a question from the model path to the fixed path, which is faster and safer on a Pi.

**Model upgrades, in order, each kept only if it beats the gates:** the pilot already ships (1) rules and (2) a calibrated TF-IDF plus logistic regression classifier trained on the E2 set, the step local-hermes recommends. After it come (3) a LoRA for the writer model, for plain-language rewrites and valid JSON, trained on 300+ reviewed traces with the Colab pipeline from edge-llm-autoinstall; (4) a small fine-tuned encoder for routing, only if (2) misses a slice that can be measured.

## Roadmap

```mermaid
gantt
    title Community Box Agent roadmap
    dateFormat YYYY-MM-DD
    axisFormat %b
    section Build
    M0 Measure and decide     :m0, 2026-12-14, 2027-01-08
    Gate G1                   :milestone, 2027-01-08, 0d
    M1 Grounded answers       :m1, 2027-01-11, 2027-02-05
    M2 Voice and playbooks    :m2, 2027-02-08, 2027-03-05
    Gate G2                   :milestone, 2027-03-05, 0d
    M3 Image and rehearsal    :m3, 2027-03-08, 2027-03-19
    section Field
    Pilot starts              :milestone, 2027-03-22, 0d
    Field pilot               :p, 2027-03-22, 2027-04-30
    After the pilot           :a, 2027-05-03, 2027-06-25
```

Each milestone ends with a gate. Work does not move on until the gate passes. M0 includes the year-end holidays, so it is kept small.

1. **M0 Measure and decide** (Dec 14 – Jan 8). Create `coolabnet/community-box-agent` with this spec and ADRs. Measure T0 on a real Pi 5 4GB: writer model latency at 4K context, Parakeet load time, RAM with 2 services running. Test microphone over HTTPS from Android phones on the box hotspot. Pick the 2 pilot routers and pin LibreMesh ubus calls for them. Write `sources.yaml`. Pin the Hermes version and confirm that a plugin can pass the sender's identity to the core. **Gate G1:** T0 latency and the certificate plan are confirmed, and open decisions 1 and 2 are answered.
2. **M1 Grounded answers** (Jan 11 – Feb 5). Agent core with the rules router, the TF-IDF classifier and session state. Knowledge pack build. Hybrid retrieval, writer prompt and grounding checker. First 60 answer cards. Text web chat. E1 and E2 suites running in CI. **Gate:** E1 at 90% correct citations with 0 invented answers, on text.
3. **M2 Voice and playbooks** (Feb 8 – Mar 5). Voice in and out, admin pairing, roles. Playbook runner and the pilot playbooks, with E3 on virtual LibreMesh nodes. J2 planning interview. Kiwix compose file and ZIM selection. Hermes gateway with Telegram calling the core, plus the identity plugin. **Gate G2:** E1–E3 pass on T0 hardware.
4. **M3 Image and rehearsal** (Mar 8 – Mar 19). arm64 and amd64 images, USB kit, 150 cards. 1-hour soak tests (E5). A rehearsal with a partner facilitator who has not seen the project, using real routers. **Gate:** a facilitator gets from a sealed box to 1 service and 2 mesh nodes without help from the team.
5. **Field pilot** (from Mar 22, about 6 weeks). 1–2 communities, the champion in the lead, remote help available. Collect traces and E6 results.
6. **After the pilot** (May – Jun). Review the traces. Turn them into cards and the classifier step. Train the LoRA if there are 300+ reviewed traces. WhatsApp relay, Bahasa and Hindi packs, backups and updates (J9).

## Repository layout

The agent core is Python (FastAPI, SQLite) for its ML and tooling ecosystem. It needs about 150 MB of RAM, which fits T0.

```
community-box-agent/
  core/        router, session state, grounding checker, policy, playbook runner,
               OpenAI-compatible endpoint for Hermes, turn API for web and voice
  playbooks/   YAML playbooks + per-playbook tests
  corpus/      sources.yaml, ingest and build scripts -> signed knowledge pack
  cards/       answer cards per language (pt, es, en; more as packs)
  voice/       VAD, STT and TTS wrappers, language packs
  web/         PWA chat
  hermes/      gateway config, identity plugin, T2 tool allowlist
  profiles/    tier profiles (T0, T1, T2): models, context, residency
  image/       pi-gen, mkosi, USB kit (from edge-llm-autoinstall)
  eval/        E1-E5 suites, gates, trace review tool
  docs/        this spec, decision records (ADRs)
```

community-box stays the source of docs, `services/` and `applications.json`. The agent repo pins a community-box commit for each knowledge pack. local-hermes stays the lab for model and serving experiments. Results move into `profiles/` only after the E5 gate on target hardware.

## Risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| T0 too slow with voice and services running | Users give up | Cards and the fixed path first, speech starts after the first sentence, a T1/T2 box on the mesh serves the model, measured in M0 |
| No microphone over plain HTTP | No voice offline | Certificate plan tested in M0, plus the phone-recorder fallback |
| Speech-to-text fails on rural accents or code-switching | Wrong routes | Confirm the route before R1/R2 actions, buttons always offered, workshop audio in E4 |
| Router models change or go out of stock | Flash guides break | 2 pinned models, firmware and guides versioned in the pack, the router table refreshed each release |
| LibreMesh or OpenWrt API changes | Node playbooks break | Calls pinned per release, virtual-node tests in CI |
| Model or voice licences block redistribution | Image cannot be shared | Licence check in the build, opt-in downloads for restricted files |
| Corpus goes stale or contains errors | Wrong cited answers | Check dates on chunks, curator review queue, community feedback button on every answer |
| 3-month pilot window | Scope slips | Pilot scope fixed to the J1–J8 rows marked Yes, everything else waits |
| T0 runs out of memory with services, voice and Telegram on | Slow or crashing box | 8GB boxes for the pilot, unloading under memory pressure, a smaller speech model fallback, E5 soak tests |
| Hermes changes fast, or stops passing the sender's identity | Telegram admins cannot act, or the wrong person can | Pinned Hermes version, identity plugin covered by CI tests, R2 always confirmed on site |
| The optional T2 agent loop tries to act outside playbooks | Unsafe changes | Only playbook and read-only tools exposed, no terminal toolset, answers pass the grounding checker |

## Sources

- [coolabnet/community-box](https://github.com/coolabnet/community-box): docs, `services/`, `applications.json`, the M4 applications plan, the LibreMesh guides
- [luandro/local-hermes](https://github.com/luandro/local-hermes): LEARNINGS.md (merged LoRA, native build, prompt size), research on deterministic shortcuts and small-model routing, the eval harness
- [luandro/edge-llm-autoinstall](https://github.com/luandro/edge-llm-autoinstall): hardware detection, Pi 5 4GB profile, agent model evidence, USB v2 kit
- [Hermes Agent hooks](https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks) and [messaging gateway](https://hermes-agent.nousresearch.com/docs/user-guide/messaging/)
- [LibreMesh getting started and firmware selector](https://a-gave.github.io/libremesh.github.io/getting-started.html)
- [EmbeddingGemma](https://huggingface.co/blog/embeddinggemma) (a possible later embedding upgrade)
- [Piper voices](https://github.com/rhasspy/piper) (licences vary by voice)
