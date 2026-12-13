# Knowledge pack (M0 scaffold)
One versioned SQLite pack for every tier (ADR 0005); M0 builds placeholder chunks only. M0 produces an UNSIGNED pack.
Validate licences: `python3 corpus/build_pack.py --check` (exit 1 on a gate violation).
Build: `python3 corpus/build_pack.py` -> `corpus/knowledge-pack.sqlite3` (FTS5 chunks + meta).
Gate: `redistribute:false` always means link-only (never copied, even with an allowlisted licence). `redistribute:true` requires an allowlisted licence (Apache-2.0/MIT/CC-BY in `sources.yaml`) or the build FAILS (exit 1).
Meta pins pack/schema versions, `multilingual-e5-small v1`, and the sha256 of `sources.yaml`.
Link-only sources appear in the manifest but get no chunks.
M1: real ingest, ~300-token heading chunks, embeddings, attribution page, pack signing.
M1 also: pin a community-box commit and add "applies to" tags per chunk.
