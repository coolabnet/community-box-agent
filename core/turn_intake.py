"""Reference turn intake for the versioned turn API (SPEC.md:299-317, ADR 0018).

The core side of the Turn-API contract. Every turn is checked in a fixed
order -- API version + gateway allowlist, then identity, then duplicate
event id, then per-chat order key -- and only then dispatched to a handler.
The order key is validated AFTER the duplicate lookup, so a redelivered
turn is dropped as a duplicate even if its copy carries a broken key.
Accepted turns are saved (event id + result + last order key) in one
transaction before any reply is enqueued into the persisted outbox, so a
restart can neither lose a turn nor run it twice (SPEC.md:303-317).

Identity: Telegram/WhatsApp ids are bounded, convertible ASCII decimals;
missing, malformed or unenrolled ids are rejected and journalled, never
treated as a visitor. A web turn is an admin only through a verified
session; a sessionless web turn is a visitor even if it claims an enrolled
id (SPEC.md:299).

Stdlib only. Persistence is SQLite at the caller-supplied data-partition
path. This module is the reference intake both gateway adapters (Hermes
and the native adapter) must match; see contract/test_delivery_cases.py.
"""

from __future__ import annotations

import base64
import inspect
import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone

SEVEN_DAYS_SECONDS = 7 * 24 * 60 * 60
CHALLENGE_TTL_SECONDS = 24 * 60 * 60
SESSION_TTL_SECONDS = 12 * 60 * 60

# A user id must be a convertible decimal that fits in 63 bits, given as
# ASCII digits (no unicode digits, no signs, no separators), and short.
_MAX_ID_DIGITS = 19
_MAX_ID_VALUE = 2 ** 63 - 1

ACCEPTED = "accepted"
DUPLICATE = "duplicate"
REJECTED_LATE = "rejected_late"
REJECTED_IDENTITY = "rejected_identity"
REJECTED_VERSION = "rejected_version"
REJECTED_MALFORMED = "rejected_malformed"
REJECTED_ANSWER = "rejected_answer"

_WEB_PLATFORMS = {"web", "web_chat", "webchat", "web-chat"}
_NUMERIC_PLATFORMS = {"telegram", "whatsapp", ""}
_BUTTON_KINDS = {
    "button", "button_press", "buttonpress", "callback", "callback_query",
    "inline_button", "inlinebutton",
}
_VOICE_KINDS = {"voice", "voice_note", "voicenote", "audio", "audio_note"}
_PHOTO_KINDS = {"photo", "image", "picture"}
# Outgoing photo steps (SPEC.md:317) must carry an actual photo reference.
_OUTGOING_PHOTO_KINDS = {"photo_step"} | _PHOTO_KINDS
_AFFIRMATIVE_ANSWERS = {"yes", "y", "sim", "sí", "si", "confirm", "confirmed", "ok"}
_NEGATIVE_ANSWERS = {
    "no", "n", "nao", "não", "cancel", "cancelled", "canceled", "decline",
    "declined", "reject", "rejected", "refuse", "refused", "stop",
}
RESEND_REQUEST_TEXT = (
    "That message arrived out of order, so it did not run. "
    "Please send it again if it still matters."
)
_PHOTO_REF_REQUIRED = (
    "an outgoing photo step must carry an actual photo reference "
    "(bytes or a path / asset id)"
)


# --------------------------------------------------------------------------
# small normalization helpers
# --------------------------------------------------------------------------

def _first(mapping, *keys, default=None):
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _norm_id(value):
    """Normalize an id (int or non-empty str) to str, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _norm_decimal_id(value):
    """Bounded, convertible decimal id: ASCII digits only, 1..19 digits,
    value in 1..2**63-1. Unicode digits ("٤٢") and non-convertibles ("²")
    are malformed, not ids."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 0 < value <= _MAX_ID_VALUE else None
    if isinstance(value, str):
        stripped = value.strip()
        if not (1 <= len(stripped) <= _MAX_ID_DIGITS):
            return None
        if not (stripped.isascii() and stripped.isdecimal()):
            return None
        number = int(stripped)  # safe: ascii decimals always convert
        return str(number) if 0 < number <= _MAX_ID_VALUE else None
    return None


def _norm_user_id(value, numeric_required):
    """Normalize a user id. Numeric platforms (Telegram/WhatsApp) require a
    bounded convertible decimal id; anything else is malformed
    (SPEC.md:299, 311)."""
    if numeric_required:
        return _norm_decimal_id(value)
    return _norm_id(value)


def _norm_order_key(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value <= _MAX_ID_VALUE else None
    if isinstance(value, str):
        stripped = value.strip()
        if 1 <= len(stripped) <= _MAX_ID_DIGITS and stripped.isascii() \
                and stripped.isdecimal():
            number = int(stripped)
            return number if number <= _MAX_ID_VALUE else None
    return None


def _is_affirmative(text):
    return isinstance(text, str) and text.strip().lower() in _AFFIRMATIVE_ANSWERS


def _answer_token(value):
    """First token of a declared answer value, so "no:op-1" / "yes op-1"
    declare a decline / an affirmative. Booleans declare yes/no."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if not text:
        return None
    for sep in (":", "_", "-", "/", " "):
        if sep in text:
            text = text.split(sep, 1)[0].strip()
            break
    return text or None


def _is_affirmative_answer(value):
    return _answer_token(value) in _AFFIRMATIVE_ANSWERS


def _is_negative_answer(value):
    return _answer_token(value) in _NEGATIVE_ANSWERS


def _declared_button_answer(turn):
    """The semantic answer a button turn declares, or None.

    Explicit answer fields (answer / answer_value / button_answer /
    semantic_answer, top-level or in a button/payload mapping) declare
    strictly: any non-empty value is the declared answer and must be
    affirmative. Looser fields (value / callback_data / action / a button
    label) often carry an operation id or gateway noise instead, so they
    declare only when they carry a recognisable affirmative or decline.
    """
    def _present(value):
        return isinstance(value, bool) or (
            isinstance(value, str) and bool(value.strip()))

    for key in ("answer", "answer_value", "button_answer", "semantic_answer"):
        value = _first(turn, key)
        if _present(value):
            return value
    for container_key in ("button", "payload"):
        container = turn.get(container_key)
        if isinstance(container, dict):
            for key in ("answer", "answer_value", "button_answer",
                        "semantic_answer", "button_value", "value"):
                value = _first(container, key)
                if _present(value):
                    return value
    loose = [_first(turn, key) for key in (
        "value", "button_value", "callback_data", "callbackdata",
        "button_data", "data", "action", "button_action")]
    button = turn.get("button")
    if isinstance(button, dict):
        loose.extend(_first(button, key) for key in ("action", "label", "text", "title"))
    elif _present(button):
        loose.append(button)
    payload = turn.get("payload")
    if isinstance(payload, dict):
        loose.append(_first(payload, "action"))
    for value in loose:
        if _is_affirmative_answer(value) or _is_negative_answer(value):
            return value
    return None


def _is_affirmative_turn_answer(turn, kind):
    """R-9: one affirmative-answer rule for text and button turns alike.

    A turn carrying an operation id answers a challenge. Text turns must
    say yes. Button turns must declare yes when they declare an answer
    at all, and a button whose text is a decline ("no", cancel, ...) is
    a decline however it is labelled; a bare Yes-button press (no
    declared answer, no decline text) is affirmative by its nature
    (SPEC.md:171,314). Binding (actor + channel) is still enforced by
    consume_challenge, exactly as for text turns.
    """
    if kind in _BUTTON_KINDS:
        declared = _declared_button_answer(turn)
        if declared is not None:
            return _is_affirmative_answer(declared)
        return not _is_negative_answer(_first(turn, "text", "body", "content"))
    return _is_affirmative(_first(turn, "text", "body", "content"))


def _norm_version(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        stripped = value.strip().lower().lstrip("v")
        return stripped or None
    return None


def _norm_platform(value):
    if isinstance(value, str):
        return value.strip().lower().replace("-", "_")
    return ""


def _now_from_clock(clock):
    if clock is None:
        return time.time()
    value = None
    if callable(clock):
        value = clock()
    elif hasattr(clock, "now"):
        value = clock.now()
    else:
        value = clock
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float(value)


def _result(status, reply_ids, journal):
    return {"status": status, "reply_ids": list(reply_ids), "journal": bool(journal)}


_SCHEMA = """
CREATE TABLE IF NOT EXISTS processed_events (
    event_id   TEXT PRIMARY KEY,
    chat_key   TEXT NOT NULL,
    platform   TEXT NOT NULL,
    chat_id    TEXT NOT NULL,
    user_id    TEXT,
    order_key  INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    chat_key      TEXT PRIMARY KEY,
    platform      TEXT NOT NULL,
    chat_id       TEXT NOT NULL,
    last_order_key INTEGER NOT NULL,
    updated_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_state (
    chat_key    TEXT PRIMARY KEY,
    platform    TEXT NOT NULL,
    chat_id     TEXT NOT NULL,
    state_json  TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS journal (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       REAL NOT NULL,
    event_id TEXT,
    chat_id  TEXT,
    user_id  TEXT,
    platform TEXT,
    status   TEXT NOT NULL,
    reason   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    reply_id    TEXT PRIMARY KEY,
    event_id    TEXT,
    chat_key    TEXT,
    platform    TEXT,
    chat_id     TEXT,
    kind        TEXT,
    payload_json TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    attempts    INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    sent_at     REAL
);
CREATE TABLE IF NOT EXISTS open_challenge (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    operation_id    TEXT NOT NULL,
    actor_binding   TEXT NOT NULL,
    channel_binding TEXT,
    payload_json    TEXT,
    expires_at      REAL NOT NULL,
    consumed        INTEGER NOT NULL DEFAULT 0,
    consumed_by     TEXT,
    consumed_event_id TEXT,
    consumed_at     REAL,
    created_at      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS executed_operations (
    operation_id TEXT PRIMARY KEY,
    event_id     TEXT,
    actor        TEXT,
    ts           REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS enrolled_users (
    user_id    TEXT PRIMARY KEY,
    retention_consent INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id  TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    created_at  REAL NOT NULL,
    expires_at  REAL NOT NULL,
    revoked     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admin_channels (
    platform   TEXT NOT NULL,
    chat_id    TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    revoked    INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    PRIMARY KEY (platform, chat_id)
);
CREATE TABLE IF NOT EXISTS audio_deletions (
    audio_ref  TEXT PRIMARY KEY,
    event_id   TEXT,
    status     TEXT NOT NULL DEFAULT 'pending',
    attempts   INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    deleted_at REAL
);
CREATE TABLE IF NOT EXISTS transcripts (
    event_id   TEXT PRIMARY KEY,
    user_id    TEXT,
    transcript TEXT NOT NULL,
    ts         REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reply_acks (
    reply_id TEXT PRIMARY KEY,
    acked_at REAL NOT NULL
);
"""


class _HandlerContext:
    """Passed to handlers during dispatch (inside the turn transaction)."""

    def __init__(self, intake, normalized):
        self._intake = intake
        self.normalized = normalized
        self.turn = normalized.get("_original") or {}
        self.platform = normalized.get("platform") or ""
        self.chat_id = normalized.get("chat_id")
        self.chat_key = normalized.get("chat_key")
        self.user_id = normalized.get("user_id")
        self.event_id = normalized.get("event_id")
        self.order_key = normalized.get("order_key")
        self.role = normalized.get("role") or "visitor"

    # -- one open confirmation at a time (SPEC.md:313-314) ----------------

    def open_challenge(self, operation_id, actor_binding=None, payload=None,
                       *, ttl_seconds=None):
        """Open the box-wide challenge bound to this actor and this chat."""
        actor = actor_binding if actor_binding is not None else self.user_id
        return self._intake._open_challenge(
            operation_id, actor, payload=payload, channel=self.chat_key,
            ttl_seconds=ttl_seconds, conn=self._intake._conn,
        )

    def consume_challenge(self, operation_id, actor_binding=None):
        """Atomically consume the open challenge iff it carries this
        operation id and is bound to this verified actor and this channel.
        Returns True exactly once, box-wide (the row is a singleton)."""
        actor = actor_binding if actor_binding is not None else self.user_id
        return self._intake._consume_challenge(
            operation_id, actor, self.event_id, channel=self.chat_key,
            conn=self._intake._conn,
        )

    def answer_open_challenge(self):
        """Answer the open challenge with a plain affirmative. Returns the
        operation id on success, else None (nothing consumed)."""
        return self._intake._answer_open_challenge(
            self.user_id, self.chat_key, self.event_id, conn=self._intake._conn,
        )

    # -- per-chat dialogue state (SPEC.md:310, saved per chat) -------------

    def get_chat_state(self):
        return self._intake._get_chat_state(self.chat_key, conn=self._intake._conn)

    def set_chat_state(self, state):
        if not isinstance(state, dict):
            raise TypeError("chat state must be a dict")
        self._intake._set_chat_state(self.chat_key, self.platform, self.chat_id,
                                     state, conn=self._intake._conn)

    # -- audio deletion obligation (SPEC.md:316) ---------------------------

    def queue_audio_deleted(self, audio_ref):
        self._intake._queue_audio_deletion(audio_ref, self.event_id,
                                           conn=self._intake._conn)


class TurnIntake:
    """Reference intake. ``TurnIntake(db_path, clock)``; ``clock`` is a
    callable returning epoch seconds (or a datetime / object with now()),
    which tests replace with a fake clock. An explicit ``allowed_gateways``
    set is required: there is no fail-open default, and a gateway not on
    the list is rejected. Other keyword configuration: enrolled_user_ids,
    supported_api_versions, handler, transcriber, on_audio_deleted.
    """

    def __init__(self, db_path, clock=None, *, enrolled_user_ids=None,
                 allowed_gateways=None, supported_api_versions=None,
                 handler=None, transcriber=None, on_audio_deleted=None, **aliases):
        if handler is None:
            handler = aliases.pop("dispatch", None)
        if transcriber is None:
            transcriber = aliases.pop("speech_to_text", None) or aliases.pop("stt", None)
        if on_audio_deleted is None:
            on_audio_deleted = (
                aliases.pop("audio_deleted_hook", None)
                or aliases.pop("on_audio_delete", None)
                or aliases.pop("delete_audio", None)
            )
        if enrolled_user_ids is None:
            enrolled_user_ids = aliases.pop("enrolled", None)
        if allowed_gateways is None:
            allowed_gateways = (
                aliases.pop("allowed_gateway_ids", None) or aliases.pop("gateways", None)
            )
        if supported_api_versions is None:
            supported_api_versions = aliases.pop("api_versions", None)

        allowlist = {
            str(g).strip() for g in (allowed_gateways or ())
            if str(g).strip()
        }
        if not allowlist:
            raise ValueError(
                "an explicit gateway allowlist is required; "
                "unknown gateways are rejected, never assumed"
            )
        self._allowed_gateways = allowlist
        versions = supported_api_versions if supported_api_versions is not None else [1]
        self._supported_versions = {
            v for v in (_norm_version(v) for v in versions) if v is not None
        }
        self.db_path = str(db_path)
        self._clock = clock
        self._handler = handler
        self._transcriber = transcriber
        self._on_audio_deleted = on_audio_deleted
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None  # explicit transactions
        with self._lock:
            self._conn.executescript(_SCHEMA)
            now = self._now()
            if enrolled_user_ids:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    for uid in enrolled_user_ids:
                        norm = _norm_user_id(uid, numeric_required=False)
                        if norm is not None:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO enrolled_users(user_id, created_at)"
                                " VALUES (?, ?)",
                                (norm, now),
                            )
                    self._conn.execute("COMMIT")
                except Exception:
                    self._rollback_quietly()
                    raise
            # Recover missing outbox rows BEFORE expiring processed events:
            # an unrecovered delivery obligation must never be expired.
            self._recover_outbox()
            self._purge_expired(now)
            self._attempt_audio_deletions()

    # -- lifecycle ---------------------------------------------------------

    def close(self):
        with self._lock:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    # -- enrollment ---------------------------------------------------------

    def enroll(self, user_id):
        norm = _norm_user_id(user_id, numeric_required=False)
        if norm is None:
            raise ValueError("malformed user id")
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "INSERT OR IGNORE INTO enrolled_users(user_id, created_at) VALUES (?, ?)",
                    (norm, self._now()),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return norm

    def is_enrolled(self, user_id):
        norm = _norm_user_id(user_id, numeric_required=False)
        if norm is None:
            return False
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM enrolled_users WHERE user_id = ?", (norm,)
            ).fetchone()
        return row is not None

    # -- retention consent (R-12: verified, never gateway-supplied) ---------

    def set_retention_consent(self, user_id, granted):
        """Record transcript-retention consent in the enrolled-user
        record. This record -- set by the pairing / admin flow -- is the
        ONLY source of consent; any opt-in field a gateway puts on a
        turn is ignored (SPEC.md:316, R-12)."""
        norm = _norm_user_id(user_id, numeric_required=False)
        if norm is None:
            raise ValueError("malformed user id")
        with self._lock:
            if not self._is_enrolled_norm(norm):
                raise ValueError("only an enrolled user has a consent record")
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "UPDATE enrolled_users SET retention_consent = ? WHERE user_id = ?",
                    (1 if granted else 0, norm),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return bool(granted)

    def _retention_consent(self, user_id):
        if not user_id:
            return False
        row = self._conn.execute(
            "SELECT retention_consent FROM enrolled_users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return bool(row and row["retention_consent"])

    # -- web sessions (verified identity for web turns, SPEC.md:299) --------

    def bind_session(self, session_id, user_id, *, ttl_seconds=SESSION_TTL_SECONDS):
        """Bind a verified web session to an enrolled user. Unenrolled
        users cannot be bound."""
        norm_session = _norm_id(session_id)
        norm_user = _norm_user_id(user_id, numeric_required=False)
        if norm_session is None or norm_user is None:
            raise ValueError("session_id and user_id are required")
        with self._lock:
            if not self._is_enrolled_norm(norm_user):
                raise ValueError("only enrolled users can hold a session")
            now = self._now()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "INSERT INTO sessions(session_id, user_id, created_at, expires_at,"
                    " revoked) VALUES (?, ?, ?, ?, 0)"
                    " ON CONFLICT(session_id) DO UPDATE SET user_id = excluded.user_id,"
                    " expires_at = excluded.expires_at, revoked = 0",
                    (norm_session, norm_user, now, now + ttl_seconds),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return norm_session

    def revoke_session(self, session_id):
        norm = _norm_id(session_id)
        if norm is None:
            return False
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self._conn.execute(
                    "UPDATE sessions SET revoked = 1 WHERE session_id = ?", (norm,)
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return cur.rowcount == 1

    def _verified_session_user(self, session_id, now):
        if session_id is None:
            return None
        row = self._conn.execute(
            "SELECT user_id FROM sessions WHERE session_id = ? AND revoked = 0"
            " AND expires_at > ?",
            (session_id, now),
        ).fetchone()
        if row is None or not self._is_enrolled_norm(row["user_id"]):
            return None
        return row["user_id"]

    # -- challenges (one open confirmation box-wide, SPEC.md:313-314) -------

    def open_challenge(self, operation_id, actor_binding, payload=None, *,
                       channel=None, ttl_seconds=None):
        """Open the single box-wide challenge, bound to an actor and to
        one verified channel (platform:chat) -- the channel is REQUIRED:
        an open without one is refused (R-9). Raises ValueError if a
        different challenge is already open and unconsumed, if the binding
        or payload is mutated while open, or if the operation id was
        already consumed (a consumed operation can never reopen)."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                result = self._open_challenge(
                    operation_id, actor_binding, payload=payload, channel=channel,
                    ttl_seconds=ttl_seconds, conn=self._conn,
                )
                self._conn.execute("COMMIT")
                return result
            except Exception:
                self._rollback_quietly()
                raise

    def _open_challenge(self, operation_id, actor_binding, payload=None, *,
                        channel=None, ttl_seconds=None, conn=None):
        conn = conn or self._conn
        op = _norm_id(operation_id)
        actor = _norm_id(actor_binding)
        if op is None or actor is None:
            raise ValueError("operation_id and actor_binding are required")
        channel = _norm_id(channel)
        if channel is None:
            # R-9: every challenge is bound to a verified channel; an
            # open without one is refused, never answered by any chat.
            raise ValueError("a challenge requires a channel binding")
        done = conn.execute(
            "SELECT 1 FROM executed_operations WHERE operation_id = ?", (op,)
        ).fetchone()
        if done is not None:
            raise ValueError("this operation already ran; its id can never reopen")
        row = conn.execute("SELECT * FROM open_challenge WHERE id = 1").fetchone()
        payload_json = json.dumps(payload) if payload is not None else None
        if row is not None and not row["consumed"]:
            if row["operation_id"] != op:
                raise ValueError("a different challenge is already open")
            if (row["actor_binding"] != actor or row["payload_json"] != payload_json
                    or row["channel_binding"] != channel):
                raise ValueError(
                    "an open challenge cannot be re-bound or mutated; "
                    "close it first or reuse the identical binding"
                )
            return self._challenge_row(conn)  # identical open: idempotent
        now = self._now()
        ttl = CHALLENGE_TTL_SECONDS if ttl_seconds is None else ttl_seconds
        conn.execute(
            "INSERT INTO open_challenge(id, operation_id, actor_binding, channel_binding,"
            " payload_json, expires_at, consumed, consumed_by, consumed_event_id,"
            " consumed_at, created_at)"
            " VALUES (1, ?, ?, ?, ?, ?, 0, NULL, NULL, NULL, ?)"
            " ON CONFLICT(id) DO UPDATE SET operation_id = excluded.operation_id,"
            " actor_binding = excluded.actor_binding,"
            " channel_binding = excluded.channel_binding,"
            " payload_json = excluded.payload_json, expires_at = excluded.expires_at,"
            " consumed = 0, consumed_by = NULL, consumed_event_id = NULL,"
            " consumed_at = NULL, created_at = excluded.created_at",
            (op, actor, channel, payload_json, now + ttl, now),
        )
        return self._challenge_row(conn)

    def _consume_challenge(self, operation_id, actor_binding, event_id, *,
                           channel=None, conn=None):
        """Claim the unique execution of ``operation_id``. Succeeds at most
        once: the UPDATE only matches an unexpired, unconsumed challenge
        bound to exactly this actor (and channel, when bound)."""
        conn = conn or self._conn
        op = _norm_id(operation_id)
        actor = _norm_id(actor_binding)
        if op is None or actor is None:
            return False
        now = self._now()
        cur = conn.execute(
            "UPDATE open_challenge SET consumed = 1, consumed_by = ?,"
            " consumed_event_id = ?, consumed_at = ?"
            " WHERE id = 1 AND operation_id = ? AND actor_binding = ? AND consumed = 0"
            " AND expires_at > ? AND (channel_binding IS NULL OR channel_binding = ?)",
            (actor, event_id, now, op, actor, now, channel),
        )
        if cur.rowcount != 1:
            return False
        claim = conn.execute(
            "INSERT OR IGNORE INTO executed_operations(operation_id, event_id, actor, ts)"
            " VALUES (?, ?, ?, ?)",
            (op, event_id, actor, now),
        )
        if claim.rowcount != 1:
            # R-8: the execution claim was NOT acquired -- another run
            # already claimed this operation id -- so this confirmation
            # fails and nothing runs a second time. executed_operations
            # is the claim of record; the challenge row it may have
            # marked consumed stays dead either way (the operation id
            # can never reopen).
            return False
        return True

    def _answer_open_challenge(self, actor, channel, event_id, *, conn=None):
        """A plain affirmative from this actor in this channel answers the
        open challenge iff it is bound to them, unexpired and unconsumed.
        Only an affirmative counts; anything else leaves it untouched."""
        conn = conn or self._conn
        norm_actor = _norm_id(actor)
        if norm_actor is None:
            return None
        row = self._challenge_row(conn)
        if row is None or row["consumed"] or row["actor_binding"] != norm_actor:
            return None
        if row["channel_binding"] is not None and row["channel_binding"] != channel:
            return None
        if row["expires_at"] <= self._now():
            return None
        if self._consume_challenge(row["operation_id"], norm_actor, event_id,
                                   channel=channel, conn=conn):
            return row["operation_id"]
        return None

    def _challenge_row(self, conn=None):
        conn = conn or self._conn
        row = conn.execute("SELECT * FROM open_challenge WHERE id = 1").fetchone()
        if row is None:
            return None
        result = dict(row)
        result["consumed"] = bool(result["consumed"])
        return result

    def current_challenge(self):
        with self._lock:
            return self._challenge_row()

    def executed_operations(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT operation_id FROM executed_operations ORDER BY ts, operation_id"
            ).fetchall()
        return [r["operation_id"] for r in rows]

    # -- admin channel bindings (SPEC.md:315) --------------------------------

    def bind_admin_channel(self, platform, chat_id, user_id):
        """Bind a chat as an enrolled admin's channel. Messages the box
        sends on its own go only to active bindings."""
        plat = _norm_platform(platform)
        chat = _norm_id(chat_id)
        user = _norm_user_id(user_id, numeric_required=False)
        if not plat or chat is None or user is None:
            raise ValueError("platform, chat_id and user_id are required")
        with self._lock:
            if not self._is_enrolled_norm(user):
                raise ValueError("only an enrolled admin's chat can be bound")
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "INSERT INTO admin_channels(platform, chat_id, user_id, revoked,"
                    " created_at) VALUES (?, ?, ?, 0, ?)"
                    " ON CONFLICT(platform, chat_id) DO UPDATE SET user_id = excluded.user_id,"
                    " revoked = 0",
                    (plat, chat, user, self._now()),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return f"{plat}:{chat}"

    def revoke_admin_channel(self, platform, chat_id):
        plat = _norm_platform(platform)
        chat = _norm_id(chat_id)
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self._conn.execute(
                    "UPDATE admin_channels SET revoked = 1 WHERE platform = ? AND chat_id = ?",
                    (plat, chat),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return cur.rowcount == 1

    def _active_admin_bindings(self):
        return self._conn.execute(
            "SELECT platform, chat_id, user_id FROM admin_channels"
            " WHERE revoked = 0 ORDER BY platform, chat_id"
        ).fetchall()

    def admin_channels(self):
        with self._lock:
            return [dict(r) for r in self._active_admin_bindings()]

    # -- outbox (persisted replies, stable ids, SPEC.md:303, 312, 315) -----

    def enqueue_box_message(self, text=None, chat_id=None, *, chat_ids=None,
                            platform="telegram", kind="box_message",
                            operation_id=None, buttons=None, caption=None,
                            photo=None):
        """Queue a message the box sends on its own. Targets must be active
        enrolled-admin channel bindings; with no explicit target the
        message goes to every active binding. Returns the stable reply id
        (a list when several chats are addressed). The id is persisted
        before any send attempt and kept through every retry.

        An outgoing photo step (kind photo_step/photo/image/picture) must
        carry an actual photo reference -- bytes or a path / asset id
        (R-14); a text-only payload labelled photo_step is refused."""
        if isinstance(text, dict):
            payload = dict(text)
        else:
            payload = {"kind": kind, "text": text}
        payload.setdefault("kind", kind)
        if operation_id is not None:
            payload["operation_id"] = operation_id
        if buttons is not None:
            payload["buttons"] = buttons
        if caption is not None:
            payload["caption"] = caption
        if _norm_platform(str(payload.get("kind") or "")) in _OUTGOING_PHOTO_KINDS:
            ref = photo if photo is not None else payload.get(
                "photo", payload.get("photo_ref"))
            if isinstance(ref, (bytes, bytearray)):
                if not ref:
                    raise ValueError(_PHOTO_REF_REQUIRED)
                payload.pop("photo", None)
                payload.pop("photo_ref", None)
                payload["photo_b64"] = base64.b64encode(bytes(ref)).decode("ascii")
            elif isinstance(ref, str) and ref.strip():
                payload.pop("photo", None)
                payload.pop("photo_ref", None)
                payload["photo"] = ref.strip()
            else:
                raise ValueError(_PHOTO_REF_REQUIRED)
        plat = _norm_platform(platform)
        with self._lock:
            if chat_ids is None and chat_id is None:
                targets = [(r["platform"], r["chat_id"])
                           for r in self._active_admin_bindings()]
                if not targets:
                    raise ValueError("no enrolled admin channel is bound")
            else:
                wanted = list(chat_ids) if chat_ids is not None else [chat_id]
                targets = []
                for target in wanted:
                    chat = _norm_id(target)
                    if chat is None:
                        raise ValueError("invalid chat id")
                    bound = self._conn.execute(
                        "SELECT 1 FROM admin_channels WHERE platform = ? AND chat_id = ?"
                        " AND revoked = 0",
                        (plat, chat),
                    ).fetchone()
                    if bound is None:
                        raise ValueError(
                            f"chat {chat} is not an active enrolled-admin channel"
                        )
                    targets.append((plat, chat))
            single = chat_ids is None and chat_id is not None
            now = self._now()
            reply_ids = []
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for target_platform, target_chat in targets:
                    reply_id = "box-" + uuid.uuid4().hex
                    self._conn.execute(
                        "INSERT INTO outbox(reply_id, event_id, chat_key, platform, chat_id,"
                        " kind, payload_json, status, attempts, created_at)"
                        " VALUES (?, NULL, ?, ?, ?, ?, ?, 'pending', 0, ?)",
                        (reply_id, f"{target_platform}:{target_chat}", target_platform,
                         target_chat, payload.get("kind"), json.dumps(payload), now),
                    )
                    reply_ids.append(reply_id)
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return reply_ids[0] if single and len(reply_ids) == 1 else reply_ids

    def pending_outbox(self):
        return self._outbox_rows(status="pending")

    def outbox_rows(self):
        return self._outbox_rows(status=None)

    def _outbox_rows(self, status):
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM outbox WHERE status = ? ORDER BY created_at, rowid",
                    (status,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM outbox ORDER BY created_at, rowid"
                ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.pop("payload_json"))
            except (TypeError, ValueError):
                item["payload"] = {}
            result.append(item)
        return result

    def drain_outbox(self, sender=None):
        """Attempt delivery of every pending reply. A real ``sender`` and
        its explicit acceptance (returning exactly True) are required
        before a row is marked sent; anything else leaves the row pending
        with the same reply id and an incremented attempt count. Within a
        chat, rows are delivered in order, and a failed send blocks that
        chat's later steps until it succeeds; other chats are unaffected.

        R-10: box-initiated rows (no event id) have their admin channel
        binding re-checked at delivery time, not only at enqueue."""
        if sender is None:
            raise ValueError("drain_outbox requires an actual sender")
        self._recover_outbox()
        sent = []
        blocked_chats = set()
        for reply in self.pending_outbox():
            chat_key = reply["chat_key"]
            if chat_key in blocked_chats:
                continue  # an earlier step of this chat has not gone out yet
            if reply["event_id"] is None and not self._binding_alive(
                    reply["platform"], reply["chat_id"]):
                # Delivery-time rule (R-10): a box-initiated reply whose
                # admin binding is revoked or unenrolled at send time is
                # DROPPED, not re-queued -- re-queueing would block that
                # chat's later steps forever on a channel that will never
                # accept again -- and the drop is journaled. Turn replies
                # (which carry an event id) are unaffected: they answer
                # the chat that asked, binding or not.
                self._drop_reply(reply)
                continue
            try:
                accepted = sender(reply)
            except Exception:
                accepted = False
            if accepted is not True:
                self._record_attempt(reply["reply_id"])
                blocked_chats.add(chat_key)
                continue
            try:
                self._mark_sent(reply["reply_id"])
            except Exception:
                # The platform accepted but the ack was lost: the row stays
                # pending under the same id and is sent again; the
                # receiving side dedupes by reply id (SPEC.md:303, 312).
                self._rollback_quietly()
                blocked_chats.add(chat_key)
                continue
            sent.append(reply["reply_id"])
        return sent

    def _binding_alive(self, platform, chat_id):
        """A delivery target is alive while its admin-channel binding is
        unrevoked AND its user is still enrolled (R-10)."""
        row = self._conn.execute(
            "SELECT ac.user_id FROM admin_channels ac"
            " WHERE ac.platform = ? AND ac.chat_id = ? AND ac.revoked = 0"
            " AND EXISTS (SELECT 1 FROM enrolled_users e WHERE e.user_id = ac.user_id)",
            (platform, chat_id),
        ).fetchone()
        return row is not None

    def _drop_reply(self, reply):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "UPDATE outbox SET status = 'dropped' WHERE reply_id = ?",
                    (reply["reply_id"],),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        self._journal("dropped_reply",
                      "admin binding revoked or unenrolled at delivery; reply dropped",
                      reply.get("event_id"), reply.get("chat_id"), None,
                      reply.get("platform"))

    def _mark_sent(self, reply_id):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "UPDATE outbox SET status = 'sent', sent_at = ? WHERE reply_id = ?",
                    (self._now(), reply_id),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise

    def _record_attempt(self, reply_id):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "UPDATE outbox SET attempts = attempts + 1 WHERE reply_id = ?",
                    (reply_id,),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise

    def flush_outbox(self, sender):
        return self.drain_outbox(sender)

    # -- receiving-side reply dedupe (SPEC.md:303, R-11) ----------------------

    def ingest_reply_ack(self, reply_id):
        """The receiving side of SPEC.md:303, in the subject: the gateway
        or web chat calls this when a reply arrives. True means the id is
        new and the copy should be handled; False means the same reply id
        was already handled -- the duplicate is dropped and journaled."""
        norm = _norm_id(reply_id)
        if norm is None:
            return False
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO reply_acks(reply_id, acked_at)"
                    " VALUES (?, ?)",
                    (norm, self._now()),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
            if cur.rowcount == 1:
                return True
            row = self._conn.execute(
                "SELECT chat_id, platform FROM outbox WHERE reply_id = ?", (norm,)
            ).fetchone()
            self._journal("duplicate_reply",
                          "reply id already handled; duplicate dropped",
                          None, row["chat_id"] if row else None, None,
                          row["platform"] if row else None)
            return False

    def recover_outbox(self):
        """Re-enqueue replies whose outbox row was lost to a crash between
        saving the turn result and enqueueing its replies (SPEC.md:312)."""
        self._recover_outbox()

    def _recover_outbox(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT event_id, chat_key, platform, chat_id, result_json, created_at"
                " FROM processed_events"
            ).fetchall()
            existing = {
                r["reply_id"]
                for r in self._conn.execute("SELECT reply_id FROM outbox").fetchall()
            }
            missing = []
            for row in rows:
                try:
                    replies = json.loads(row["result_json"]).get("replies", [])
                except (TypeError, ValueError, AttributeError):
                    continue
                for index, reply in enumerate(replies):
                    reply_id = f"{row['event_id']}:{index}"
                    if reply_id not in existing:
                        missing.append((reply_id, row, reply))
            if not missing:
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for reply_id, row, reply in missing:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO outbox(reply_id, event_id, chat_key,"
                        " platform, chat_id, kind, payload_json, status, attempts, created_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?)",
                        (reply_id, row["event_id"], row["chat_key"], row["platform"],
                         row["chat_id"], reply.get("kind"), json.dumps(reply),
                         row["created_at"]),
                    )
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise

    # -- audio deletion obligations (SPEC.md:316) -----------------------------

    def _queue_audio_deletion(self, audio_ref, event_id, *, conn=None):
        conn = conn or self._conn
        conn.execute(
            "INSERT OR REPLACE INTO audio_deletions(audio_ref, event_id, status,"
            " attempts, created_at) VALUES (?, ?, 'pending', 0, ?)",
            (_norm_id(audio_ref), event_id, self._now()),
        )

    def _attempt_audio_deletions(self):
        """Try the pending audio deletions; a failed deletion stays pending
        (the obligation is persisted) and is retried after a restart."""
        if self._on_audio_deleted is None:
            return
        with self._lock:
            rows = self._conn.execute(
                "SELECT audio_ref FROM audio_deletions WHERE status = 'pending'"
                " ORDER BY created_at"
            ).fetchall()
            for row in rows:
                audio_ref = row["audio_ref"]
                try:
                    self._on_audio_deleted(audio_ref)
                except Exception:
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        self._conn.execute(
                            "UPDATE audio_deletions SET attempts = attempts + 1"
                            " WHERE audio_ref = ?",
                            (audio_ref,),
                        )
                        self._conn.execute("COMMIT")
                    except Exception:
                        self._rollback_quietly()
                    continue
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    # Fulfilled: drop the row, leaving no trace of the ref.
                    self._conn.execute(
                        "DELETE FROM audio_deletions WHERE audio_ref = ?",
                        (audio_ref,),
                    )
                    self._conn.execute("COMMIT")
                except Exception:
                    self._rollback_quietly()
                    raise

    def audio_deletion_rows(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audio_deletions ORDER BY created_at"
            ).fetchall()
        return [dict(r) for r in rows]

    # -- read helpers (used by the conformance suite) ------------------------

    def journal_entries(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM journal ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]

    def stored_transcripts(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT transcript FROM transcripts ORDER BY ts, event_id"
            ).fetchall()
        return [r["transcript"] for r in rows]

    def chat_state(self, chat_key):
        with self._lock:
            return self._get_chat_state(chat_key)

    def _get_chat_state(self, chat_key, *, conn=None):
        conn = conn or self._conn
        row = conn.execute(
            "SELECT state_json FROM chat_state WHERE chat_key = ?", (chat_key,)
        ).fetchone()
        if row is None:
            return {}
        try:
            state = json.loads(row["state_json"])
        except (TypeError, ValueError):
            return {}
        return state if isinstance(state, dict) else {}

    def _set_chat_state(self, chat_key, platform, chat_id, state, *, conn=None):
        conn = conn or self._conn
        conn.execute(
            "INSERT INTO chat_state(chat_key, platform, chat_id, state_json, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(chat_key) DO UPDATE SET state_json = excluded.state_json,"
            " updated_at = excluded.updated_at",
            (chat_key, platform, chat_id, json.dumps(state), self._now()),
        )

    def last_order_key(self, chat_id, platform=None):
        chat = _norm_id(chat_id)
        if chat is None:
            return None
        plat = _norm_platform(platform) if platform else None
        with self._lock:
            if plat:
                row = self._conn.execute(
                    "SELECT last_order_key FROM chats WHERE chat_key = ?",
                    (f"{plat}:{chat}",),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT last_order_key FROM chats WHERE chat_id = ?"
                    " ORDER BY chat_key LIMIT 1",
                    (chat,),
                ).fetchone()
        return None if row is None else row["last_order_key"]

    # -- turn handling ---------------------------------------------------------

    def handle(self, turn):
        """Run one turn through the fixed check order and dispatch.

        Check order (SPEC.md:299): API version + gateway, then identity,
        then the event id (a duplicate is dropped), then the order key.
        Returns ``{status, reply_ids, journal}`` with status one of
        accepted | duplicate | rejected_late | rejected_identity |
        rejected_version | rejected_malformed | rejected_answer (a turn
        carrying an operation id whose text is not an affirmative, R-9).
        Rejections are journaled except duplicates, which are silently
        dropped. A rejected turn never consumes its event id, never
        advances the chat order key, and never runs. A late turn gets a
        resend request in its own chat.
        """
        if not isinstance(turn, dict):
            with self._lock:
                self._journal(REJECTED_MALFORMED, "malformed turn", None, None, None, "")
            return _result(REJECTED_MALFORMED, [], True)

        now = self._now()
        with self._lock:
            self._recover_outbox()  # heal any crash gap before expiry (SPEC.md:312)
            self._purge_expired(now)

            # 1. API version + gateway allowlist (SPEC.md:299). The
            #    allowlist is explicit; an unknown gateway is rejected.
            version = _norm_version(_first(turn, "api_version", "version", "apiVersion"))
            gateway = _norm_id(_first(turn, "gateway_id", "gatewayId", "gateway"))
            event_id = _norm_id(_first(turn, "event_id", "eventId", "id"))
            platform = _norm_platform(_first(turn, "platform", default=""))
            chat_id = _norm_id(_first(turn, "chat_id", "chatId", "chat"))
            if version is None or version not in self._supported_versions or gateway is None \
                    or gateway not in self._allowed_gateways:
                self._journal(REJECTED_VERSION, "unsupported API version or gateway",
                              event_id, chat_id, None, platform)
                return _result(REJECTED_VERSION, [], True)

            # 2. Identity. Telegram/WhatsApp turns with a missing, malformed
            #    or unenrolled user id are rejected and journalled, never
            #    treated as a visitor (SPEC.md:299, 311). A web turn is an
            #    admin only through a verified session; without one it is a
            #    visitor's turn even if it claims an enrolled id.
            is_web = platform in _WEB_PLATFORMS
            user_raw = _first(turn, "user_id", "userId", "actor_id", "sender_id")
            session_id = None
            if is_web:
                session_id = _norm_id(_first(turn, "session_id", "session",
                                             "sessionToken", "session_token"))
                bound_user = self._verified_session_user(session_id, now)
                if bound_user is not None:
                    role, actor_id = "admin", bound_user
                else:
                    role, actor_id = "visitor", ""
            else:
                user_id = _norm_user_id(user_raw, platform in _NUMERIC_PLATFORMS)
                if user_id is None:
                    self._journal(REJECTED_IDENTITY, "missing or malformed identity",
                                  event_id, chat_id, None, platform)
                    return _result(REJECTED_IDENTITY, [], True)
                if not self._is_enrolled_norm(user_id):
                    self._journal(REJECTED_IDENTITY, "unenrolled identity",
                                  event_id, chat_id, user_id, platform)
                    return _result(REJECTED_IDENTITY, [], True)
                role, actor_id = "admin", user_id

            # 3. Event id + chat id must exist for the duplicate lookup.
            if event_id is None or chat_id is None:
                self._journal(REJECTED_MALFORMED, "missing event id or chat id",
                              event_id, chat_id, None if is_web else actor_id, platform)
                return _result(REJECTED_MALFORMED, [], True)
            chat_key = f"{platform}:{chat_id}"

            # 4 + dispatch, saved in one transaction (SPEC.md:307, 309).
            # The order key is validated only AFTER the duplicate lookup.
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                seen = self._conn.execute(
                    "SELECT created_at FROM processed_events WHERE event_id = ?",
                    (event_id,),
                ).fetchone()
                if seen is not None and now - seen["created_at"] < SEVEN_DAYS_SECONDS:
                    self._conn.execute("ROLLBACK")
                    return _result(DUPLICATE, [], False)
                if seen is not None:  # kept 7 days; after that it is not a duplicate
                    self._conn.execute(
                        "DELETE FROM processed_events WHERE event_id = ?", (event_id,)
                    )
                order_key = _norm_order_key(
                    _first(turn, "order_key", "orderKey", "seq", "sequence")
                )
                if order_key is None:
                    self._conn.execute("ROLLBACK")
                    self._journal(REJECTED_MALFORMED, "malformed order key",
                                  event_id, chat_id, None if is_web else actor_id,
                                  platform)
                    return _result(REJECTED_MALFORMED, [], True)
                chat_row = self._conn.execute(
                    "SELECT last_order_key FROM chats WHERE chat_key = ?", (chat_key,)
                ).fetchone()
                if chat_row is not None and order_key <= chat_row["last_order_key"]:
                    self._conn.execute("ROLLBACK")
                    self._journal(REJECTED_LATE, "late turn: order key not above last handled",
                                  event_id, chat_id, actor_id, platform)
                    resend_id = self._enqueue_resend_request(
                        event_id, chat_key, platform, chat_id, now)
                    return _result(REJECTED_LATE, [resend_id], True)

                # R-9: a turn that carries an operation id is answering the
                # open challenge, and only an affirmative answer may
                # consume it -- text and button turns alike, judged by
                # _is_affirmative_turn_answer. "no" -- or any other
                # non-affirmative text, and any decline button (declared
                # answer or decline text) -- with an operation id is an
                # invalid answer: rejected, journalled, the challenge
                # untouched, so the run is never consumed by a decline.
                # Binding (actor + channel) is checked at consumption.
                guard_op = _extract_operation_id(turn)
                guard_kind = _norm_platform(
                    _first(turn, "kind", "type", "message_type", default="")
                ).replace(" ", "_")
                if guard_op is not None \
                        and not _is_affirmative_turn_answer(turn, guard_kind):
                    self._conn.execute("ROLLBACK")
                    self._journal(
                        REJECTED_ANSWER,
                        "invalid answer: a turn carrying an operation id must answer yes",
                        event_id, chat_id, actor_id or None, platform)
                    return _result(REJECTED_ANSWER, [], True)

                normalized = dict(turn)
                normalized.update({
                    "_original": turn, "event_id": event_id, "chat_id": chat_id,
                    "chat_key": chat_key, "platform": platform, "user_id": actor_id,
                    "session_id": session_id, "role": role, "order_key": order_key,
                })
                ctx = _HandlerContext(self, normalized)
                replies = self._normalize_replies(self._dispatch(normalized, ctx))
                for reply in replies:
                    reply.setdefault("chat_id", chat_id)
                    reply.setdefault("platform", platform)
                reply_ids = [f"{event_id}:{i}" for i in range(len(replies))]
                result_json = json.dumps({"status": ACCEPTED, "replies": replies})
                self._write_event(event_id, chat_key, platform, chat_id, actor_id,
                                  order_key, result_json, now)
                self._write_chat_progress(chat_key, platform, chat_id, order_key, now)
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise

            # Audio is deleted only after transcription is safely saved; a
            # failed deletion keeps its persisted obligation for retry.
            self._attempt_audio_deletions()

            # Replies are enqueued (persistently) after the turn result is
            # saved, and before any send attempt (SPEC.md:307, 312). A crash
            # in between is healed by _recover_outbox on the next intake.
            self._enqueue_replies(reply_ids, replies, event_id, chat_key,
                                  platform, chat_id, now)
            return _result(ACCEPTED, reply_ids, False)

    # -- dispatch --------------------------------------------------------------

    def _dispatch(self, normalized, ctx):
        if self._handler is not None:
            try:
                params = inspect.signature(self._handler).parameters
                arity = sum(
                    1 for p in params.values()
                    if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
                )
            except (TypeError, ValueError):
                arity = 2
            if arity >= 2:
                return self._handler(normalized["_original"], ctx)
            return self._handler(normalized["_original"])
        return self._default_handler(normalized, ctx)

    @staticmethod
    def _normalize_replies(raw):
        if raw is None:
            return []
        if isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], dict):
            raw = raw[0]
        if isinstance(raw, (str, dict)):
            raw = [raw]
        replies = []
        for item in raw:
            if isinstance(item, str):
                replies.append({"kind": "message", "text": item})
            elif isinstance(item, dict):
                reply = dict(item)
                reply.setdefault("kind", "message")
                if "text" not in reply and "body" in reply:
                    reply["text"] = reply["body"]
                replies.append(reply)
            else:
                raise TypeError("handler replies must be str or dict")
        return replies

    def _default_handler(self, normalized, ctx):
        kind = _norm_platform(
            _first(normalized, "kind", "type", "message_type", default="")
        ).replace(" ", "_")
        audio_ref = _first(normalized, "audio_ref", "audio_id", "audio", "voice_ref")
        photo_ref = _first(normalized, "photo_ref", "photo_id", "photo", "image_ref")
        if not kind and audio_ref is not None:
            kind = "voice_note"
        if not kind and photo_ref is not None:
            kind = "photo"
        if kind in _VOICE_KINDS:
            return [self._handle_voice(normalized, ctx, audio_ref)]
        if kind in _PHOTO_KINDS:
            # A photo a person sends is not read in the pilot; nothing from
            # it (caption or image) is kept (SPEC.md:317).
            return [{"kind": "photo_notice",
                     "text": "I can't read photos, so I haven't kept that photo."}]
        operation_id = _extract_operation_id(normalized)
        if kind in _BUTTON_KINDS or operation_id is not None:
            # R-9 defence in depth (the intake guard already rejected a
            # decline carrying an operation id): a decline never
            # consumes, whatever path reaches dispatch.
            if not _is_affirmative_turn_answer(normalized, kind):
                return [{"kind": "closed", "text": "that question is closed",
                         "operation_id": operation_id}]
            if ctx.consume_challenge(operation_id):
                return [{"kind": "confirmation", "text": "confirmed",
                         "operation_id": operation_id}]
            return [{"kind": "closed", "text": "that question is closed",
                     "operation_id": operation_id}]
        text = _first(normalized, "text", "body", "content", default=None)
        if _is_affirmative(text):
            # Only an affirmative answers the open question; a stale plain
            # yes hears "that question is closed" (SPEC.md:313).
            answered = ctx.answer_open_challenge()
            if answered is not None:
                return [{"kind": "confirmation", "text": "confirmed",
                         "operation_id": answered}]
            return [{"kind": "closed", "text": "that question is closed"}]
        return [{"kind": "message",
                 "text": text if isinstance(text, str) and text else "received"}]

    def _handle_voice(self, normalized, ctx, audio_ref):
        # The core's own speech-to-text transcribes the note; a transcript
        # field supplied by the gateway is never trusted (SPEC.md:316).
        transcript = ""
        if audio_ref is not None and self._transcriber is not None:
            try:
                transcript = self._transcriber(audio_ref) or ""
            except Exception:
                transcript = ""
        if audio_ref is not None:
            ctx.queue_audio_deleted(audio_ref)
        # R-12: consent is verified against the enrolled-user record (set
        # by the pairing / admin flow); gateway-supplied opt-in fields on
        # the turn are ignored entirely.
        opted_in = self._retention_consent(normalized["user_id"])
        if opted_in and transcript:
            # The transcript only, and only for people who opted in; the
            # audio itself is never persisted (SPEC.md:316).
            self._conn.execute(
                "INSERT OR REPLACE INTO transcripts(event_id, user_id, transcript, ts)"
                " VALUES (?, ?, ?, ?)",
                (normalized["event_id"], normalized["user_id"] or None,
                 transcript, self._now()),
            )
            return {"kind": "voice_transcript", "text": transcript}
        if not transcript:
            text = "I couldn't transcribe that voice note, so I haven't kept the audio."
        else:
            text = ("I heard your voice note, but you haven't opted in to keep "
                    "transcripts, so I haven't kept the words.")
        return {"kind": "voice_notice", "text": text}

    # -- persistence seams (also the crash-injection points for the suite) ----

    def _write_event(self, event_id, chat_key, platform, chat_id, actor_id,
                     order_key, result_json, now):
        self._conn.execute(
            "INSERT INTO processed_events(event_id, chat_key, platform, chat_id,"
            " user_id, order_key, result_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, chat_key, platform, chat_id, actor_id or None,
             order_key, result_json, now),
        )

    def _write_chat_progress(self, chat_key, platform, chat_id, order_key, now):
        self._conn.execute(
            "INSERT INTO chats(chat_key, platform, chat_id, last_order_key, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(chat_key) DO UPDATE SET last_order_key = excluded.last_order_key,"
            " updated_at = excluded.updated_at",
            (chat_key, platform, chat_id, order_key, now),
        )

    def _enqueue_replies(self, reply_ids, replies, event_id, chat_key,
                         platform, chat_id, now):
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            for reply_id, reply in zip(reply_ids, replies):
                self._conn.execute(
                    "INSERT OR IGNORE INTO outbox(reply_id, event_id, chat_key, platform,"
                    " chat_id, kind, payload_json, status, attempts, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?)",
                    (reply_id, event_id, chat_key, platform, reply.get("chat_id"),
                     reply.get("kind"), json.dumps(reply), now),
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._rollback_quietly()
            raise

    def _enqueue_resend_request(self, event_id, chat_key, platform, chat_id, now):
        """Persist the resend request for a late turn: same chat, its own
        stable reply id, no order-key advance, no challenge touched
        (SPEC.md:309)."""
        reply_id = f"late:{event_id}"
        payload = {"kind": "resend_request", "text": RESEND_REQUEST_TEXT,
                   "chat_id": chat_id, "platform": platform}
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                "INSERT OR IGNORE INTO outbox(reply_id, event_id, chat_key, platform,"
                " chat_id, kind, payload_json, status, attempts, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?)",
                (reply_id, event_id, chat_key, platform, chat_id,
                 payload["kind"], json.dumps(payload), now),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._rollback_quietly()
            raise
        return reply_id

    # -- internals ---------------------------------------------------------------

    def _now(self):
        return _now_from_clock(self._clock)

    def _rollback_quietly(self):
        try:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    def _is_enrolled_norm(self, norm_user_id):
        row = self._conn.execute(
            "SELECT 1 FROM enrolled_users WHERE user_id = ?", (norm_user_id,)
        ).fetchone()
        return row is not None

    def _journal(self, status, reason, event_id, chat_id, user_id, platform):
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                "INSERT INTO journal(ts, event_id, chat_id, user_id, platform, status, reason)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self._now(), event_id, chat_id, user_id, platform, status, reason),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._rollback_quietly()
            raise

    def _purge_expired(self, now):
        # Only called after _recover_outbox: an event whose reply rows are
        # missing (a crash gap) is recovered first, so expiry can never
        # drop an unrecovered delivery obligation.
        stale = self._conn.execute(
            "SELECT 1 FROM processed_events WHERE created_at <= ? LIMIT 1",
            (now - SEVEN_DAYS_SECONDS,),
        ).fetchone()
        if stale is None:
            return
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                "DELETE FROM processed_events WHERE created_at <= ?",
                (now - SEVEN_DAYS_SECONDS,),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._rollback_quietly()
            raise


def _extract_operation_id(normalized):
    for key in ("operation_id", "button_operation_id", "callback_operation_id",
                "challenge_operation_id"):
        value = _norm_id(normalized.get(key))
        if value is not None:
            return value
    payload = normalized.get("payload")
    if isinstance(payload, dict):
        value = _norm_id(payload.get("operation_id"))
        if value is not None:
            return value
    return None
