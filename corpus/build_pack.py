#!/usr/bin/env python3
"""Build the unsigned knowledge pack (M0 scaffold, issue #9).

Stdlib only. Reads sources.yaml, applies the ADR 0005 licence gate, and
writes a versioned SQLite pack (FTS5 chunks + meta table).

M0 scaffold note: the pack is UNSIGNED in M0; pack signing lands in M1.
Chunks are placeholders (source title + description).
Full ingest, ~300-token chunking and embeddings (multilingual-e5-small v1)
land in M1. Link-only sources are recorded in the manifest but get no
chunks: the gate refuses to copy them.

Gate rules:
  - missing licence (or name/url-or-path/language/redistribute/trust_tier/
    refresh_cadence), or a trust_tier/refresh_cadence outside its enum
    -> violation
  - redistribute=false -> always "link-only", never copied
  - redistribute=true with a licence outside the allowlist -> violation
    (build fails, exit 1)
  - redistribute=false, or a non-allowlisted (e.g. share-alike) licence
    with redistribute=false -> "link-only", not a violation
Exit nonzero on any gate violation; --check builds nothing.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

PACK_VERSION = "0.1.0"
SCHEMA_VERSION = "1"
EMBEDDING_MODEL = "multilingual-e5-small v1"
ALLOWLIST = {"Apache-2.0", "MIT", "CC-BY-3.0", "CC-BY-4.0", "CC-BY"}
TRUST_TIERS = {"official", "curated", "community"}
REFRESH_CADENCES = {
    "daily",
    "weekly",
    "monthly",
    "quarterly",
    "annually",
    "on-change",
    "manual",
}
REQUIRED_FIELDS = (
    "name",
    "licence",
    "language",
    "redistribute",
    "trust_tier",
    "refresh_cadence",
)


class SourceParseError(ValueError):
    """Malformed sources file; message carries the offending line number."""


def strip_inline_comment(line):
    in_single = in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or line[i - 1] in " \t":
                return line[:i]
    return line


def unquote(value, lineno):
    value = value.strip()
    if value and value[0] in "\"'":
        quote = value[0]
        if len(value) < 2 or value[-1] != quote:
            raise SourceParseError(
                f"line {lineno}: unterminated quoted value: {value!r}"
            )
        if quote in value[1:-1]:
            raise SourceParseError(
                f"line {lineno}: unexpected quote in quoted value: {value!r}"
            )
        return value[1:-1]
    if value and value[-1] in "\"'":
        raise SourceParseError(
            f"line {lineno}: unterminated quoted value: {value!r}"
        )
    return value


def parse_kv(content, entry, lineno):
    key, sep, value = content.partition(":")
    if not sep:
        raise SourceParseError(
            f"line {lineno}: expected 'key: value' (missing ':'): {content!r}"
        )
    key = key.strip()
    if not key or not all(ch.isalnum() or ch in "_-" for ch in key):
        raise SourceParseError(f"line {lineno}: invalid key: {key!r}")
    if key in entry:
        raise SourceParseError(
            f"line {lineno}: duplicate key {key!r} in source entry"
        )
    value = unquote(value, lineno)
    if key in REQUIRED_FIELDS and not value.strip():
        raise SourceParseError(
            f"line {lineno}: missing {key} "
            "(empty or whitespace-only value)"
        )
    if key == "redistribute":
        low = value.strip().lower()
        if low == "true":
            value = True
        elif low == "false":
            value = False
    entry[key] = value


def parse_sources(text):
    """Minimal strict YAML-subset parser (stdlib has no YAML).

    Supported indentation subset only (values are scalars):
      sources:                 indent 0, once, no other top-level content
        - name: ...            indent 2 list item
          licence: ...         indent 4 keys
    or a bare top-level list (indent 0 items, indent 2 keys).
    Anything else -- duplicate keys, a line without a colon, an
    unterminated quote, unexpected indentation or top-level content --
    raises SourceParseError naming the offending line.
    `text` is the decoded sources text (main() reads and hashes the
    bytes once, then passes the text here). For backwards compatibility
    a Path or bytes is also accepted.
    """
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    elif isinstance(text, os.PathLike):
        text = Path(text).read_text(encoding="utf-8")

    entries = []
    current = None
    seen_sources = False
    entry_indent = None  # indent of "-" items: 2 under sources:, 0 bare
    key_indent = None  # indent of an entry's keys: entry_indent + 2

    def start_entry(rest, lineno):
        nonlocal current
        current = {}
        entries.append(current)
        if rest:
            parse_kv(rest, current, lineno)

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = strip_inline_comment(raw).rstrip()
        if not line.strip():
            continue
        leading = line[:len(line) - len(line.lstrip())]
        if "\t" in leading:
            raise SourceParseError(
                f"line {lineno}: tab indentation is not supported: {raw!r}"
            )
        indent = len(line) - len(line.lstrip())
        content = line.strip()
        is_item = content == "-" or content.startswith("- ")

        def unsupported():
            raise SourceParseError(
                f"line {lineno}: unsupported indentation ({indent} spaces): "
                f"{content!r}"
            )

        if indent == 0:
            if content == "sources:" and not seen_sources and not entries:
                seen_sources = True
                entry_indent, key_indent = 2, 4
                continue
            if is_item and not seen_sources:
                if entry_indent is None:
                    entry_indent, key_indent = 0, 2
                elif entry_indent != 0:
                    unsupported()
                start_entry(content[1:].strip(), lineno)
                continue
            raise SourceParseError(
                f"line {lineno}: unexpected top-level content: {content!r}"
            )
        if indent == 2:
            if entry_indent == 2 and is_item:
                start_entry(content[1:].strip(), lineno)
                continue
            if entry_indent == 0 and key_indent == 2 and current is not None \
                    and not is_item:
                parse_kv(content, current, lineno)
                continue
            unsupported()
        if indent == 4:
            if entry_indent == 2 and current is not None and not is_item:
                parse_kv(content, current, lineno)
                continue
            unsupported()
        unsupported()
    return entries


def is_allowlisted(licence):
    if not licence:
        return False
    return licence.strip().upper() in {a.upper() for a in ALLOWLIST}


def validate(entries):
    """Return (results, violation_count).

    results: list of dicts {entry, status, reasons} with status one of
    "copy", "link-only", "violation".
    """
    results = []
    seen_names = set()
    for entry in entries:
        reasons = []
        name = entry.get("name")
        licence = entry.get("licence")
        redistribute = entry.get("redistribute")
        if isinstance(redistribute, str):
            low = redistribute.strip().lower()
            if low in ("true", "false"):
                redistribute = entry["redistribute"] = low == "true"

        for field in REQUIRED_FIELDS:
            value = entry.get(field)
            if isinstance(value, str):
                value = entry[field] = value.strip()
            if value in (None, ""):
                reasons.append(f"missing {field}")
        trust_tier = entry.get("trust_tier")
        if isinstance(trust_tier, str) and trust_tier.strip():
            trust_tier = entry["trust_tier"] = trust_tier.strip().lower()
            if trust_tier not in TRUST_TIERS:
                reasons.append(
                    f"invalid trust_tier {trust_tier!r} "
                    f"(expected one of {sorted(TRUST_TIERS)})"
                )
        refresh_cadence = entry.get("refresh_cadence")
        if isinstance(refresh_cadence, str) and refresh_cadence.strip():
            refresh_cadence = entry["refresh_cadence"] = (
                refresh_cadence.strip().lower()
            )
            if refresh_cadence not in REFRESH_CADENCES:
                reasons.append(
                    f"invalid refresh_cadence {refresh_cadence!r} "
                    f"(expected one of {sorted(REFRESH_CADENCES)})"
                )
        if not (entry.get("url") or entry.get("path")):
            reasons.append("missing url/path")
        if not licence:
            reasons.append("no licence: gate refuses source (ADR 0005)")
        if name:
            if name in seen_names:
                reasons.append(f"duplicate source name: {name}")
            seen_names.add(name)

        if reasons:
            status = "violation"
        elif redistribute is True and not is_allowlisted(licence):
            reasons.append(
                f"redistribute=true but licence {licence!r} not in "
                f"allowlist {sorted(ALLOWLIST)}: refuse copy"
            )
            status = "violation"
        elif redistribute is False:
            if is_allowlisted(licence):
                reasons.append("redistribute=false: linked, not copied")
            else:
                reasons.append(
                    f"licence {licence!r} not allowlisted/share-alike: "
                    "linked, not copied"
                )
            status = "link-only"
        elif redistribute is True:
            status = "copy"
        else:  # pragma: no cover - missing/invalid redistribute caught above
            reasons.append("redistribute must be true or false")
            status = "violation"

        results.append({"entry": entry, "status": status, "reasons": reasons})
    return results, sum(1 for r in results if r["status"] == "violation")


def location(entry):
    return entry.get("url") or entry.get("path") or ""


def print_report(results, sources_path, sha256):
    print("M0 scaffold: knowledge-pack licence gate (ADR 0005)")
    print(f"sources: {sources_path} (sha256 {sha256})")
    print(f"allowlist (copy): {', '.join(sorted(ALLOWLIST))}")
    for r in results:
        e = r["entry"]
        label = e.get("name") or "<unnamed>"
        detail = "; ".join(r["reasons"])
        suffix = f" - {detail}" if detail else ""
        print(
            f"- {label}: licence={e.get('licence')!r} "
            f"redistribute={e.get('redistribute')!r} -> {r['status']}{suffix}"
        )
    copies = sum(1 for r in results if r["status"] == "copy")
    links = sum(1 for r in results if r["status"] == "link-only")
    viols = sum(1 for r in results if r["status"] == "violation")
    print(f"summary: {copies} copy, {links} link-only, {viols} violation(s)")
    return viols


def build_pack(results, sources_bytes, output):
    output = Path(output)
    manifest = []
    for r in results:
        e = r["entry"]
        manifest.append(
            {
                "name": e.get("name"),
                "url": e.get("url"),
                "path": e.get("path"),
                "licence": e.get("licence"),
                "language": e.get("language"),
                "trust_tier": e.get("trust_tier"),
                "refresh_cadence": e.get("refresh_cadence"),
                "redistribute": e.get("redistribute"),
                "status": r["status"],
            }
        )
    copy_results = [r for r in results if r["status"] == "copy"]

    # Atomic build: write a temp sibling, commit+close, then os.replace()
    # onto the destination. On any failure the previous pack stays intact
    # and the temp file (plus any sqlite sidecars) is removed.
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".tmp", dir=str(output.parent)
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.unlink()
        conn = sqlite3.connect(str(tmp_path))
        try:
            conn.executescript(
                """
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE sources (
                    name TEXT NOT NULL,
                    url TEXT,
                    path TEXT,
                    licence TEXT NOT NULL,
                    language TEXT NOT NULL,
                    trust_tier TEXT NOT NULL,
                    refresh_cadence TEXT NOT NULL,
                    redistribute INTEGER NOT NULL,
                    status TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE chunks USING fts5(
                    chunk_id UNINDEXED,
                    source_name UNINDEXED,
                    title,
                    body,
                    url UNINDEXED,
                    language UNINDEXED,
                    licence UNINDEXED
                );
                """
            )
            meta = {
                "pack_version": PACK_VERSION,
                "schema_version": SCHEMA_VERSION,
                "embedding_model": EMBEDDING_MODEL,
                "sources_sha256": hashlib.sha256(sources_bytes).hexdigest(),
                "sources_manifest": json.dumps(manifest, ensure_ascii=False),
                "source_count": str(len(manifest)),
                "chunk_count": str(len(copy_results)),
                "scaffold": "M0: placeholder chunks (title + description); "
                            "unsigned pack; full chunking, embeddings and "
                            "signing land in M1",
            }
            conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                sorted(meta.items()),
            )
            conn.executemany(
                "INSERT INTO sources (name, url, path, licence, language, "
                "trust_tier, refresh_cadence, redistribute, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        m["name"],
                        m["url"],
                        m["path"],
                        m["licence"],
                        m["language"],
                        m["trust_tier"],
                        m["refresh_cadence"],
                        1 if m["redistribute"] else 0,
                        m["status"],
                    )
                    for m in manifest
                ],
            )
            for i, r in enumerate(copy_results, start=1):
                e = r["entry"]
                # M0 placeholder chunk: title + description, no ingest yet.
                body = e.get("description") or e.get("name") or ""
                conn.execute(
                    "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        f"chunk-{i:04d}",
                        e.get("name"),
                        e.get("name"),
                        body,
                        location(e),
                        e.get("language"),
                        e.get("licence"),
                    ),
                )
            conn.commit()
        finally:
            conn.close()
        os.replace(tmp_path, output)
    except BaseException:
        for leftover in (
            tmp_path,
            Path(str(tmp_path) + "-journal"),
            Path(str(tmp_path) + "-wal"),
            Path(str(tmp_path) + "-shm"),
        ):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return manifest, copy_results


def main(argv=None):
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="validate only; build nothing")
    parser.add_argument("--sources", type=Path, default=here / "sources.yaml",
                        help="source list (default: sources.yaml by this script)")
    parser.add_argument("--output", type=Path,
                        default=here / "knowledge-pack.sqlite3",
                        help="pack file to build (default: knowledge-pack.sqlite3 "
                             "next to this script)")
    args = parser.parse_args(argv)

    if not args.sources.is_file():
        print(f"error: sources file not found: {args.sources}", file=sys.stderr)
        return 2
    try:
        sources_bytes = args.sources.read_bytes()
        sha256 = hashlib.sha256(sources_bytes).hexdigest()
        entries = parse_sources(sources_bytes.decode("utf-8"))
    except SourceParseError as exc:
        print(f"error: {args.sources}: {exc}", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read {args.sources}: {exc}", file=sys.stderr)
        return 2
    if not entries:
        print(f"error: no sources found in {args.sources}", file=sys.stderr)
        return 1

    results, violations = validate(entries)
    print_report(results, args.sources, sha256)

    if violations:
        print(f"error: {violations} gate violation(s); refusing to build pack",
              file=sys.stderr)
        return 1
    if args.check:
        print("check OK: no gate violations, nothing built")
        return 0

    try:
        manifest, copy_results = build_pack(
            results, sources_bytes, args.output
        )
    except (OSError, sqlite3.Error) as exc:
        print(f"error: cannot build {args.output}: {exc}", file=sys.stderr)
        return 1
    print("M0 scaffold: placeholder chunks only (title + description); "
          "full chunking + embeddings come in M1")
    print(f"built {args.output}: pack_version={PACK_VERSION} "
          f"embedding_model={EMBEDDING_MODEL} "
          f"sources={len(manifest)} chunks={len(copy_results)} "
          f"sources_sha256={sha256}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
