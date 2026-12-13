# Community Box Agent

A local-first assistant that runs on a Raspberry Pi 5 8GB and helps people with little digital experience start their own **LibreMesh** network and **community server**, by voice, text or buttons, in Portuguese, Spanish and English.

- Steps, numbers and compatibility answers come only from reviewed cards, data and templates. A small model only explains concepts, and only checked sentences are spoken. With no source, it says so.
- It changes the box or a router only through reviewed playbooks, after a plain-words confirmation. Each run is a saved workflow, so after a power cut the box checks what happened and guides recovery. Router flashing is irreversible (R2-H) and has a tested cable recovery procedure.
- It works offline. Internet adds Telegram, updates and remote help.

![System architecture](docs/diagrams/system.svg)

## Read first

- [docs/SPEC.md](docs/SPEC.md): the full spec and roadmap (draft v0.3)
- [docs/adr/](docs/adr/): decision records
- [docs/reviews/2026-12-12-design-debate.md](docs/reviews/2026-12-12-design-debate.md): the design review and owner decisions behind v0.3
- [docs/architecture.html](docs/architecture.html): the illustrated architecture page (open it in a browser)

## Status

Design stage, spec v0.3. Milestone M0 runs the decision experiments on real hardware: phone bootstrap and voice transport, the Hermes turn-API go/no-go, power-cut recovery, and cable flashing on the pilot router revision. The roadmap is capability-ordered and its dates are estimates. The field pilot starts when a representative champion completes the essential journey alone, offline, including recovery from an interruption.

## Related repositories

- [coolabnet/community-box](https://github.com/coolabnet/community-box): docs, service compose files and the applications catalog, used as the knowledge source
- [luandro/local-hermes](https://github.com/luandro/local-hermes): lab for small-model serving and evaluation
- [luandro/edge-llm-autoinstall](https://github.com/luandro/edge-llm-autoinstall): hardware detection, model profiles and the offline USB kit
- [coolabnet/mesha](https://github.com/coolabnet/mesha): the earlier agent prototype, superseded by this repo. Reuse its LibreMesh read-only collectors (`adapters/mesh/`), rollout scripts with drift check and rollback (`skills/mesh-rollout/`), service compose files, playbook drafts and known-issue notes

## Diagrams

The SVGs in `docs/diagrams/` are generated from one script so they stay consistent. Edit the source, not the SVG files, in `tools/`: `python3 tools/diagrams.py tools/architecture.template.html docs/architecture.html` rebuilds the page.
