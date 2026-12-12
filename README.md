# Community Box Agent

A local-first assistant that runs on a Raspberry Pi 5 or larger and helps people with little digital experience start their own **LibreMesh** network and **community server**, by voice or text, in Portuguese, Spanish and English.

- It answers only from sources it can show, and says so when it has none.
- It changes the box or a router only through reviewed playbooks, after a plain-words confirmation, and can undo them.
- It works offline. Internet adds Telegram, allowlisted web search, updates and remote help.

![System architecture](docs/diagrams/system.svg)

## Read first

- [docs/SPEC.md](docs/SPEC.md): the full spec and roadmap (draft v0.2)
- [docs/adr/](docs/adr/): decision records
- [docs/architecture.html](docs/architecture.html): the illustrated architecture page (open it in a browser)

## Status

Design stage. Milestone M0 (Dec 14, 2026 – Jan 8, 2027) measures the Pi 5 tiers, tests the microphone over HTTPS, pins the pilot routers and the Hermes version. The field pilot starts March 22, 2027.

## Related repositories

- [coolabnet/community-box](https://github.com/coolabnet/community-box): docs, service compose files and the applications catalog, used as the knowledge source
- [luandro/local-hermes](https://github.com/luandro/local-hermes): lab for small-model serving and evaluation
- [luandro/edge-llm-autoinstall](https://github.com/luandro/edge-llm-autoinstall): hardware detection, model profiles and the offline USB kit

## Diagrams

The SVGs in `docs/diagrams/` are generated from one script so they stay consistent. Edit the source, not the SVG files, in `tools/`: `python3 tools/diagrams.py tools/architecture.template.html docs/architecture.html` rebuilds the page.
