"""Durable workflow engine: every playbook run is a saved state machine.

Implements ADR 0012 and SPEC "Playbooks and the safety model"
(transitions table): PREPARED -> CONFIRMED -> APPLYING -> VERIFYING ->
COMPLETED, plus OUTCOME_UNKNOWN, RECOVERING, ROLLING_BACK,
HUMAN_REQUIRED, and the end states CANCELLED, ROLLED_BACK, FAILED.

The transition table itself is data, so it is implemented here as the
declarative ``TRANSITION_TABLE`` (from_state, event, to_state, what is
saved first, approval needed -- the columns of SPEC's table). Branches
the spec leaves to context (last step? resumed run? R1/R2 retry vs
rollback? R2-H flash?) are split into explicit events; the caller
(executor/recovery, M1 proper) chooses the event from run context.
This module validates the *shape* of change only: approvals are
enforced by policy.py and re-checked by the executor (ADR 0011).

Persistence reuses core/turn_intake.py's style: one SQLite connection,
``isolation_level=None`` with explicit ``BEGIN IMMEDIATE`` transactions,
a lock, WAL + ``synchronous=FULL`` on the data partition (SPEC:265),
and a caller-injected clock (tests pass a fake). Every transition --
state update plus journal row, in one transaction -- is saved before
the next action can happen (SPEC:193). Events are ordered by the
journal-wide autoincrement sequence beside the clock, never by wall
time alone (SPEC:266). Journal rows also carry a boot generation from
an injected boot-id provider (clock-style; 0 when none is given), so
recovery can tell which boot an event happened in without trusting
wall time.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class WorkflowError(Exception):
    """Illegal transition, unknown run, or duplicate run."""


class WorkflowState(str, Enum):
    PREPARED = "PREPARED"
    CONFIRMED = "CONFIRMED"
    APPLYING = "APPLYING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    ROLLED_BACK = "ROLLED_BACK"
    FAILED = "FAILED"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
    RECOVERING = "RECOVERING"
    ROLLING_BACK = "ROLLING_BACK"
    HUMAN_REQUIRED = "HUMAN_REQUIRED"


TERMINAL_STATES = frozenset({
    WorkflowState.COMPLETED, WorkflowState.CANCELLED,
    WorkflowState.ROLLED_BACK, WorkflowState.FAILED,
})
# SPEC:220: "Every end state frees the lock." The box-wide change lock
# itself will be taken and freed by the executor/policy layer; this
# module only names which states end a run.


class WorkflowEvent(str, Enum):
    APPROVED = "approved"  # matching yes (+ box button for R2/R2-H), in time
    DECLINED_NO_STEPS_DONE = "declined_no_steps_done"  # no/cancel/timeout/reboot/changed plan
    DECLINED_RESUMED = "declined_resumed"  # resumed run: no/cancel/changed plan
    PAUSED_RESUMED = "paused_resumed"  # stop/timeout/reboot/changed target-or-state
    STEP_STARTED = "step_started"
    INTERRUPTED_NO_STEPS_DONE = "interrupted_no_steps_done"
    INTERRUPTED_RESUMED = "interrupted_resumed"
    STEP_RETURNED = "step_returned"
    INTERRUPTED = "interrupted"  # power cut / crash / lost link mid-step
    VERIFIED_MORE_STEPS = "verified_more_steps"
    VERIFIED_LAST_STEP = "verified_last_step"
    VERIFIED_AFTER_PAUSE = "verified_after_pause"  # going on needs a new yes
    VERIFY_FAILED_RETRYABLE = "verify_failed_retryable"  # R1/R2, same boot, <2 retries
    VERIFY_FAILED = "verify_failed"  # R1/R2 reads wrong: roll back
    FLASH_VERIFY_FAILED = "flash_verify_failed"  # R2-H reads wrong/uncertain: never retry
    RECOVERY_STARTED = "recovery_started"
    RECOVERY_ATTEMPTS_EXHAUSTED = "recovery_attempts_exhausted"  # 3 interrupted attempts
    STEP_FOUND_DONE = "step_found_done"
    STEP_NOT_DONE = "step_not_done"  # R1/R2 was not done: roll back
    FLASH_FOUND_DONE = "flash_found_done"
    FLASH_RECOVERED_KNOWN_STATE = "flash_recovered_known_state"
    GUIDED_RECOVERY_FAILED = "guided_recovery_failed"
    CANNOT_TELL_WAITING = "cannot_tell_waiting"  # wait out auto-revert, read again
    CANNOT_TELL_STILL_UNKNOWN = "cannot_tell_still_unknown"
    UNDO_STEP_COMPLETED = "undo_step_completed"
    UNDO_COMPLETED_VERIFIED = "undo_completed_verified"
    UNDO_STILL_PENDING = "undo_still_pending"  # RECOVERING a rollback: never forward
    UNDO_VERIFIED_COMPLETE = "undo_verified_complete"
    UNDO_FAILED_TWICE = "undo_failed_twice"
    HUMAN_STEPS_DONE = "human_steps_done"
    ADMIN_CLOSED = "admin_closed"


S = WorkflowState
E = WorkflowEvent

MAX_RECOVERY_ATTEMPTS = 3  # interrupted recovery/rollback attempts (SPEC:213)


@dataclass(frozen=True)
class TransitionRule:
    from_state: WorkflowState
    event: WorkflowEvent
    to_state: WorkflowState
    saved_first: str = ""        # SPEC table: "Saved first"
    approval_needed: str = ""    # SPEC table: "Approval needed"


# Declarative table, SPEC:195-218. One rule per (from, event): conditional
# branches are distinct events so the table stays pure data, testable
# without an executor, a device, or a clock.
TRANSITION_TABLE: tuple[TransitionRule, ...] = (
    # PREPARED (SPEC:197-200)
    TransitionRule(S.PREPARED, E.APPROVED, S.CONFIRMED,
                   "approval used, challenge closed, lock taken, one transaction",
                   "the open challenge, answered by the actor it names"),
    TransitionRule(S.PREPARED, E.DECLINED_NO_STEPS_DONE, S.CANCELLED, "challenge closed"),
    TransitionRule(S.PREPARED, E.DECLINED_RESUMED, S.ROLLING_BACK, "challenge closed"),
    TransitionRule(S.PREPARED, E.PAUSED_RESUMED, S.PREPARED, "challenge closed",
                   "a new yes to go on"),
    # CONFIRMED (SPEC:201-202)
    TransitionRule(S.CONFIRMED, E.STEP_STARTED, S.APPLYING,
                   "the step's intent: expected state before and after"),
    TransitionRule(S.CONFIRMED, E.INTERRUPTED_NO_STEPS_DONE, S.CANCELLED, "nothing new",
                   "a new yes to start again, or to go on"),
    TransitionRule(S.CONFIRMED, E.INTERRUPTED_RESUMED, S.PREPARED,
                   "nothing new", "a new yes to go on"),
    # APPLYING / VERIFYING (SPEC:203-207)
    TransitionRule(S.APPLYING, E.STEP_RETURNED, S.VERIFYING, "its result"),
    TransitionRule(S.APPLYING, E.INTERRUPTED, S.OUTCOME_UNKNOWN, "nothing new: intent saved"),
    TransitionRule(S.VERIFYING, E.INTERRUPTED, S.OUTCOME_UNKNOWN, "nothing new: intent saved"),
    TransitionRule(S.VERIFYING, E.VERIFIED_MORE_STEPS, S.APPLYING, "step verified; next intent saved"),
    TransitionRule(S.VERIFYING, E.VERIFIED_LAST_STEP, S.COMPLETED, "step verified"),
    TransitionRule(S.VERIFYING, E.VERIFIED_AFTER_PAUSE, S.PREPARED, "step verified",
                   "a new read-back and yes first"),
    TransitionRule(S.VERIFYING, E.VERIFY_FAILED_RETRYABLE, S.APPLYING,
                   "the failure and the retry count (max 2, same boot)"),
    TransitionRule(S.VERIFYING, E.VERIFY_FAILED, S.ROLLING_BACK, "the failure"),
    TransitionRule(S.VERIFYING, E.FLASH_VERIFY_FAILED, S.RECOVERING, "the failure",
                   "none; flashing again is a new run"),
    # OUTCOME_UNKNOWN (SPEC:208)
    TransitionRule(S.OUTCOME_UNKNOWN, E.RECOVERY_STARTED, S.RECOVERING,
                   "the recovery attempt number"),
    TransitionRule(S.OUTCOME_UNKNOWN, E.RECOVERY_ATTEMPTS_EXHAUSTED, S.HUMAN_REQUIRED,
                   "the recovery attempt number (3 interrupted attempts)"),
    # RECOVERING (SPEC:209-213). A rollback interrupted mid-undo recovers
    # via the UNDO_* events, never the forward STEP_* events (SPEC:215).
    TransitionRule(S.RECOVERING, E.STEP_FOUND_DONE, S.VERIFYING, "what the device showed"),
    TransitionRule(S.RECOVERING, E.STEP_NOT_DONE, S.ROLLING_BACK, "what the device showed"),
    TransitionRule(S.RECOVERING, E.FLASH_FOUND_DONE, S.VERIFYING, "what the device showed"),
    TransitionRule(S.RECOVERING, E.FLASH_RECOVERED_KNOWN_STATE, S.ROLLED_BACK,
                   "each guided recovery step"),
    TransitionRule(S.RECOVERING, E.GUIDED_RECOVERY_FAILED, S.HUMAN_REQUIRED,
                   "each guided recovery step"),
    TransitionRule(S.RECOVERING, E.CANNOT_TELL_WAITING, S.RECOVERING, "when the wait began"),
    TransitionRule(S.RECOVERING, E.CANNOT_TELL_STILL_UNKNOWN, S.HUMAN_REQUIRED,
                   "when the wait began"),
    TransitionRule(S.RECOVERING, E.INTERRUPTED, S.OUTCOME_UNKNOWN,
                   "nothing new: attempt number saved when it began"),
    TransitionRule(S.RECOVERING, E.UNDO_STILL_PENDING, S.ROLLING_BACK, "what the device showed"),
    TransitionRule(S.RECOVERING, E.UNDO_VERIFIED_COMPLETE, S.ROLLED_BACK, "what the device showed"),
    # ROLLING_BACK (SPEC:214-216)
    TransitionRule(S.ROLLING_BACK, E.UNDO_STEP_COMPLETED, S.ROLLING_BACK, "its undo intent"),
    TransitionRule(S.ROLLING_BACK, E.UNDO_COMPLETED_VERIFIED, S.ROLLED_BACK, "its undo intent"),
    TransitionRule(S.ROLLING_BACK, E.INTERRUPTED, S.OUTCOME_UNKNOWN, "nothing new"),
    TransitionRule(S.ROLLING_BACK, E.UNDO_FAILED_TWICE, S.HUMAN_REQUIRED, "the failure"),
    # HUMAN_REQUIRED (SPEC:217-218)
    TransitionRule(S.HUMAN_REQUIRED, E.HUMAN_STEPS_DONE, S.RECOVERING, "what they did"),
    TransitionRule(S.HUMAN_REQUIRED, E.ADMIN_CLOSED, S.FAILED,
                   "who closed it, and what is known", "admin yes plus the box button"),
)

# Backwards-friendly alias: the table is the data, under either name.
TRANSITIONS = TRANSITION_TABLE


def _index(table) -> dict:
    idx = {}
    for rule in table:
        key = (rule.from_state, rule.event)
        if key in idx:
            raise WorkflowError(f"duplicate transition rule: {rule}")
        idx[key] = rule
    return idx


_INDEX = _index(TRANSITION_TABLE)


def _coerce_state(value) -> WorkflowState:
    if isinstance(value, WorkflowState):
        return value
    try:
        return WorkflowState(str(value).strip().upper())
    except ValueError:
        raise WorkflowError(f"unknown workflow state: {value!r}") from None


def _coerce_event(value) -> WorkflowEvent:
    if isinstance(value, WorkflowEvent):
        return value
    try:
        return WorkflowEvent(str(value).strip().lower())
    except ValueError:
        raise WorkflowError(f"unknown workflow event: {value!r}") from None


def next_state(from_state, event) -> WorkflowState:
    """Target for (from_state, event); WorkflowError if the move is illegal."""
    rule = _INDEX.get((_coerce_state(from_state), _coerce_event(event)))
    if rule is None:
        raise WorkflowError(
            f"illegal workflow transition: {_coerce_state(from_state).value}"
            f" --{_coerce_event(event).value}--> ?")
    return rule.to_state


def can_transition(from_state, event, to_state=None) -> bool:
    """True iff the table has this move (and target, when given). Never raises
    for a merely illegal move; unknown state/event names also return False."""
    try:
        src, ev = _coerce_state(from_state), _coerce_event(event)
        dst = _coerce_state(to_state) if to_state is not None else None
    except WorkflowError:
        return False
    rule = _INDEX.get((src, ev))
    if rule is None:
        return False
    return dst is None or rule.to_state is dst


def allowed_transitions(from_state) -> tuple[TransitionRule, ...]:
    src = _coerce_state(from_state)
    return tuple(r for r in TRANSITION_TABLE if r.from_state is src)


def _now_from_clock(clock) -> float:
    """Same clock shapes as turn_intake: callable, .now(), datetime, or value."""
    if clock is None:
        return time.time()
    value = clock() if callable(clock) else getattr(clock, "now", clock)
    if callable(value):
        value = value()
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float(value)


def _boot_generation_from(provider) -> int:
    """Boot-id provider, injected clock-style: a callable or a plain number.
    None -> 0 (tests, recovery imports with no provider); production injects
    the box's monotonic boot generation, since wall time cannot be trusted
    across a power cut."""
    if provider is None:
        return 0
    return int(provider() if callable(provider) else provider)


def _next_recovery_attempts(src, ev, current: int, override) -> int:
    """SPEC:213: an interrupted recovery or rollback counts toward the limit
    of 3. An explicit override (the attempt number saved when a recovery
    began) still wins, keeping the seed seam for tests and recovery imports."""
    if override is not None:
        return override
    if src in (S.RECOVERING, S.ROLLING_BACK) and ev is E.INTERRUPTED:
        return current + 1
    return current


@dataclass
class WorkflowRun:
    run_id: str
    state: WorkflowState
    playbook_id: str | None = None
    risk_class: str | None = None
    resumed: bool = False           # some steps already done (SPEC:190)
    recovery_attempts: int = 0      # interrupted attempts count toward 3 (SPEC:213)
    retry_count: int = 0            # same-boot R1/R2 retries, max 2 (SPEC:206)
    version: int = 0
    created_at: float | None = None
    updated_at: float | None = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
    run_id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    playbook_id TEXT,
    risk_class TEXT,
    resumed INTEGER NOT NULL DEFAULT 0,
    recovery_attempts INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    from_state TEXT,
    event TEXT NOT NULL,
    to_state TEXT NOT NULL,
    ts REAL NOT NULL,
    boot_generation INTEGER NOT NULL DEFAULT 0,
    details_json TEXT
);
"""


class WorkflowEngine:
    """Durable runs on one SQLite file at ``db_path``; ``clock`` and
    ``boot_id_provider`` are injectable (fakes in tests; journal rows
    record the provider's boot generation, 0 when none is given).

    ``transition_table`` defaults to the declarative TRANSITION_TABLE;
    a caller may load its own table of TransitionRules from elsewhere.
    """

    def __init__(self, db_path, clock=None, boot_id_provider=None, *,
                 transition_table=TRANSITION_TABLE):
        self.db_path = str(db_path)
        self._clock = clock
        self._boot_id_provider = boot_id_provider
        self._index = _index(transition_table)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None  # explicit transactions, as turn_intake
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.executescript(_SCHEMA)

    def close(self):
        with self._lock:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def _now(self) -> float:
        return _now_from_clock(self._clock)

    def _boot_generation(self) -> int:
        return _boot_generation_from(self._boot_id_provider)

    def create_run(self, run_id=None, *, playbook_id=None, risk_class=None,
                   resumed=False, initial_state=WorkflowState.PREPARED) -> WorkflowRun:
        """Create a run (production: PREPARED). ``initial_state`` is a seed
        seam for tests/recovery imports, not a way to skip approval."""
        run_id = run_id or "run-" + uuid.uuid4().hex
        now = self._now()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "INSERT INTO workflows(run_id, state, playbook_id, risk_class,"
                    " resumed, recovery_attempts, retry_count, version, created_at,"
                    " updated_at) VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?, ?)",
                    (run_id, _coerce_state(initial_state).value, playbook_id,
                     risk_class, 1 if resumed else 0, now, now))
                self._conn.execute("COMMIT")
            except sqlite3.IntegrityError:
                self._rollback_quietly()
                raise WorkflowError(f"duplicate workflow run: {run_id}") from None
            except Exception:
                self._rollback_quietly()
                raise
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> WorkflowRun:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM workflows WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise WorkflowError(f"unknown workflow run: {run_id}")
        return self._row_to_run(row)

    def transition(self, run_id: str, event, to_state=None, *, details=None,
                   recovery_attempts=None, retry_count=None) -> WorkflowRun:
        """Apply one table transition: validation, state update and journal
        row in a single transaction, saved before returning (SPEC:193).
        Illegal moves raise WorkflowError and change nothing.

        The engine counts recovery attempts itself (SPEC:213): each
        RECOVERING/ROLLING_BACK --interrupted--> OUTCOME_UNKNOWN increments
        ``recovery_attempts`` (an explicit ``recovery_attempts`` overrides,
        as the seed seam), and ``recovery_started`` is illegal once the
        count reaches MAX_RECOVERY_ATTEMPTS -- the legal move is then
        ``recovery_attempts_exhausted``."""
        ev = _coerce_event(event)
        wanted = _coerce_state(to_state) if to_state is not None else None
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    "SELECT * FROM workflows WHERE run_id = ?", (run_id,)).fetchone()
                if row is None:
                    raise WorkflowError(f"unknown workflow run: {run_id}")
                src = _coerce_state(row["state"])
                rule = self._index.get((src, ev))
                if rule is None or (wanted is not None and rule.to_state is not wanted):
                    raise WorkflowError(
                        f"illegal workflow transition: {src.value} --{ev.value}-->"
                        f" {wanted.value if wanted else '?'}")
                attempts = _next_recovery_attempts(src, ev, row["recovery_attempts"],
                                                   recovery_attempts)
                if (src is S.OUTCOME_UNKNOWN and ev is E.RECOVERY_STARTED
                        and attempts >= MAX_RECOVERY_ATTEMPTS):
                    raise WorkflowError(
                        f"recovery attempts exhausted: {attempts} interrupted"
                        f" attempts (limit {MAX_RECOVERY_ATTEMPTS});"
                        f" {E.RECOVERY_ATTEMPTS_EXHAUSTED.value} is the legal move")
                now = self._now()
                self._conn.execute(
                    "UPDATE workflows SET state = ?, version = version + 1,"
                    " updated_at = ?,"
                    " recovery_attempts = ?,"
                    " retry_count = COALESCE(?, retry_count)"
                    " WHERE run_id = ?",
                    (rule.to_state.value, now, attempts, retry_count, run_id))
                self._conn.execute(
                    "INSERT INTO workflow_events(run_id, from_state, event, to_state,"
                    " ts, boot_generation, details_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, src.value, ev.value, rule.to_state.value, now,
                     self._boot_generation(),
                     json.dumps(details) if details is not None else None))
                self._conn.execute("COMMIT")
            except Exception:
                self._rollback_quietly()
                raise
        return self.get_run(run_id)

    def events(self, run_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, run_id, from_state, event, to_state, ts,"
                " boot_generation, details_json"
                " FROM workflow_events WHERE run_id = ? ORDER BY seq",
                (run_id,)).fetchall()
        return [dict(r) for r in rows]

    def _row_to_run(self, row) -> WorkflowRun:
        return WorkflowRun(
            run_id=row["run_id"], state=_coerce_state(row["state"]),
            playbook_id=row["playbook_id"], risk_class=row["risk_class"],
            resumed=bool(row["resumed"]),
            recovery_attempts=row["recovery_attempts"], retry_count=row["retry_count"],
            version=row["version"], created_at=row["created_at"],
            updated_at=row["updated_at"])

    def _rollback_quietly(self):
        try:
            self._conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass


# Friendly alias: the engine is the store.
WorkflowStore = WorkflowEngine
