"""Native Telegram adapter: failure paths the contract suite doesn't cover.

Runs against the fake Bot API (stdlib only):
    python3 -m unittest tests.test_native_telegram_adapter -v
"""

import os
import shutil
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from adapters.telegram.fake_bot_api import TINY_JPEG, FakeBotAPI  # noqa: E402
from adapters.telegram.native_adapter import (  # noqa: E402
    EPOCH_SHIFT, IDLE_EPOCH_SECONDS, MAX_UPDATE_ATTEMPTS, NativeTelegramAdapter)
from core.turn_intake import TurnIntake  # noqa: E402

USER, CHAT = 42, 1001


class Clock:
    def __init__(self):
        self.now = 1_700_000_000.0

    def __call__(self):
        return self.now


class NativeAdapterFailurePaths(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="native-tg-")
        self.api = FakeBotAPI().start()
        self.clock = Clock()
        self.turns = []
        self.crash = 0
        self.intake = TurnIntake(os.path.join(self.dir, "core.sqlite3"), self.clock,
                                 handler=self._handler, enrolled_user_ids={str(USER)},
                                 allowed_gateways={"gw"})
        self.adapter = self._adapter()

    def _adapter(self, **kwargs):
        return NativeTelegramAdapter(
            self.intake, base_url=self.api.base_url, token=self.api.token, gateway_id="gw",
            state_path=os.path.join(self.dir, "adapter.sqlite3"), http_timeout=5.0,
            clock=self.clock, **kwargs)

    def _handler(self, turn, ctx):
        if self.crash:
            self.crash -= 1
            raise KeyError("handler bug")
        self.turns.append(turn)
        return [{"text": "ok:" + str(turn.get("text"))}]

    def tearDown(self):
        self.adapter.close()
        self.intake.close()
        self.api.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_update_ids_restart_lower_after_an_idle_week(self):
        """After a week with no updates Telegram restarts update ids at
        random; the adapter starts a new epoch so new turns still run."""
        self.api.push(self.api.text_update(CHAT, USER, "before"), update_id=700000)
        self.adapter.poll_once()
        self.adapter.poll_once()  # the next long poll confirms it, as live
        self.clock.now += IDLE_EPOCH_SECONDS + 60
        self.api.push(self.api.text_update(CHAT, USER, "after"), update_id=1234)
        results = self.adapter.poll_once()
        self.assertEqual([r["status"] for r in results], ["accepted"])
        self.assertEqual([t["text"] for t in self.turns], ["before", "after"])
        self.assertEqual(self.turns[-1]["order_key"], EPOCH_SHIFT + 1234)
        self.assertEqual(self.turns[-1]["event_id"], "tg-1234")
        # The epoch survives a restart.
        self.adapter.close()
        self.adapter = self._adapter()
        self.assertEqual((self.adapter.epoch, self.adapter.offset), (1, 1235))

    def test_no_new_epoch_while_updates_keep_coming(self):
        self.api.push(self.api.text_update(CHAT, USER, "a"))
        self.adapter.poll_once()
        self.clock.now += IDLE_EPOCH_SECONDS - 60
        self.api.push(self.api.text_update(CHAT, USER, "b"))
        self.adapter.poll_once()
        self.assertEqual(self.adapter.epoch, 0)

    def test_poison_update_is_skipped_after_max_attempts(self):
        """An update that crashes the core every time is recorded and
        skipped, so later updates from every chat still run."""
        self.crash = MAX_UPDATE_ATTEMPTS
        self.api.push(self.api.text_update(CHAT, USER, "poison"))
        self.api.push(self.api.text_update(CHAT, USER, "next"))
        for _ in range(MAX_UPDATE_ATTEMPTS - 1):
            with self.assertRaises(KeyError):
                self.adapter.poll_once()
        self.adapter.poll_once()  # third failure: skipped, "next" runs
        self.assertEqual([t["text"] for t in self.turns], ["next"])
        poison = self.adapter.poison_updates()
        self.assertEqual(len(poison), 1)
        self.assertIn("handler bug", poison[0]["error"])

    def test_permanent_send_error_is_dropped_and_unblocks_the_chat(self):
        """A reply Telegram refuses for good doesn't block later steps."""
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        bad = self.intake.enqueue_box_message("", chat_id=str(CHAT))  # empty text: 400
        good = self.intake.enqueue_box_message("Step 2", chat_id=str(CHAT))
        self.assertEqual(self.adapter.drain(), [bad, good])
        self.assertEqual(self.api.sent_texts(CHAT), ["Step 2"])
        self.assertEqual([d["reply_id"] for d in self.adapter.dropped_replies()], [bad])

    def test_transient_error_still_retries(self):
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        rid = self.intake.enqueue_box_message("hi", chat_id=str(CHAT))
        self.api.fail_next("sendMessage")  # HTTP 500
        self.assertEqual(self.adapter.drain(), [])
        self.assertEqual(self.adapter.drain(), [rid])
        self.assertEqual(self.adapter.dropped_replies(), [])

    def test_buttons_with_no_text_still_send(self):
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        self.intake.enqueue_box_message("", chat_id=str(CHAT),
                                        buttons=[{"label": "Yes", "operation_id": "op-1"}])
        self.adapter.drain()
        self.assertEqual(len(self.api.sent), 1)
        self.assertEqual(self.api.sent[0]["reply_markup"]["inline_keyboard"][0][0]["text"], "Yes")

    def test_long_text_is_split_buttons_on_the_last_part(self):
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        self.intake.enqueue_box_message("x" * 5000, chat_id=str(CHAT),
                                        buttons=[{"label": "OK", "operation_id": "op-1"}])
        self.adapter.drain()
        self.assertEqual([len(m["text"]) for m in self.api.sent], [4096, 904])
        self.assertIsNone(self.api.sent[0]["reply_markup"])
        self.assertIsNotNone(self.api.sent[1]["reply_markup"])

    def test_local_asset_photo_is_uploaded(self):
        assets = os.path.join(self.dir, "assets")
        os.makedirs(assets)
        with open(os.path.join(assets, "step1.jpg"), "wb") as fh:
            fh.write(TINY_JPEG)
        self.adapter.close()
        self.adapter = self._adapter(assets_root=assets)
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        self.intake.enqueue_box_message("Plug it in", chat_id=str(CHAT), kind="photo_step",
                                        photo="asset://step1.jpg")
        self.intake.enqueue_box_message("Step 2", chat_id=str(CHAT))
        self.adapter.drain()
        self.assertEqual([m["method"] for m in self.api.sent], ["sendPhoto", "sendMessage"])
        self.assertTrue(self.api.sent[0]["photo"].startswith("<upload"))

    def test_missing_asset_is_dropped_not_stuck(self):
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        self.intake.enqueue_box_message("Plug it in", chat_id=str(CHAT), kind="photo_step",
                                        photo="/nonexistent/step1.jpg")
        self.intake.enqueue_box_message("Step 2", chat_id=str(CHAT))
        self.adapter.drain()
        self.assertEqual(self.api.sent_texts(CHAT), ["Step 2"])
        self.assertEqual(len(self.adapter.dropped_replies()), 1)

    def test_asset_path_cannot_escape_the_assets_root(self):
        self.adapter.close()
        self.adapter = self._adapter(assets_root=self.dir)
        self.intake.bind_admin_channel("telegram", str(CHAT), str(USER))
        self.intake.enqueue_box_message("x", chat_id=str(CHAT), kind="photo_step",
                                        photo="asset://../../etc/passwd")
        self.adapter.drain()
        self.assertEqual(self.api.sent, [])
        self.assertIn("outside", self.adapter.dropped_replies()[0]["reason"])


if __name__ == "__main__":
    unittest.main()
