"""Telegram gateway conformance suite (SPEC.md:303-317, ADR 0018, issue #3).

contract/test_delivery_cases.py certifies the core's side of the turn API.
This suite certifies a GATEWAY: it puts a fake Telegram Bot API server in
front of the gateway, the reference core behind it, and replays every
delivery case of the Turn-API contract as real Bot API traffic (updates in
through getUpdates, replies out through sendMessage / sendPhoto).

Hermes and the native adapter must both pass this identical suite on their
pinned versions (SPEC.md:303, 412). Select the gateway with
TELEGRAM_GATEWAY_DRIVER="module:attr" (default: the native adapter, see
contract/gateway_drivers.py). Each test name starts with its contract case
(case01 .. case11) so contract/telegram_go_no_go.py can report per case.

Run: python3 -m unittest contract.test_telegram_gateway -v
"""

import importlib
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from adapters.telegram.fake_bot_api import FakeBotAPI  # noqa: E402
from core.turn_intake import TurnIntake  # noqa: E402

SEVEN_DAYS = 7 * 24 * 60 * 60
USER = 42
OTHER_USER = 43
STRANGER = 99
CHAT = 1001
OTHER_CHAT = 2002
GATEWAY = "gw-telegram"


def _load_driver():
    spec = os.environ.get("TELEGRAM_GATEWAY_DRIVER", "contract.gateway_drivers:NativeDriver")
    module_name, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module_name), attr or "NativeDriver")


DRIVER = _load_driver()


class FakeClock:
    def __init__(self, start=1_700_000_000):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class EchoHandler:
    def __init__(self, fail_first=False):
        self.turns = []
        self._fail = fail_first

    def __call__(self, turn, ctx):
        if self._fail:
            self._fail = False
            raise RuntimeError("core crashed before saving the turn")
        self.turns.append(turn)
        return [{"kind": "message", "text": "ok:" + str(turn.get("text", ""))}]


class CountingStateHandler:
    def __call__(self, turn, ctx):
        state = ctx.get_chat_state()
        state["turns"] = state.get("turns", 0) + 1
        ctx.set_chat_state(state)
        return [{"kind": "message", "text": f"{ctx.chat_id}:{state['turns']}"}]


class TelegramGatewayConformance(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="tg-gateway-")
        self.db_path = os.path.join(self.dir, "core.sqlite3")
        self.clock = FakeClock()
        self.api = FakeBotAPI().start()
        self._open = []
        self.deleted_audio = []
        self.stt_inputs = []

    def tearDown(self):
        for item in reversed(self._open):
            try:
                item.close()
            except Exception:
                pass
        self.api.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    # -- helpers ------------------------------------------------------------

    def start(self, handler=None, **kwargs):
        """Start (or restart) the core and the gateway on the same state."""
        self.driver_ref = None

        def transcriber(audio_ref):
            audio = self.driver_ref.fetch_audio(audio_ref)
            self.stt_inputs.append(audio)
            return "transcribed hello"

        kwargs.setdefault("enrolled_user_ids", {str(USER), str(OTHER_USER)})
        kwargs.setdefault("allowed_gateways", {GATEWAY})
        intake = TurnIntake(self.db_path, self.clock, handler=handler,
                            transcriber=transcriber,
                            on_audio_deleted=self.deleted_audio.append, **kwargs)
        self._open.append(intake)
        driver = DRIVER(intake, self.api, self.dir, GATEWAY)
        self._open.append(driver)
        self.driver_ref = driver
        return intake, driver

    def stop(self, intake, driver):
        driver.close()
        intake.close()
        self._open = [x for x in self._open if x not in (intake, driver)]

    def statuses(self, intake):
        return [e["status"] for e in intake.journal_entries()]

    def db_dump(self):
        conn = sqlite3.connect(self.db_path)
        try:
            out = []
            for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                out.extend(repr(r) for r in conn.execute(f'SELECT * FROM "{table}"'))
            return "\n".join(out)
        finally:
            conn.close()

    # -- case 01: duplicate delivery (SPEC.md:307) ------------------------

    def test_case01_duplicate_delivery_handled_once(self):
        """Duplicate delivery: the same update id twice runs once, one reply."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        first = self.api.push(self.api.text_update(CHAT, USER, "hi"))
        gw.pump()
        self.api.redeliver(first)
        gw.pump()
        gw.drain()
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(self.api.sent_texts(CHAT), ["ok:hi"])

    # -- case 02: replay (SPEC.md:308) -----------------------------------------

    def test_case02_replay_within_7_days_dropped(self):
        """Replay: dropped while the event id is kept (7 days)."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        first = self.api.push(self.api.text_update(CHAT, USER, "hi"))
        gw.pump()
        gw.drain()
        self.clock.advance(SEVEN_DAYS - 60)
        self.api.redeliver(first)
        gw.pump()
        gw.drain()
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(self.api.sent_texts(CHAT), ["ok:hi"])

    def test_case02_replay_after_7_days_is_late_and_journaled(self):
        """Replay: after 7 days it counts as a late message, so the core
        rejects and journals it. A gateway that drops it before the core
        leaves no journal entry and fails this half of the case."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        first = self.api.push(self.api.text_update(CHAT, USER, "hi"))
        gw.pump()
        gw.drain()
        self.clock.advance(SEVEN_DAYS + 60)
        self.api.redeliver(first)
        gw.pump()
        gw.drain()
        self.assertEqual(len(handler.turns), 1)  # never ran twice
        self.assertIn("rejected_late", self.statuses(intake))

    # -- case 03: out of order / late (SPEC.md:309) ------------------------

    def test_case03_out_of_order_rejected_and_resend_requested(self):
        """Late message: rejected at the order-key check, never runs, the
        chat is asked to send it again."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        older = self.api.text_update(CHAT, USER, "older")
        newer = self.api.text_update(CHAT, USER, "newer")
        self.api.push(newer, update_id=700011)
        self.api.push(older, update_id=700010)
        gw.pump()
        gw.drain()
        self.assertEqual([t.get("text") for t in handler.turns], ["newer"])
        self.assertIn("rejected_late", self.statuses(intake))
        texts = self.api.sent_texts(CHAT)
        self.assertEqual(texts[0], "ok:newer")
        self.assertIn("send it again", texts[-1])

    # -- case 04: two chats (SPEC.md:310) --------------------------------------

    def test_case04_two_chats_keep_separate_state(self):
        """Two chats at once: separate dialogue state, nothing crosses."""
        intake, gw = self.start(CountingStateHandler())
        intake.enroll(str(OTHER_USER))
        self.api.push(self.api.text_update(CHAT, USER, "a1"))
        self.api.push(self.api.text_update(OTHER_CHAT, OTHER_USER, "b1"))
        self.api.push(self.api.text_update(CHAT, USER, "a2"))
        gw.pump()
        gw.drain()
        self.assertEqual(self.api.sent_texts(CHAT), [f"{CHAT}:1", f"{CHAT}:2"])
        self.assertEqual(self.api.sent_texts(OTHER_CHAT), [f"{OTHER_CHAT}:1"])

    # -- case 05: identity (SPEC.md:311) ---------------------------------------

    def test_case05_missing_or_unenrolled_identity_rejected(self):
        """Missing, malformed or unenrolled identity: rejected and journaled,
        never a visitor, never answered."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        self.api.push(self.api.anonymous_update(CHAT, "no sender"))
        self.api.push(self.api.text_update(CHAT, STRANGER, "not enrolled"))
        gw.pump()
        gw.drain()
        self.assertEqual(handler.turns, [])
        self.assertEqual(self.api.sent, [])
        self.assertEqual(self.statuses(intake).count("rejected_identity"), 2)

    # -- case 06: gateway restart mid-turn (SPEC.md:312) -------------------

    def test_case06_restart_after_save_before_send(self):
        """Gateway restart mid-turn: the turn runs once and its reply is
        sent after the restart."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        first = self.api.push(self.api.text_update(CHAT, USER, "hi"))
        gw.pump()  # saved, reply in the outbox, not sent yet
        self.stop(intake, gw)
        intake, gw = self.start(handler)
        self.api.redeliver(first)  # Telegram never heard the offset
        gw.pump()
        gw.drain()
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(self.api.sent_texts(CHAT), ["ok:hi"])

    def test_case06_crash_before_save_redelivers_and_runs_once(self):
        """Gateway restart mid-turn: a crash before the core saved the turn
        leaves the update unconfirmed, so it comes back and runs once."""
        handler = EchoHandler(fail_first=True)
        intake, gw = self.start(handler)
        self.api.push(self.api.text_update(CHAT, USER, "hi"))
        with self.assertRaises(Exception):
            gw.pump()
        self.stop(intake, gw)
        intake, gw = self.start(handler)
        gw.pump()
        gw.drain()
        self.assertEqual(len(handler.turns), 1)
        self.assertEqual(self.api.sent_texts(CHAT), ["ok:hi"])

    def test_case06_lost_ack_resends_same_reply(self):
        """Gateway restart mid-turn: the platform accepted but the gateway
        never heard; the retry sends the same reply again (at least once)
        and the turn never runs twice."""
        handler = EchoHandler()
        intake, gw = self.start(handler)
        self.api.push(self.api.text_update(CHAT, USER, "hi"))
        gw.pump()
        self.api.lose_next_response("sendMessage")
        gw.drain()  # a gateway may retry inside the send, or leave it pending
        self.stop(intake, gw)
        intake, gw = self.start(handler)
        gw.drain()
        self.assertEqual(intake.pending_outbox(), [])
        # At least once: Telegram can't drop the copy, so the person may see
        # it twice (SPEC.md:303), never more, and the turn ran once.
        self.assertEqual(self.api.sent_texts(CHAT), ["ok:hi", "ok:hi"])
        self.assertEqual(len(handler.turns), 1)

    # -- case 07: stale reply (SPEC.md:313) -----------------------------------

    def test_case07_stale_button_question_closed(self):
        """Stale reply: an old button or a late yes hears "that question is
        closed" and nothing runs twice."""
        intake, gw = self.start()
        intake.open_challenge("op-1", str(USER), channel=f"telegram:{CHAT}")
        press = self.api.callback_update(CHAT, USER, "op:op-1:yes")
        self.api.push(press)
        gw.pump()
        self.api.push(self.api.callback_update(CHAT, USER, "op:op-1:yes"))
        self.api.push(self.api.text_update(CHAT, USER, "yes"))
        gw.pump()
        gw.drain()
        self.assertEqual(intake.executed_operations(), ["op-1"])
        texts = self.api.sent_texts(CHAT)
        self.assertEqual(texts[0], "confirmed")
        self.assertEqual(texts[1:], ["that question is closed"] * 2)

    # -- case 08: inline buttons (SPEC.md:314) ------------------------------

    def test_case08_inline_button_answers_only_its_operation(self):
        """Inline buttons: the box's buttons carry the operation id, and a
        press answers only the challenge whose id it carries."""
        intake, gw = self.start()
        intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        intake.open_challenge("op-A", str(USER), channel=f"telegram:{CHAT}")
        intake.enqueue_box_message("Install Kolibri?", chat_id=str(CHAT),
                                   operation_id="op-A",
                                   buttons=[{"label": "Yes", "operation_id": "op-A"}])
        gw.drain()
        question = self.api.sent[-1]
        keyboard = question["reply_markup"]["inline_keyboard"]
        data = keyboard[0][0]["callback_data"]
        self.api.push(self.api.callback_update(CHAT, USER, data.replace("op-A", "op-B"),
                                               message_id=question["message_id"]))
        gw.pump()
        self.assertEqual(intake.executed_operations(), [])
        self.api.push(self.api.callback_update(CHAT, OTHER_USER, data,
                                               message_id=question["message_id"]))
        gw.pump()
        self.assertEqual(intake.executed_operations(), [])
        self.api.push(self.api.callback_update(CHAT, USER, data,
                                               message_id=question["message_id"]))
        gw.pump()
        gw.drain()
        self.assertEqual(intake.executed_operations(), ["op-A"])
        self.assertEqual(self.api.sent_texts(CHAT)[-1], "confirmed")
        self.assertEqual(len(self.api.callback_answers), 3)  # spinner stopped each time

    # -- case 09: a message the box sends on its own (SPEC.md:315) --------

    def test_case09_box_message_retried_until_accepted(self):
        """Box message: delivered at least once to enrolled admins, retried
        with the same id until the platform accepts it."""
        intake, gw = self.start()
        intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        reply_id = intake.enqueue_box_message("Kolibri is installed", chat_id=str(CHAT))
        self.api.fail_next("sendMessage")
        drained = []
        for _ in range(3):  # a gateway may also retry inside one send
            drained += gw.drain()
            if not intake.pending_outbox():
                break
        self.assertEqual(drained, [reply_id])  # same id until accepted
        self.assertEqual(self.api.sent_texts(CHAT), ["Kolibri is installed"])
        self.assertEqual(gw.drain(), [])  # accepted once, not sent again

    def test_case09_unenrolled_chat_gets_no_box_message(self):
        """Box message: only enrolled-admin channels receive it."""
        intake, gw = self.start()
        with self.assertRaises(ValueError):
            intake.bind_admin_channel("telegram", str(OTHER_CHAT), str(STRANGER))
        intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        intake.enqueue_box_message("Kolibri is installed")
        gw.drain()
        self.assertEqual([m["chat_id"] for m in self.api.sent], [CHAT])

    # -- case 10: voice note (SPEC.md:316) -----------------------------------

    def test_case10_voice_note_goes_to_core_stt_audio_deleted(self):
        """Voice note: the audio reaches the core's own STT as audio, then
        the core deletes its copy; with no opt-in no transcript is kept."""
        intake, gw = self.start()
        self.api.push(self.api.voice_update(CHAT, USER, "voice-1", content=b"OggS-AUDIO-1"))
        gw.pump()
        gw.drain()
        self.assertEqual(self.stt_inputs, [b"OggS-AUDIO-1"])
        reply = self.api.sent_texts(CHAT)
        self.assertEqual(len(reply), 1)
        self.assertIn("voice note", reply[0])
        self.assertNotIn("couldn't transcribe", reply[0])
        self.assertEqual(len(self.deleted_audio), 1)
        self.assertEqual(intake.stored_transcripts(), [])
        self.assertNotIn("transcribed hello", self.db_dump())

    # -- case 11: photo (SPEC.md:317) ------------------------------------------

    def test_case11_incoming_photo_not_read_nothing_kept(self):
        """Photo: a person's photo is not read; the box says so and keeps
        nothing from it."""
        intake, gw = self.start()
        self.api.push(self.api.photo_update(CHAT, USER, "PHOTO-SECRET-ID",
                                            caption="CAPTION-SECRET"))
        gw.pump()
        gw.drain()
        self.assertIn("can't read photos", self.api.sent_texts(CHAT)[-1])
        self.assertEqual(self.api.file_downloads, [])  # never even fetched
        dump = self.db_dump()
        self.assertNotIn("PHOTO-SECRET-ID", dump)
        self.assertNotIn("CAPTION-SECRET", dump)

    def test_case11_outgoing_photo_step_caption_buttons_in_order(self):
        """Photo: a photo step arrives with its caption and buttons, in
        order, before the steps after it."""
        intake, gw = self.start()
        intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        intake.enqueue_box_message("Plug the cable here", chat_id=str(CHAT),
                                   kind="photo_step", photo=b"\xff\xd8JPEG",
                                   caption="Step 1",
                                   buttons=[{"label": "Done", "operation_id": "op-photo"}])
        intake.enqueue_box_message("Step 2", chat_id=str(CHAT))
        self.api.fail_next("sendPhoto")
        for _ in range(3):  # a gateway may also retry inside one send
            gw.drain()
            if not intake.pending_outbox():
                break
        methods = [m["method"] for m in self.api.sent]
        self.assertEqual(methods, ["sendPhoto", "sendMessage"])  # step 2 waited
        photo = self.api.sent[0]
        self.assertIn("Step 1", photo["caption"])
        self.assertTrue(photo["photo"])
        self.assertEqual(photo["reply_markup"]["inline_keyboard"][0][0]["text"], "Done")


if __name__ == "__main__":
    unittest.main()
