"""Turn-API conformance suite (SPEC.md:299-317, ADR 0018).

One test per row of the Turn-API contract table in SPEC.md, plus
adversarial cases. Hermes and the native adapter must both pass this
identical suite on their pinned versions before either is used
(SPEC.md:303). An adapter runs it against itself by setting
TURN_API_SUBJECT="module:attr" (default core.turn_intake:TurnIntake).

Run: python3 -m unittest discover -s contract -v
"""

import importlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def _load_subject():
    spec = os.environ.get("TURN_API_SUBJECT", "core.turn_intake:TurnIntake")
    module_name, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module_name), attr or "TurnIntake")


SUBJECT = _load_subject()

# Independent of core.turn_intake: the suite must not inherit a wrong
# constant from the code it certifies (boundary tests use 604799/604800/604801).
SEVEN_DAYS = 7 * 24 * 60 * 60

USER = "42"
OTHER_USER = "43"
CHAT = "1001"
OTHER_CHAT = "2002"


class FakeClock:
    def __init__(self, start=1_700_000_000):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def base_turn(**overrides):
    turn = {
        "api_version": 1,
        "gateway_id": "gw-1",
        "platform": "telegram",
        "chat_id": CHAT,
        "user_id": USER,
        "event_id": "evt-1",
        "order_key": 1,
        "kind": "text",
        "text": "hello",
    }
    turn.update(overrides)
    return turn


def web_turn(**overrides):
    turn = {
        "api_version": 1,
        "gateway_id": "gw-1",
        "platform": "web",
        "chat_id": "web-1",
        "event_id": "we-1",
        "order_key": 1,
        "kind": "text",
        "text": "hi",
    }
    turn.update(overrides)
    return turn


class CountingHandler:
    """Records every dispatched turn plus the identity the core assigned."""

    def __init__(self):
        self.turns = []
        self.calls = []

    def __call__(self, turn, ctx):
        self.turns.append(turn)
        self.calls.append({"role": ctx.role, "user_id": ctx.user_id,
                           "chat_id": ctx.chat_id, "platform": ctx.platform})
        if turn.get("operation_id") is not None:
            ok = ctx.consume_challenge(turn["operation_id"])
            return [{"kind": "confirmation" if ok else "closed",
                     "text": "confirmed" if ok else "that question is closed",
                     "operation_id": turn["operation_id"]}]
        return [{"kind": "message", "text": "ok:" + str(turn.get("text", ""))}]


class StatefulHandler:
    """Keeps a per-chat counter in the core's dialogue state."""

    def __init__(self):
        self.seen = []

    def __call__(self, turn, ctx):
        state = ctx.get_chat_state()
        count = state.get("turns", 0) + 1
        state["turns"] = count
        ctx.set_chat_state(state)
        self.seen.append((ctx.chat_id, count))
        return [{"kind": "message", "text": f"{ctx.chat_id}:{count}"}]


class FakePlatform:
    """Receiving side of SPEC.md:303: every accepted delivery is kept
    (at least once) but each reply id is shown only once (dedupe by id)."""

    def __init__(self):
        self.delivered = []
        self.shown = []

    def deliver(self, reply):
        reply_id = reply["reply_id"]
        self.delivered.append(reply_id)
        if reply_id not in self.shown:
            self.shown.append(reply_id)
        return True


# Crash-injection subjects: the suite proves persistence timing by failing
# at the real seams (R-7, R-11), not by trusting the happy path.

class EnqueueCrashIntake(SUBJECT):
    def _enqueue_replies(self, *args, **kwargs):
        raise sqlite3.OperationalError("crash at the enqueue boundary")


class ChatWriteCrashIntake(SUBJECT):
    def _write_chat_progress(self, *args, **kwargs):
        raise RuntimeError("crash between event and chat writes")


class LostAckIntake(SUBJECT):
    """The platform accepted the reply, but the gateway died before it
    could record the ack."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lose_ack_once = True

    def _mark_sent(self, reply_id):
        if self.lose_ack_once:
            self.lose_ack_once = False
            raise RuntimeError("gateway crashed before recording the ack")
        super()._mark_sent(reply_id)


class TurnIntakeConformance(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="turn-intake-")
        self.db_path = os.path.join(self.dir, "data.sqlite3")
        self.clock = FakeClock()
        self._intakes = []

    def tearDown(self):
        for intake in self._intakes:
            intake.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def make(self, cls, handler=None, **kwargs):
        kwargs.setdefault("enrolled_user_ids", {USER, OTHER_USER})
        kwargs.setdefault("allowed_gateways", {"gw-1"})
        intake = cls(self.db_path, self.clock, handler=handler, **kwargs)
        self._intakes.append(intake)
        return intake

    def make_intake(self, handler=None, **kwargs):
        return self.make(SUBJECT, handler=handler, **kwargs)

    def query(self, sql, params=()):
        """Read the store from a second connection: what is committed,
        not what the object in hand claims."""
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def db_dump_text(self):
        conn = sqlite3.connect(self.db_path)
        try:
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            chunks = []
            for table in tables:
                rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                chunks.extend(repr(row) for row in rows)
            return "\n".join(chunks)
        finally:
            conn.close()

    def outbox_payloads(self, intake):
        return [row["payload"] for row in intake.outbox_rows()]

    def resend_rows(self, intake):
        return [r for r in intake.outbox_rows() if r["kind"] == "resend_request"]

    # -- SPEC.md:299 check order: overlapping failures ------------------------

    def test_precedence_version_gateway_before_identity(self):
        """Adversarial (SPEC.md:299) -- a bad version/gateway outranks a
        missing identity."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        turn = base_turn(api_version=2)
        del turn["user_id"]
        result = intake.handle(turn)
        self.assertEqual(result["status"], "rejected_version")
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_version'")[0][0], 1)
        self.assertEqual(handler.turns, [])

    def test_precedence_identity_before_event_id(self):
        """Adversarial (SPEC.md:299) -- an unenrolled id is rejected even
        when the event id is missing too."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        turn = base_turn(user_id="99")
        del turn["event_id"]
        result = intake.handle(turn)
        self.assertEqual(result["status"], "rejected_identity")
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_identity'")[0][0], 1)
        self.assertEqual(handler.turns, [])

    def test_precedence_duplicate_before_order_key(self):
        """Adversarial (SPEC.md:299, 307, 309) -- a redelivered event id is
        a duplicate even though its order key is now low."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="e1", order_key=2))
        copy = intake.handle(base_turn(event_id="e1", order_key=1))
        self.assertEqual(copy["status"], "duplicate")
        self.assertFalse(copy["journal"])
        self.assertEqual(intake.journal_entries(), [])
        self.assertEqual(len(handler.turns), 1)

    def test_precedence_duplicate_before_order_key_validation(self):
        """Adversarial (SPEC.md:299) -- order-key validation runs AFTER the
        duplicate lookup: a copy with a broken key is still a duplicate."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="e1", order_key=2))
        copy = intake.handle(base_turn(event_id="e1", order_key="garbage"))
        self.assertEqual(copy["status"], "duplicate")
        self.assertEqual(intake.journal_entries(), [])

    def test_malformed_order_key_rejected_at_the_order_key_check(self):
        """Adversarial (SPEC.md:299, 309) -- a malformed key fails at the
        fourth check; the turn never runs."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn(event_id="e1", order_key="1²"))
        self.assertEqual(result["status"], "rejected_malformed")
        self.assertTrue(result["journal"])
        self.assertEqual(handler.turns, [])
        self.assertEqual(intake.outbox_rows(), [])

    # -- SPEC.md:307 Duplicate delivery -------------------------------------

    def test_duplicate_delivery_handled_once(self):
        """SPEC.md:307 -- duplicate delivery: handled once, copy dropped."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        first = intake.handle(base_turn())
        second = intake.handle(base_turn())
        self.assertEqual(first["status"], "accepted")
        self.assertEqual(second, {"status": "duplicate", "reply_ids": [], "journal": False})
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(len(intake.outbox_rows()), 1)
        self.assertEqual(intake.journal_entries(), [])

    def test_same_event_id_different_content_still_duplicate(self):
        """Adversarial (SPEC.md:307) -- dedupe is by event id alone."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(text="original"))
        copy = intake.handle(base_turn(text="tampered", order_key=99))
        self.assertEqual(copy["status"], "duplicate")
        self.assertEqual([t["text"] for t in handler.turns], ["original"])
        self.assertEqual(intake.last_order_key(CHAT), 1)  # copy advanced nothing

    # -- SPEC.md:308 Replay + the 7-day boundary (R-16) ------------------------

    def test_replay_within_seven_days_dropped(self):
        """SPEC.md:308 -- replay dropped while its event id is kept (7 days)."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn())
        self.clock.advance(SEVEN_DAYS - 1)
        replay = intake.handle(base_turn())
        self.assertEqual(replay["status"], "duplicate")
        self.assertEqual(len(handler.turns), 1)

    def test_replay_after_seven_days_counts_as_late(self):
        """SPEC.md:308 -- after 7 days the id is gone; replay counts as late."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn())
        self.clock.advance(SEVEN_DAYS + 1)
        replay = intake.handle(base_turn())
        self.assertEqual(replay["status"], "rejected_late")
        self.assertTrue(replay["journal"])
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(len(intake.journal_entries()), 1)

    def test_replay_boundary_604799_is_still_duplicate(self):
        """Boundary (SPEC.md:308) -- one second under 7 days: duplicate."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn())
        self.clock.advance(604799)
        self.assertEqual(intake.handle(base_turn())["status"], "duplicate")

    def test_replay_boundary_604800_counts_as_late(self):
        """Boundary (SPEC.md:308) -- exactly 7 days: the id is gone."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn())
        self.clock.advance(604800)
        self.assertEqual(intake.handle(base_turn())["status"], "rejected_late")

    def test_replay_boundary_604801_counts_as_late(self):
        """Boundary (SPEC.md:308) -- one second past 7 days: late."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn())
        self.clock.advance(604801)
        self.assertEqual(intake.handle(base_turn())["status"], "rejected_late")

    # -- SPEC.md:309 Out-of-order / late ---------------------------------------

    def test_out_of_order_late_rejected_never_answers_challenge(self):
        """SPEC.md:309 -- late rejected+journaled at the order-key check; never
        runs and never answers an open question."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="e1", order_key=2))
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        late_press = base_turn(event_id="e2", order_key=1, kind="button_press",
                               operation_id="op-1")
        result = intake.handle(late_press)
        self.assertEqual(result["status"], "rejected_late")
        self.assertTrue(result["journal"])
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(intake.executed_operations(), [])
        challenge = intake.current_challenge()
        self.assertEqual(challenge["operation_id"], "op-1")
        self.assertFalse(challenge["consumed"])
        # The still-open challenge can be answered by an in-order press.
        ok = intake.handle(base_turn(event_id="e3", order_key=3,
                                     kind="button_press", operation_id="op-1"))
        self.assertEqual(ok["status"], "accepted")
        self.assertEqual(intake.executed_operations(), ["op-1"])

    def test_order_key_equal_to_last_is_late(self):
        """Adversarial (SPEC.md:309) -- equal is not strictly higher: late."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="e1", order_key=5))
        result = intake.handle(base_turn(event_id="e2", order_key=5))
        self.assertEqual(result["status"], "rejected_late")
        self.assertTrue(result["journal"])
        self.assertEqual(len(handler.turns), 1)

    def test_late_rejection_persists_resend_request_same_chat(self):
        """SPEC.md:309 (R-4) -- the box asks the person to send it again:
        the resend reply is persisted for the same chat, its payload asks
        for a resend, the order key does not advance and the challenge is
        untouched."""
        intake = self.make_intake()
        intake.handle(base_turn(event_id="e1", order_key=2))
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        result = intake.handle(base_turn(event_id="e2", order_key=1))
        self.assertEqual(result["status"], "rejected_late")
        rows = self.resend_rows(intake)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["reply_id"], "late:e2")
        self.assertEqual(row["chat_id"], CHAT)
        self.assertEqual(row["platform"], "telegram")
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["payload"]["kind"], "resend_request")
        self.assertIn("again", row["payload"]["text"])
        self.assertEqual(result["reply_ids"], ["late:e2"])
        self.assertEqual(intake.last_order_key(CHAT), 2)  # not advanced
        self.assertFalse(intake.current_challenge()["consumed"])  # untouched
        # Redelivering the same late event keeps the one stable resend row.
        again = intake.handle(base_turn(event_id="e2", order_key=1))
        self.assertEqual(again["reply_ids"], ["late:e2"])
        self.assertEqual(len(self.resend_rows(intake)), 1)
        sent = intake.drain_outbox(sender=lambda r: True)
        self.assertIn("late:e2", sent)

    # -- SPEC.md:310 Two chats at once -----------------------------------------

    def test_two_chats_isolated(self):
        """SPEC.md:310 -- two chats at once: separate state, nothing crosses."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        a = intake.handle(base_turn(event_id="a1", chat_id=CHAT, order_key=1, text="a"))
        b = intake.handle(base_turn(event_id="b1", chat_id=OTHER_CHAT, user_id=OTHER_USER,
                                    order_key=1, text="b"))
        self.assertEqual(a["status"], "accepted")
        self.assertEqual(b["status"], "accepted")  # other's order-1 is not late here
        late = intake.handle(base_turn(event_id="a2", chat_id=CHAT, order_key=1, text="late"))
        self.assertEqual(late["status"], "rejected_late")
        b2 = intake.handle(base_turn(event_id="b2", chat_id=OTHER_CHAT, user_id=OTHER_USER,
                                     order_key=2, text="b2"))
        self.assertEqual(b2["status"], "accepted")
        seen = [(t["chat_id"], t["text"]) for t in handler.turns]
        self.assertEqual(seen, [(CHAT, "a"), (OTHER_CHAT, "b"), (OTHER_CHAT, "b2")])
        chats = sorted({r["chat_id"] for r in intake.outbox_rows()
                        if r["kind"] != "resend_request"})
        self.assertEqual(chats, [CHAT, OTHER_CHAT])
        self.assertEqual(intake.last_order_key(CHAT), 1)
        self.assertEqual(intake.last_order_key(OTHER_CHAT), 2)

    def test_per_chat_dialogue_state_interleaved(self):
        """SPEC.md:310 (R-5) -- real per-chat dialogue state: the same user
        interleaves two chats and each reply lands in its own chat with
        its own content."""
        handler = StatefulHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="a1", chat_id=CHAT, order_key=1))
        intake.handle(base_turn(event_id="b1", chat_id=OTHER_CHAT, order_key=1))
        intake.handle(base_turn(event_id="a2", chat_id=CHAT, order_key=2))
        intake.handle(base_turn(event_id="b2", chat_id=OTHER_CHAT, order_key=2))
        self.assertEqual(handler.seen, [(CHAT, 1), (OTHER_CHAT, 1),
                                        (CHAT, 2), (OTHER_CHAT, 2)])
        delivered = [(r["chat_id"], r["payload"]["text"])
                     for r in intake.outbox_rows() if r["kind"] == "message"]
        self.assertEqual(delivered, [(CHAT, f"{CHAT}:1"), (OTHER_CHAT, f"{OTHER_CHAT}:1"),
                                     (CHAT, f"{CHAT}:2"), (OTHER_CHAT, f"{OTHER_CHAT}:2")])
        self.assertEqual(intake.chat_state(f"telegram:{CHAT}"), {"turns": 2})
        self.assertEqual(intake.chat_state(f"telegram:{OTHER_CHAT}"), {"turns": 2})

    def test_per_chat_dialogue_state_survives_restart(self):
        """SPEC.md:310 (R-5) -- the dialogue state is persisted per chat:
        after a restart the conversation continues where it left off."""
        handler = StatefulHandler()
        intake = self.make_intake(handler=handler)
        intake.handle(base_turn(event_id="a1", chat_id=CHAT, order_key=1))
        intake.handle(base_turn(event_id="a2", chat_id=CHAT, order_key=2))
        intake.close()
        restarted = self.make_intake(handler=handler)
        restarted.handle(base_turn(event_id="a3", chat_id=CHAT, order_key=3))
        texts = [r["payload"]["text"] for r in restarted.outbox_rows()
                 if r["kind"] == "message"]
        self.assertEqual(texts, [f"{CHAT}:1", f"{CHAT}:2", f"{CHAT}:3"])

    # -- SPEC.md:311 Identity -----------------------------------------------------

    def test_identity_categories_rejected_journaled_never_dispatched(self):
        """SPEC.md:311 (R-2) -- every identity category (missing, malformed
        in each way, unenrolled) leaves a PERSISTED journal entry and zero
        dispatch, zero outbox rows."""
        handler = CountingHandler()
        categories = {
            "missing": lambda t: t.pop("user_id"),
            "empty string": lambda t: t.update(user_id=""),
            "whitespace": lambda t: t.update(user_id="  "),
            "non-numeric": lambda t: t.update(user_id="alice-42"),
            "unicode digits": lambda t: t.update(user_id="٤٢"),
            "non-convertible": lambda t: t.update(user_id="1²"),
            "oversized": lambda t: t.update(user_id="9" * 20),
            "zero": lambda t: t.update(user_id=0),
            "negative": lambda t: t.update(user_id=-5),
            "boolean": lambda t: t.update(user_id=True),
            "float": lambda t: t.update(user_id=4.5),
            "unenrolled": lambda t: t.update(user_id="99"),
        }
        for name, mutate in categories.items():
            with self.subTest(category=name):
                intake = self.make_intake(handler=handler)
                turn = base_turn(event_id=f"evt-{name}")
                mutate(turn)
                result = intake.handle(turn)
                self.assertEqual(result["status"], "rejected_identity", name)
                self.assertTrue(result["journal"], name)
                self.assertEqual(self.query(
                    "SELECT COUNT(*) FROM journal WHERE status = 'rejected_identity'"
                    " AND event_id = ?", (f"evt-{name}",)
                )[0][0], 1, name)
                self.assertEqual(self.query("SELECT COUNT(*) FROM outbox")[0][0], 0, name)
                self.assertEqual(handler.turns, [], name)
                intake.close()

    def test_bounded_decimal_identity_accepted(self):
        """SPEC.md:311 -- a bounded convertible decimal id is fine, in
        every spelling the API allows."""
        handler = CountingHandler()
        boundary = 2 ** 63 - 1
        intake = self.make_intake(handler=handler,
                                  enrolled_user_ids={USER, str(boundary)})
        self.assertEqual(intake.handle(base_turn(user_id=42))["status"], "accepted")
        self.assertEqual(intake.handle(
            base_turn(event_id="e2", order_key=2, user_id=" 42 "))["status"], "accepted")
        self.assertEqual(intake.handle(
            base_turn(event_id="e3", order_key=3,
                      user_id=boundary))["status"], "accepted")
        self.assertEqual(len(handler.turns), 3)

    def test_missing_identity_rejected_never_visitor(self):
        """SPEC.md:311 -- missing identity: rejected+journaled, never visitor."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        turn = base_turn()
        del turn["user_id"]
        result = intake.handle(turn)
        self.assertEqual(result["status"], "rejected_identity")
        self.assertTrue(result["journal"])
        self.assertEqual(handler.turns, [])
        self.assertIsNone(intake.last_order_key(CHAT))

    def test_malformed_identity_empty_string(self):
        """SPEC.md:311 + adversarial -- empty-string user id is malformed."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn(user_id="  "))
        self.assertEqual(result["status"], "rejected_identity")
        self.assertTrue(result["journal"])
        self.assertEqual(handler.turns, [])

    def test_malformed_identity_non_numeric_where_numeric_required(self):
        """SPEC.md:311 + adversarial -- Telegram user id must be numeric."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn(user_id="alice-42"))
        self.assertEqual(result["status"], "rejected_identity")
        self.assertTrue(result["journal"])
        self.assertEqual(handler.turns, [])

    def test_unenrolled_identity_rejected_never_visitor(self):
        """SPEC.md:311 -- unenrolled: rejected+journaled, never a visitor."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn(user_id="99"))
        self.assertEqual(result["status"], "rejected_identity")
        self.assertTrue(result["journal"])
        self.assertEqual(handler.turns, [])
        # The rejected turn consumed neither the order key nor the event id.
        ok = intake.handle(base_turn(user_id=USER))
        self.assertEqual(ok["status"], "accepted")

    def test_bad_version_or_gateway_rejected_first(self):
        """SPEC.md:299 -- version/gateway is the first check; id not burned."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        bad_version = intake.handle(base_turn(api_version=2))
        bad_gateway = intake.handle(base_turn(event_id="e9", gateway_id="rogue"))
        self.assertEqual(bad_version["status"], "rejected_version")
        self.assertEqual(bad_gateway["status"], "rejected_version")
        self.assertEqual(handler.turns, [])
        ok = intake.handle(base_turn())  # same evt-1 now well-formed
        self.assertEqual(ok["status"], "accepted")

    # -- SPEC.md:299 gateways and web identity (R-3) -----------------------------

    def test_gateway_allowlist_required_no_fail_open(self):
        """SPEC.md:299 (R-3) -- without an explicit allowlist the intake
        refuses to start; there is no accept-anything default."""
        with self.assertRaises(ValueError):
            SUBJECT(self.db_path, self.clock)
        with self.assertRaises(ValueError):
            SUBJECT(self.db_path, self.clock, allowed_gateways=set())
        with self.assertRaises(ValueError):
            SUBJECT(self.db_path, self.clock, allowed_gateways={"  "})

    def test_unknown_gateway_rejected_even_when_all_else_valid(self):
        """SPEC.md:299 (R-3) -- an unknown gateway with an enrolled user and
        a good version is still rejected, journaled, never dispatched."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn(gateway_id="imitator"))
        self.assertEqual(result["status"], "rejected_version")
        self.assertTrue(result["journal"])
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_version'")[0][0], 1)
        self.assertEqual(handler.turns, [])
        self.assertEqual(intake.outbox_rows(), [])

    def test_web_admin_only_through_verified_session(self):
        """SPEC.md:299 (R-3) -- web identity comes from a verified session
        only; a claimed user id on the turn is ignored."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.bind_session("sess-1", USER)
        result = intake.handle(web_turn(session_id="sess-1", user_id=OTHER_USER))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(handler.calls[-1]["role"], "admin")
        self.assertEqual(handler.calls[-1]["user_id"], USER)  # session's user, not the claim

    def test_web_sessionless_turn_claiming_enrolled_id_is_visitor(self):
        """SPEC.md:299 (R-3) -- a sessionless web turn claiming an enrolled
        id is a visitor, never an admin."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(web_turn(user_id=USER))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(handler.calls[-1]["role"], "visitor")
        self.assertEqual(handler.calls[-1]["user_id"], "")

    def test_web_unknown_session_is_visitor(self):
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(web_turn(session_id="never-bound"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(handler.calls[-1]["role"], "visitor")

    def test_web_revoked_or_expired_session_is_visitor(self):
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        intake.bind_session("sess-1", USER)
        intake.bind_session("sess-2", USER, ttl_seconds=10)
        intake.revoke_session("sess-1")
        self.clock.advance(11)
        revoked = intake.handle(web_turn(event_id="w1", session_id="sess-1"))
        expired = intake.handle(web_turn(event_id="w2", order_key=2, session_id="sess-2"))
        self.assertEqual(revoked["status"], "accepted")
        self.assertEqual(expired["status"], "accepted")
        self.assertEqual([c["role"] for c in handler.calls], ["visitor", "visitor"])

    def test_web_session_cannot_be_bound_for_unenrolled_user(self):
        intake = self.make_intake()
        with self.assertRaises(ValueError):
            intake.bind_session("sess-x", "99")

    # -- SPEC.md:312 Gateway restart mid-turn -------------------------------------

    def test_gateway_restart_mid_turn_runs_once_reply_survives(self):
        """SPEC.md:312 -- restart mid-turn: turn runs once, reply sent at
        least once after restart, dedupe absorbs a duplicate."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn())
        self.assertEqual(result["status"], "accepted")
        reply_id = result["reply_ids"][0]
        self.assertEqual([r["reply_id"] for r in intake.pending_outbox()], [reply_id])
        intake.close()

        restarted = self.make_intake(handler=handler)
        again = restarted.handle(base_turn())  # platform re-delivers the turn
        self.assertEqual(again["status"], "duplicate")
        self.assertEqual(len(handler.turns), 1)
        sent = []
        drained = restarted.drain_outbox(sender=lambda r: sent.append(r) or True)
        self.assertEqual(drained, [reply_id])
        self.assertEqual([r["reply_id"] for r in sent], [reply_id])
        self.assertEqual(restarted.pending_outbox(), [])

    def test_crash_at_enqueue_boundary_leaves_result_committed(self):
        """SPEC.md:307/312 (R-7) -- failure at the actual enqueue boundary:
        from a second connection, the event id + result + order key are
        committed and the outbox row is absent; recovery heals the gap."""
        handler = CountingHandler()
        intake = self.make(EnqueueCrashIntake, handler=handler)
        with self.assertRaises(sqlite3.OperationalError):
            intake.handle(base_turn())
        self.assertEqual(self.query("SELECT COUNT(*) FROM processed_events")[0][0], 1)
        saved = json.loads(self.query("SELECT result_json FROM processed_events")[0][0])
        self.assertEqual(saved["status"], "accepted")
        self.assertEqual(len(saved["replies"]), 1)
        self.assertEqual(self.query("SELECT last_order_key FROM chats")[0][0], 1)
        self.assertEqual(self.query("SELECT COUNT(*) FROM outbox")[0][0], 0)
        intake.close()
        restarted = self.make_intake(handler=handler)
        self.assertEqual([r["reply_id"] for r in restarted.pending_outbox()], ["evt-1:0"])
        self.assertEqual(restarted.drain_outbox(sender=lambda r: True), ["evt-1:0"])

    def test_crash_between_event_and_chat_writes_rolls_back_everything(self):
        """SPEC.md:307 (R-7) -- a failure between the event write and the
        chat write rolls the whole transaction back: nothing persisted."""
        handler = CountingHandler()
        intake = self.make(ChatWriteCrashIntake, handler=handler)
        with self.assertRaises(RuntimeError):
            intake.handle(base_turn())
        self.assertEqual(len(handler.turns), 1)  # it ran, but nothing was saved
        self.assertEqual(self.query("SELECT COUNT(*) FROM processed_events")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM chats")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM outbox")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM journal")[0][0], 0)

    def test_crash_between_save_and_enqueue_recovers_outbox(self):
        """SPEC.md:312 -- crash after the result is saved but before the
        reply was enqueued: a fresh intake re-enqueues the same reply id."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn())
        reply_id = result["reply_ids"][0]
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM outbox WHERE reply_id = ?", (reply_id,))
        conn.commit()
        conn.close()
        intake.close()
        restarted = self.make_intake(handler=handler)
        self.assertEqual([r["reply_id"] for r in restarted.pending_outbox()], [reply_id])
        self.assertEqual(restarted.drain_outbox(sender=lambda r: True), [reply_id])

    def test_crash_gap_recovered_before_seven_day_expiry(self):
        """SPEC.md:308+312 (R-6) -- a missing outbox row is recovered
        BEFORE processed events expire: an unrecovered delivery obligation
        is never expired, even past the 7-day window."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        result = intake.handle(base_turn())
        reply_id = result["reply_ids"][0]
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM outbox WHERE reply_id = ?", (reply_id,))
        conn.commit()
        conn.close()
        intake.close()
        self.clock.advance(SEVEN_DAYS + 2)  # a week passes before the restart
        restarted = self.make_intake(handler=handler)
        self.assertEqual([r["reply_id"] for r in restarted.pending_outbox()], [reply_id])
        self.assertEqual(restarted.drain_outbox(sender=lambda r: True), [reply_id])
        # The event itself may now be expired -- the obligation was not.
        self.assertEqual(self.query("SELECT COUNT(*) FROM processed_events")[0][0], 0)

    # -- SPEC.md:313 Stale reply ---------------------------------------------------

    def test_stale_reply_rejected_question_closed(self):
        """SPEC.md:313 -- stale reply (old button / late yes): rejected with
        'that question is closed'; nothing runs."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        press = base_turn(event_id="p1", order_key=1, kind="button_press", operation_id="op-1")
        self.assertEqual(intake.handle(press)["status"], "accepted")
        late_yes = base_turn(event_id="p2", order_key=2, kind="text", text="yes",
                             operation_id="op-1")
        result = intake.handle(late_yes)
        self.assertEqual(result["status"], "accepted")
        payloads = self.outbox_payloads(intake)
        self.assertEqual(payloads[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), ["op-1"])  # ran exactly once

    def test_stale_plain_yes_question_closed(self):
        """SPEC.md:313 (R-9) -- a plain stale yes (no operation id) also
        hears 'that question is closed'."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        intake.handle(base_turn(event_id="p1", order_key=1, kind="button_press",
                                operation_id="op-1"))
        plain_yes = intake.handle(base_turn(event_id="p2", order_key=2, text="yes"))
        self.assertEqual(plain_yes["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), ["op-1"])

    def test_nonaffirmative_answer_does_not_consume(self):
        """SPEC.md:313 (R-9) -- only an affirmative counts: 'no' is a plain
        message, the question stays open, a later 'yes' answers it."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        no = intake.handle(base_turn(event_id="n1", order_key=1, text="no"))
        self.assertEqual(no["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "no")
        self.assertFalse(intake.current_challenge()["consumed"])
        yes = intake.handle(base_turn(event_id="n2", order_key=2, text="Yes"))
        self.assertEqual(yes["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "confirmation")
        self.assertEqual(intake.executed_operations(), ["op-1"])

    def test_no_with_operation_id_is_an_invalid_answer(self):
        """SPEC.md:313-314 (R-9) -- a turn carrying an operation id must
        ALSO be an affirmative answer: 'no' with an op id is rejected as
        an invalid answer, journalled, and the challenge is untouched.
        Buttons go through the SAME rule (round-3 R-9): a decline button
        -- decline text, or a declared non-affirmative answer value --
        never consumes either, while an affirmative button consumes
        exactly once."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        # Decline via text "no" carrying an operation id.
        no = intake.handle(base_turn(event_id="n1", order_key=1, kind="text",
                                     text="no", operation_id="op-1"))
        self.assertEqual(no["status"], "rejected_answer")
        self.assertTrue(no["journal"])
        self.assertEqual(no["reply_ids"], [])
        challenge = intake.current_challenge()
        self.assertEqual(challenge["operation_id"], "op-1")
        self.assertFalse(challenge["consumed"])  # untouched
        self.assertEqual(intake.executed_operations(), [])
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_answer'"
            " AND event_id = 'n1'")[0][0], 1)
        # Decline button, text-carried: a BUTTON turn with text "no" and
        # an operation id must not consume the challenge either.
        decline_text = intake.handle(base_turn(
            event_id="b1", order_key=2, kind="button_press", text="no",
            operation_id="op-1"))
        self.assertEqual(decline_text["status"], "rejected_answer")
        self.assertTrue(decline_text["journal"])
        self.assertEqual(decline_text["reply_ids"], [])
        self.assertFalse(intake.current_challenge()["consumed"])  # untouched
        self.assertEqual(intake.executed_operations(), [])
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_answer'"
            " AND event_id = 'b1'")[0][0], 1)
        # Decline button, declared-answer-carried: the button's declared
        # answer value is not affirmative, so it never consumes -- even
        # though its text is not a decline.
        decline_answer = intake.handle(base_turn(
            event_id="b2", order_key=3, kind="button_press", text="hello",
            answer="decline", operation_id="op-1"))
        self.assertEqual(decline_answer["status"], "rejected_answer")
        self.assertTrue(decline_answer["journal"])
        self.assertEqual(decline_answer["reply_ids"], [])
        self.assertFalse(intake.current_challenge()["consumed"])  # untouched
        self.assertEqual(intake.executed_operations(), [])
        self.assertEqual(self.query(
            "SELECT COUNT(*) FROM journal WHERE status = 'rejected_answer'"
            " AND event_id = 'b2'")[0][0], 1)
        # Untouched means still answerable: an affirmative button (the
        # bound actor, in the bound channel, declaring "yes") consumes
        # the challenge exactly once.
        yes_button = intake.handle(base_turn(
            event_id="b3", order_key=4, kind="button_press", text="hello",
            answer="yes", operation_id="op-1"))
        self.assertEqual(yes_button["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "confirmation")
        self.assertTrue(intake.current_challenge()["consumed"])
        self.assertEqual(intake.executed_operations(), ["op-1"])
        # ...and a replay of that affirmative button runs nothing twice.
        replay = intake.handle(base_turn(
            event_id="b4", order_key=5, kind="button_press", text="hello",
            answer="yes", operation_id="op-1"))
        self.assertEqual(replay["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"],
                         "that question is closed")
        self.assertEqual(intake.executed_operations(), ["op-1"])

    def test_challenge_open_requires_a_channel_binding(self):
        """SPEC.md:313-314 (R-9) -- channel binding is REQUIRED on every
        challenge: an open without a verified channel is refused."""
        intake = self.make_intake()
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER)
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER, channel="  ")
        self.assertIsNone(intake.current_challenge())

    def test_yes_in_bound_channel_consumes_challenge(self):
        """SPEC.md:313 (R-9) -- correct channel + an affirmative answer
        consumes the challenge."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        yes = intake.handle(base_turn(event_id="y1", order_key=1, text="yes"))
        self.assertEqual(yes["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "confirmation")
        self.assertTrue(intake.current_challenge()["consumed"])
        self.assertEqual(intake.executed_operations(), ["op-1"])

    def test_yes_from_wrong_channel_rejected_challenge_untouched(self):
        """SPEC.md:314 (R-9) -- the same admin's yes from the wrong chat
        answers nothing: the challenge stays open for its own channel."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        elsewhere = intake.handle(base_turn(event_id="y1", chat_id=OTHER_CHAT,
                                            order_key=1, text="yes"))
        self.assertEqual(elsewhere["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"],
                         "that question is closed")
        self.assertFalse(intake.current_challenge()["consumed"])
        self.assertEqual(intake.executed_operations(), [])

    def test_expired_challenge_yes_is_closed(self):
        """SPEC.md:313 (R-9) -- an expired challenge cannot be answered."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}", ttl_seconds=60)
        self.clock.advance(61)
        result = intake.handle(base_turn(event_id="y1", order_key=1, text="yes"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertFalse(intake.current_challenge()["consumed"])
        self.assertEqual(intake.executed_operations(), [])

    def test_challenge_replay_after_consumption_closed(self):
        """Adversarial (SPEC.md:313-314) -- replaying a consumed challenge's
        button answers nothing and runs nothing twice."""
        intake = self.make_intake()
        intake.open_challenge("op-9", USER, channel=f"telegram:{CHAT}")
        intake.handle(base_turn(event_id="p1", order_key=1, kind="button_press",
                                operation_id="op-9"))
        replay = intake.handle(base_turn(event_id="p2", order_key=2, kind="button_press",
                                         operation_id="op-9"))
        self.assertEqual(replay["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), ["op-9"])

    # -- SPEC.md:314 Inline buttons --------------------------------------------------

    def test_inline_button_answers_only_its_own_operation(self):
        """SPEC.md:314 -- a press answers only the challenge whose operation
        id it carries; a wrong-operation or wrong-actor press closes nothing."""
        intake = self.make_intake()
        intake.open_challenge("op-A", USER, channel=f"telegram:{CHAT}")
        wrong_op = intake.handle(base_turn(
            event_id="p1", order_key=1, kind="button_press", operation_id="op-B"))
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), [])
        self.assertFalse(intake.current_challenge()["consumed"])
        wrong_actor = intake.handle(base_turn(
            event_id="p2", order_key=2, kind="button_press", user_id=OTHER_USER,
            operation_id="op-A"))
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), [])
        right = intake.handle(base_turn(
            event_id="p3", order_key=3, kind="inline_button", operation_id="op-A"))
        self.assertEqual(right["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "confirmation")
        self.assertEqual(intake.executed_operations(), ["op-A"])
        self.assertTrue(intake.current_challenge()["consumed"])

    def test_challenge_bound_to_channel_wrong_channel_does_not_answer(self):
        """SPEC.md:314 (R-9) -- the challenge is bound to a channel: the
        right actor pressing from another chat answers nothing."""
        intake = self.make_intake()
        intake.open_challenge("op-C", USER, channel=f"telegram:{CHAT}")
        elsewhere = intake.handle(base_turn(
            event_id="p1", chat_id=OTHER_CHAT, order_key=1, kind="button_press",
            operation_id="op-C"))
        self.assertEqual(elsewhere["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertFalse(intake.current_challenge()["consumed"])
        self.assertEqual(intake.executed_operations(), [])
        home = intake.handle(base_turn(
            event_id="p2", order_key=1, kind="button_press", operation_id="op-C"))
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "confirmation")
        self.assertEqual(intake.executed_operations(), ["op-C"])

    # -- challenge lifecycle (R-8) ---------------------------------------------------

    def test_consumed_operation_id_can_never_reopen(self):
        """R-8 -- once an operation id ran, opening it again is refused,
        even after another challenge has taken the singleton slot."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        intake.handle(base_turn(event_id="p1", order_key=1, kind="button_press",
                                operation_id="op-1"))
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        intake.open_challenge("op-2", USER, channel=f"telegram:{CHAT}")  # a new question is fine
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")  # the consumed id stays dead
        self.assertEqual(intake.current_challenge()["operation_id"], "op-2")

    def test_identical_open_is_idempotent(self):
        """R-8 -- reopening the identical challenge changes nothing."""
        intake = self.make_intake()
        payload = {"risk": "R2"}
        first = intake.open_challenge("op-1", USER, payload, channel=f"telegram:{CHAT}")
        second = intake.open_challenge("op-1", USER, payload, channel=f"telegram:{CHAT}")
        self.assertEqual(first, second)
        self.assertFalse(second["consumed"])
        self.assertEqual(first["created_at"], second["created_at"])

    def test_mutated_open_rejected(self):
        """R-8 -- mutating the actor, payload or channel of an open
        challenge is refused."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, {"risk": "R2"}, channel=f"telegram:{CHAT}")
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", OTHER_USER, {"risk": "R2"},
                                  channel=f"telegram:{CHAT}")
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER, {"risk": "R1"},
                                  channel=f"telegram:{CHAT}")
        with self.assertRaises(ValueError):
            intake.open_challenge("op-1", USER, {"risk": "R2"},
                                  channel=f"telegram:{OTHER_CHAT}")
        self.assertFalse(intake.current_challenge()["consumed"])

    def test_success_requires_the_unique_execution_claim(self):
        """R-8 -- two in-order presses of the same operation id: exactly one
        claims the execution, the other is told the question is closed."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        first = intake.handle(base_turn(event_id="p1", order_key=1, kind="button_press",
                                        operation_id="op-1"))
        second = intake.handle(base_turn(event_id="p2", order_key=2, kind="button_press",
                                         operation_id="op-1"))
        self.assertEqual(self.outbox_payloads(intake)[-2]["kind"], "confirmation")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "that question is closed")
        self.assertEqual(intake.executed_operations(), ["op-1"])
        self.assertEqual(first["status"], "accepted")
        self.assertEqual(second["status"], "accepted")

    def test_conflicting_execution_claim_fails_closed(self):
        """R-8 -- the INSERT OR IGNORE execution claim is checked: when
        another run already claimed the operation id, the second
        confirmation fails and nothing runs twice."""
        intake = self.make_intake()
        intake.open_challenge("op-1", USER, channel=f"telegram:{CHAT}")
        # Another run on the same store already claimed op-1's execution.
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO executed_operations(operation_id, event_id, actor, ts)"
            " VALUES ('op-1', 'other-run', '43', 1)")
        conn.commit()
        conn.close()
        press = intake.handle(base_turn(event_id="p1", order_key=1,
                                        kind="button_press", operation_id="op-1"))
        self.assertEqual(press["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"],
                         "that question is closed")
        rows = self.query("SELECT event_id FROM executed_operations")
        self.assertEqual([r[0] for r in rows], ["other-run"])  # ran exactly once

    # -- SPEC.md:315 Box-initiated message ---------------------------------------------

    def test_box_initiated_message_delivered_at_least_once(self):
        """SPEC.md:315 -- box's own message delivered at least once to
        enrolled admins, retried with the same id until accepted."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        reply_id = intake.enqueue_box_message("Kolibri is installed", chat_id=CHAT)
        self.assertIsInstance(reply_id, str)
        attempts = []

        def failing_sender(reply):
            attempts.append(reply["reply_id"])
            return False

        self.assertEqual(intake.drain_outbox(sender=failing_sender), [])
        self.assertEqual([r["reply_id"] for r in intake.pending_outbox()], [reply_id])
        drained = intake.drain_outbox(sender=lambda r: attempts.append(r["reply_id"]) or True)
        self.assertEqual(drained, [reply_id])
        self.assertEqual(attempts, [reply_id, reply_id])  # same id every retry
        row = intake.outbox_rows()[0]
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["payload"]["text"], "Kolibri is installed")

    def test_box_message_fans_out_to_enrolled_admin_channels(self):
        """SPEC.md:315 (R-10) -- with no explicit target the message goes to
        every active enrolled-admin channel binding, each with its own id."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.bind_admin_channel("telegram", OTHER_CHAT, OTHER_USER)
        reply_ids = intake.enqueue_box_message("Power outage: running on battery")
        self.assertEqual(len(reply_ids), 2)
        rows = [r for r in intake.outbox_rows() if r["status"] == "pending"]
        self.assertEqual(sorted(r["chat_id"] for r in rows), [CHAT, OTHER_CHAT])
        self.assertEqual(len({r["reply_id"] for r in rows}), 2)
        sent = intake.drain_outbox(sender=lambda r: True)
        self.assertEqual(sorted(sent), sorted(reply_ids))

    def test_box_message_excludes_unenrolled_revoked_invalid(self):
        """SPEC.md:315 (R-10) -- an unenrolled user cannot be bound; a
        revoked or unknown chat is never sent to."""
        intake = self.make_intake()
        with self.assertRaises(ValueError):
            intake.bind_admin_channel("telegram", CHAT, "99")  # unenrolled
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.bind_admin_channel("telegram", OTHER_CHAT, OTHER_USER)
        intake.revoke_admin_channel("telegram", OTHER_CHAT)
        # The revoked channel is excluded from a broadcast...
        reply_ids = intake.enqueue_box_message("Ping")
        self.assertEqual([r["chat_id"] for r in intake.outbox_rows()], [CHAT])
        # ...and rejected as an explicit target, as is an unknown chat.
        with self.assertRaises(ValueError):
            intake.enqueue_box_message("Ping", chat_id=OTHER_CHAT)  # revoked
        with self.assertRaises(ValueError):
            intake.enqueue_box_message("Ping", chat_id="9999")  # never bound
        fresh = SUBJECT(os.path.join(self.dir, "empty.sqlite3"), self.clock,
                        enrolled_user_ids={USER}, allowed_gateways={"gw-1"})
        self._intakes.append(fresh)
        with self.assertRaises(ValueError):
            fresh.enqueue_box_message("Nobody is bound")

    def test_revoked_or_unenrolled_binding_skipped_at_delivery_time(self):
        """SPEC.md:315 (R-10) -- admin bindings are re-checked at DELIVERY
        time, not only at enqueue: a revoked or unenrolled binding is
        skipped at send time and the reply dropped and journalled."""
        sent = []
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.bind_admin_channel("telegram", OTHER_CHAT, OTHER_USER)
        reply_ids = intake.enqueue_box_message("Kolibri is installed")
        self.assertEqual(len(reply_ids), 2)
        intake.revoke_admin_channel("telegram", CHAT)
        conn = sqlite3.connect(self.db_path)  # the other admin was unenrolled
        conn.execute("DELETE FROM enrolled_users WHERE user_id = ?", (OTHER_USER,))
        conn.commit()
        conn.close()

        def sender(reply):
            sent.append(reply["reply_id"])
            return True

        self.assertEqual(intake.drain_outbox(sender=sender), [])
        self.assertEqual(sent, [])  # nothing delivered
        self.assertEqual(intake.pending_outbox(), [])  # dropped, not re-queued
        rows = intake.outbox_rows()
        self.assertEqual({r["status"] for r in rows}, {"dropped"})
        drops = [e for e in intake.journal_entries()
                 if e["status"] == "dropped_reply"]
        self.assertEqual(len(drops), 2)  # each drop is journalled

    # -- outbox drain semantics (R-11) ---------------------------------------------------

    def test_drain_requires_an_actual_sender(self):
        """R-11 -- without a sender nothing is marked sent."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.enqueue_box_message("Hello", chat_id=CHAT)
        with self.assertRaises(ValueError):
            intake.drain_outbox()
        self.assertEqual([r["status"] for r in intake.outbox_rows()], ["pending"])

    def test_sender_must_accept_explicitly(self):
        """R-11 -- a sender returning anything but True is not acceptance."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        reply_id = intake.enqueue_box_message("Hello", chat_id=CHAT)
        self.assertEqual(intake.drain_outbox(sender=lambda r: None), [])
        row = intake.outbox_rows()[0]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(intake.drain_outbox(sender=lambda r: True), [reply_id])

    def test_accepted_then_lost_ack_resends_same_id_receiver_dedupes(self):
        """SPEC.md:303+312 (R-11) -- the platform accepted but the gateway
        died before recording it: after the restart the same reply id is
        sent again and the receiving side dedupes by id."""
        handler = CountingHandler()
        intake = self.make(LostAckIntake, handler=handler)
        reply_id = intake.handle(base_turn())["reply_ids"][0]
        platform = FakePlatform()
        self.assertEqual(intake.drain_outbox(sender=platform.deliver), [])
        intake.close()
        restarted = self.make_intake(handler=handler)
        self.assertEqual(restarted.drain_outbox(sender=platform.deliver), [reply_id])
        self.assertEqual(platform.delivered, [reply_id, reply_id])  # at least once
        self.assertEqual(platform.shown, [reply_id])  # dedupe by reply id
        self.assertEqual(restarted.pending_outbox(), [])

    def test_outbox_retry_keeps_same_reply_id(self):
        """Adversarial (SPEC.md:303, 312) -- retries keep the reply id, so
        dedupe can absorb a duplicate delivery."""
        intake = self.make_intake()
        result = intake.handle(base_turn())
        reply_id = result["reply_ids"][0]
        seen = []

        def flaky(reply):
            seen.append(reply["reply_id"])
            if len(seen) == 1:
                raise RuntimeError("platform 503")
            return True

        self.assertEqual(intake.drain_outbox(sender=flaky), [])
        self.assertEqual(intake.drain_outbox(sender=flaky), [reply_id])
        self.assertEqual(seen, [reply_id, reply_id])
        self.assertEqual(intake.outbox_rows()[0]["reply_id"], reply_id)

    def test_reply_ack_dedupe_in_subject_with_duplicating_sender(self):
        """SPEC.md:303 (R-11) -- receiving-side dedupe lives in the subject
        (ingest_reply_ack), not only in a test fake: a dumb sender that
        delivers every reply twice handles each id once; the second copy
        is dropped and journalled."""
        handler = CountingHandler()
        intake = self.make_intake(handler=handler)
        reply_id = intake.handle(base_turn())["reply_ids"][0]
        shown = []

        def dumb_sender(reply):
            for _ in range(2):  # the platform redelivers every reply
                if intake.ingest_reply_ack(reply["reply_id"]):
                    shown.append(reply["reply_id"])
            return True

        self.assertEqual(intake.drain_outbox(sender=dumb_sender), [reply_id])
        self.assertEqual(shown, [reply_id])  # handled once, not twice
        self.assertFalse(intake.ingest_reply_ack(reply_id))  # a later copy too
        # Each duplicate copy (the in-drain one and the later one) is
        # dropped and journalled.
        self.assertEqual([e["status"] for e in intake.journal_entries()],
                         ["duplicate_reply", "duplicate_reply"])

    # -- SPEC.md:316 Voice note -----------------------------------------------------------

    def test_voice_note_transcript_only_audio_deleted(self):
        """SPEC.md:316 -- voice note transcribed by the core; audio deleted
        after transcription; only the transcript (opted in) is kept."""
        deleted = []
        intake = self.make_intake(
            transcriber=lambda ref: "transcribed hello",
            on_audio_deleted=deleted.append,
        )
        intake.set_retention_consent(USER, True)  # consent is in the record (R-12)
        result = intake.handle(base_turn(
            kind="voice_note", audio_ref="AUDIO-SECRET-REF", transcript_opt_in=True))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "transcribed hello")
        self.assertEqual(deleted, ["AUDIO-SECRET-REF"])  # deletion hook ran
        self.assertEqual(intake.stored_transcripts(), ["transcribed hello"])
        self.assertEqual(intake.audio_deletion_rows(), [])  # obligation fulfilled
        self.assertNotIn("AUDIO-SECRET-REF", self.db_dump_text())  # audio never persisted

    def test_voice_note_not_opted_in_keeps_no_transcript_anywhere(self):
        """SPEC.md:316 (R-12) -- without opt-in the transcript is never
        persisted: not in the transcript store, not in the saved result,
        not in any outbox copy, before or after a restart."""
        intake = self.make_intake(transcriber=lambda ref: "EPHEMERAL-SECRET-WORDS",
                                  on_audio_deleted=lambda ref: None)
        result = intake.handle(base_turn(event_id="v1", order_key=1,
                                         kind="voice_note", audio_ref="ref-1"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(intake.stored_transcripts(), [])
        reply = self.outbox_payloads(intake)[-1]
        self.assertNotIn("EPHEMERAL-SECRET-WORDS", reply["text"])
        self.assertNotIn("EPHEMERAL-SECRET-WORDS", self.db_dump_text())
        intake.close()
        restarted = self.make_intake()
        self.assertNotIn("EPHEMERAL-SECRET-WORDS", self.db_dump_text())
        self.assertEqual(restarted.stored_transcripts(), [])

    def test_opt_in_string_false_is_not_an_opt_in(self):
        """SPEC.md:316 (R-12) -- 'false' is not an opt-in, whatever
        truthiness a naive bool() would give it."""
        intake = self.make_intake(transcriber=lambda ref: "PRIVATE-WORDS",
                                  on_audio_deleted=lambda ref: None)
        result = intake.handle(base_turn(kind="voice_note", audio_ref="ref-2",
                                         transcript_opt_in="false"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(intake.stored_transcripts(), [])
        self.assertNotIn("PRIVATE-WORDS", self.db_dump_text())

    def test_gateway_claimed_opt_in_ignored_without_record_consent(self):
        """SPEC.md:316 (R-12) -- consent is verified, never a
        gateway-supplied string: the turn claims opt-in "true" but the
        enrolled-user record has no consent, so no transcript is
        persisted anywhere."""
        intake = self.make_intake(transcriber=lambda ref: "GW-CLAIMED-WORDS",
                                  on_audio_deleted=lambda ref: None)
        result = intake.handle(base_turn(kind="voice_note", audio_ref="ref-3",
                                         transcript_opt_in="true"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(intake.stored_transcripts(), [])
        self.assertNotIn("GW-CLAIMED-WORDS", self.db_dump_text())

    def test_record_consent_persists_transcript_to_transcripts_only(self):
        """SPEC.md:316 (R-12) -- consent in the enrolled-user record (set by
        the pairing/admin flow) is what counts, even when the gateway
        claims the opposite: the transcript goes to the transcript store
        only."""
        intake = self.make_intake(transcriber=lambda ref: "KEPT-WORDS",
                                  on_audio_deleted=lambda ref: None)
        with self.assertRaises(ValueError):
            intake.set_retention_consent("99", True)  # not enrolled: no record
        intake.set_retention_consent(USER, True)
        result = intake.handle(base_turn(kind="voice_note", audio_ref="ref-8",
                                         transcript_opt_in="false"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(intake.stored_transcripts(), ["KEPT-WORDS"])
        self.assertEqual(self.query("SELECT COUNT(*) FROM transcripts")[0][0], 1)
        self.assertEqual(self.outbox_payloads(intake)[-1]["kind"], "voice_transcript")

    def test_gateway_supplied_transcript_ignored(self):
        """SPEC.md:316 (R-13) -- the core's own STT is the only transcript
        source; a transcript field supplied by the gateway is ignored."""
        intake = self.make_intake(transcriber=lambda ref: "core transcription",
                                  on_audio_deleted=lambda ref: None)
        intake.set_retention_consent(USER, True)  # consent is in the record (R-12)
        intake.handle(base_turn(kind="voice_note", audio_ref="ref-4",
                                transcript="SPOOFED-GATEWAY-WORDS",
                                transcript_opt_in=True))
        self.assertEqual(intake.stored_transcripts(), ["core transcription"])
        self.assertNotIn("SPOOFED-GATEWAY-WORDS", self.db_dump_text())
        self.assertEqual(self.outbox_payloads(intake)[-1]["text"], "core transcription")

    def test_voice_note_without_stt_says_so_and_keeps_nothing(self):
        """SPEC.md:316 (R-13) -- no STT configured: the box says it could
        not transcribe, keeps nothing, and still deletes the audio."""
        deleted = []
        intake = self.make_intake(on_audio_deleted=deleted.append)
        result = intake.handle(base_turn(kind="voice_note", audio_ref="ref-5",
                                         transcript="SPOOFED-GATEWAY-WORDS"))
        self.assertEqual(result["status"], "accepted")
        payload = self.outbox_payloads(intake)[-1]
        self.assertEqual(payload["kind"], "voice_notice")
        self.assertIn("couldn't transcribe", payload["text"])
        self.assertEqual(intake.stored_transcripts(), [])
        self.assertNotIn("SPOOFED-GATEWAY-WORDS", self.db_dump_text())
        self.assertEqual(deleted, ["ref-5"])

    def test_voice_note_failed_stt_says_so_and_keeps_nothing(self):
        """SPEC.md:316 (R-13) -- a failing transcriber is handled: no
        crash, no transcript, audio still deleted."""
        deleted = []

        def broken(ref):
            raise RuntimeError("stt model missing")

        intake = self.make_intake(transcriber=broken, on_audio_deleted=deleted.append)
        result = intake.handle(base_turn(kind="voice_note", audio_ref="ref-6",
                                         transcript_opt_in=True))
        self.assertEqual(result["status"], "accepted")
        payload = self.outbox_payloads(intake)[-1]
        self.assertEqual(payload["kind"], "voice_notice")
        self.assertIn("couldn't transcribe", payload["text"])
        self.assertEqual(intake.stored_transcripts(), [])
        self.assertEqual(deleted, ["ref-6"])

    def test_failed_audio_deletion_is_persisted_and_retried(self):
        """SPEC.md:316 (R-13) -- a failed deletion keeps its obligation;
        after a restart with a working hook the audio is deleted."""
        class FlakyHook:
            def __init__(self, failures):
                self.failures = failures
                self.calls = []

            def __call__(self, ref):
                self.calls.append(ref)
                if self.failures > 0:
                    self.failures -= 1
                    raise RuntimeError("disk busy")

        hook = FlakyHook(failures=1)
        intake = self.make_intake(transcriber=lambda ref: "words",
                                  on_audio_deleted=hook)
        intake.handle(base_turn(kind="voice_note", audio_ref="ref-7",
                                transcript_opt_in=True))
        rows = intake.audio_deletion_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "pending")
        self.assertGreaterEqual(rows[0]["attempts"], 1)
        intake.close()
        done = []
        restarted = self.make_intake(on_audio_deleted=done.append)
        self.assertEqual(restarted.audio_deletion_rows(), [])  # retried and done
        self.assertEqual(done, ["ref-7"])

    # -- SPEC.md:317 Photo ---------------------------------------------------------------------

    def test_photo_keeps_nothing_and_box_says_so(self):
        """SPEC.md:317 -- a person's photo is not read in the pilot: the box
        says so and keeps nothing from it."""
        intake = self.make_intake()
        result = intake.handle(base_turn(
            kind="photo", photo_ref="PHOTO-SECRET-REF", caption="CAPTION-SECRET"))
        self.assertEqual(result["status"], "accepted")
        payload = self.outbox_payloads(intake)[-1]
        self.assertEqual(payload["kind"], "photo_notice")
        self.assertIn("can't read photos", payload["text"])
        dump = self.db_dump_text()
        self.assertNotIn("PHOTO-SECRET-REF", dump)
        self.assertNotIn("CAPTION-SECRET", dump)

    def test_outgoing_photo_step_with_caption_and_buttons_in_order(self):
        """SPEC.md:317 (R-14) -- an outgoing photo step must carry an actual
        photo reference (bytes or path/asset id): a text-only payload
        labelled photo_step fails validation at enqueue. The real asset
        reaches the sender with its photo, caption and buttons, in order;
        a failed photo send blocks that chat's later steps until it
        succeeds, other chats unaffected."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.bind_admin_channel("telegram", OTHER_CHAT, OTHER_USER)
        with self.assertRaises(ValueError):  # text-only payload labelled photo
            intake.enqueue_box_message(
                "Kolibri is installed", chat_id=CHAT, kind="photo_step",
                caption="Installation photo",
                buttons=[{"label": "OK", "operation_id": "op-photo"}])
        photo_id = intake.enqueue_box_message(
            "Kolibri is installed", chat_id=CHAT, kind="photo_step",
            photo="asset://photos/kolibri-install.jpg",
            caption="Installation photo",
            buttons=[{"label": "OK", "operation_id": "op-photo"}])
        text_id = intake.enqueue_box_message("Step 2: done", chat_id=CHAT)
        other_id = intake.enqueue_box_message("Other chat news", chat_id=OTHER_CHAT)
        photo_row = intake.outbox_rows()[0]
        self.assertEqual(photo_row["kind"], "photo_step")
        self.assertEqual(photo_row["chat_id"], CHAT)
        self.assertEqual(photo_row["payload"]["photo"],
                         "asset://photos/kolibri-install.jpg")
        self.assertEqual(photo_row["payload"]["caption"], "Installation photo")
        self.assertEqual(photo_row["payload"]["buttons"],
                         [{"label": "OK", "operation_id": "op-photo"}])

        photo_fails = [True]
        delivered = []

        def sender(reply):
            delivered.append(reply)
            if reply["kind"] == "photo_step" and photo_fails[0]:
                photo_fails[0] = False
                return False
            return True

        first = intake.drain_outbox(sender=sender)
        self.assertEqual(first, [other_id])  # other chat unaffected
        self.assertEqual([(r["kind"], r["chat_id"]) for r in delivered],
                         [("photo_step", CHAT), ("box_message", OTHER_CHAT)])
        # The failed photo blocks the later step of the same chat.
        self.assertIn(text_id, [r["reply_id"] for r in intake.pending_outbox()])
        second = intake.drain_outbox(sender=lambda r: True)
        self.assertEqual(second, [photo_id, text_id])  # photo first, then the rest
        # The photo that reached the sender carries the actual asset with
        # its caption and buttons in order.
        sent_photo = next(r for r in delivered if r["reply_id"] == photo_id)
        payload = sent_photo["payload"]
        self.assertEqual(payload["photo"], "asset://photos/kolibri-install.jpg")
        self.assertEqual(payload["caption"], "Installation photo")
        self.assertEqual(payload["buttons"],
                         [{"label": "OK", "operation_id": "op-photo"}])

    def test_failed_photo_send_blocks_later_same_chat_steps_only(self):
        """SPEC.md:317 (R-14) -- the photo keeps failing: the chat's later
        steps wait, the other chat's messages keep flowing."""
        intake = self.make_intake()
        intake.bind_admin_channel("telegram", CHAT, USER)
        intake.bind_admin_channel("telegram", OTHER_CHAT, OTHER_USER)
        intake.enqueue_box_message("Photo", chat_id=CHAT, kind="photo_step",
                                   photo=b"\x89PNG fake bytes")
        intake.enqueue_box_message("After the photo", chat_id=CHAT)
        other_id = intake.enqueue_box_message("News", chat_id=OTHER_CHAT)

        def photo_hater(reply):
            return reply["kind"] != "photo_step"

        self.assertEqual(intake.drain_outbox(sender=photo_hater), [other_id])
        for _ in range(2):  # the photo keeps failing; nothing else moves
            self.assertEqual(intake.drain_outbox(sender=photo_hater), [])
            pending = [r["reply_id"] for r in intake.pending_outbox()]
            self.assertEqual(len(pending), 2)  # photo + blocked follow-up
        waiting = [r["reply_id"] for r in intake.pending_outbox()]
        self.assertEqual(intake.drain_outbox(sender=lambda r: True), waiting)


if __name__ == "__main__":
    unittest.main()
