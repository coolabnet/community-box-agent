"""Native Telegram long-poll adapter for the turn API (SPEC.md:299-317, ADR 0018).

The G1 fallback: if the pinned Hermes fails any turn-API case, Telegram
reaches the core through this adapter instead. It must pass the identical
gateway suite (contract/test_telegram_gateway.py) before it is used.

Mapping (one Telegram update -> one turn):

- event id   = "tg-<update_id>". Telegram gives every update a unique id.
- order key  = update_id. Update ids "increase sequentially" per bot
  (Bot API docs, Update object), so they only grow within a chat too. A
  button press has no message id of its own, so message ids can't be used.
- identity   = message.from.id / callback_query.from.id. A message with no
  ``from`` (anonymous admin, channel post) carries no user id and the core
  rejects it; the adapter never invents one.
- buttons    = callback_data "op:<operation_id>:<answer>". A press becomes a
  button turn carrying that operation id, so it can only answer its own
  challenge (SPEC.md:314).
- voice      = audio_ref "tg-file:<file_id>". The core's own STT gets the
  bytes through ``fetch_file``; the adapter never transcribes (SPEC.md:316).
- photo      = photo_ref only; the core says it can't read photos (SPEC.md:317).

Delivery: the offset is confirmed only after the core saved the turn, so a
crash re-delivers and the core's event-id dedupe drops the copy. Replies go
out from the core's outbox; the adapter keeps the reply ids it already sent
and never sends one twice (receiver-side dedupe, SPEC.md:303).

Stdlib only.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import time
import urllib.error
import urllib.request
import uuid

CALLBACK_PREFIX = "op:"
_ALLOWED_UPDATES = ["message", "callback_query"]


class BotAPIError(RuntimeError):
    pass


def callback_data(operation_id, answer="yes"):
    data = f"{CALLBACK_PREFIX}{operation_id}:{answer}"
    if len(data.encode("utf-8")) > 64:  # Bot API limit for callback_data
        raise ValueError("operation id too long for Telegram callback data")
    return data


def parse_callback_data(data):
    """'op:<operation_id>:<answer>' -> (operation_id, answer), else (None, None)."""
    if not isinstance(data, str) or not data.startswith(CALLBACK_PREFIX):
        return None, None
    operation_id, sep, answer = data[len(CALLBACK_PREFIX):].rpartition(":")
    if not sep or not operation_id:
        return None, None
    return operation_id, answer


class NativeTelegramAdapter:
    def __init__(self, intake, *, base_url, token, gateway_id, state_path,
                 file_base_url=None, photo_resolver=None, http_timeout=15.0):
        self.intake = intake
        self.gateway_id = gateway_id
        self._api = f"{base_url.rstrip('/')}{token}/"
        root = base_url.rstrip("/")
        root = root[:-len("/bot")] if root.endswith("/bot") else root
        self._files = f"{(file_base_url or root + '/file/bot').rstrip('/')}{token}/"
        self._photo_resolver = photo_resolver
        self._http_timeout = http_timeout
        self._db = sqlite3.connect(state_path, check_same_thread=False)
        self._db.executescript(
            "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;"
            "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS sent_replies (reply_id TEXT PRIMARY KEY,"
            " message_id INTEGER, sent_at REAL NOT NULL);")
        row = self._db.execute("SELECT v FROM kv WHERE k = 'offset'").fetchone()
        self.offset = int(row[0]) if row else 0

    def close(self):
        self._db.close()

    # -- Bot API -----------------------------------------------------------

    def _call(self, method, params=None, timeout=None, files=None):
        url = self._api + method
        if files:
            body, ctype = _multipart(params or {}, files)
        else:
            body, ctype = json.dumps(params or {}).encode("utf-8"), "application/json"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self._http_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise BotAPIError(f"{method}: {exc}") from exc
        if not data.get("ok"):
            raise BotAPIError(f"{method}: {data.get('description')}")
        return data["result"]

    def fetch_file(self, file_id):
        info = self._call("getFile", {"file_id": file_id})
        with urllib.request.urlopen(self._files + info["file_path"],
                                    timeout=self._http_timeout) as resp:
            return resp.read()

    # -- inbound -----------------------------------------------------------

    def update_to_turn(self, update):
        """Map one Bot API update to a turn, or None for an update that is
        not a turn (an edit, a join, ...)."""
        update_id = int(update["update_id"])
        turn = {"api_version": 1, "gateway_id": self.gateway_id, "platform": "telegram",
                "event_id": f"tg-{update_id}", "order_key": update_id}
        if "callback_query" in update:
            cbq = update["callback_query"]
            message = cbq.get("message") or {}
            turn["chat_id"] = str((message.get("chat") or {}).get("id", ""))
            _set_user(turn, cbq.get("from"))
            operation_id, answer = parse_callback_data(cbq.get("data"))
            turn["kind"] = "button_press"
            if operation_id is not None:
                turn["operation_id"] = operation_id
                turn["text"] = answer
            else:
                turn["text"] = str(cbq.get("data") or "")
            return turn
        message = update.get("message")
        if not message:
            return None
        turn["chat_id"] = str(message["chat"]["id"])
        _set_user(turn, message.get("from"))
        reply_to = message.get("reply_to_message")
        if reply_to:
            turn["reply_to"] = str(reply_to.get("message_id"))
        if "voice" in message or "audio" in message:
            media = message.get("voice") or message.get("audio")
            turn.update(kind="voice_note", audio_ref=f"tg-file:{media['file_id']}")
        elif "photo" in message:
            turn.update(kind="photo", photo_ref=f"tg-file:{message['photo'][-1]['file_id']}")
            if message.get("caption"):
                turn["caption"] = message["caption"]
        elif "text" in message:
            turn.update(kind="text", text=message["text"])
        else:
            turn.update(kind="unsupported", text="")
        return turn

    def poll_once(self, timeout=0):
        """One getUpdates round. Each update is saved by the core before the
        offset moves past it. Returns the core's results, in order."""
        updates = self._call("getUpdates", {"offset": self.offset, "timeout": int(timeout),
                                            "allowed_updates": _ALLOWED_UPDATES},
                             timeout=timeout + self._http_timeout)
        results = []
        for update in updates:
            cbq = update.get("callback_query")
            if cbq:  # stop the button spinner; best effort, never blocks the turn
                try:
                    self._call("answerCallbackQuery", {"callback_query_id": cbq["id"]})
                except BotAPIError:
                    pass
            turn = self.update_to_turn(update)
            if turn is not None:
                results.append(self.intake.handle(turn))
            self._save_offset(int(update["update_id"]) + 1)
        return results

    def _save_offset(self, offset):
        self.offset = max(self.offset, offset)
        with self._db:
            self._db.execute("INSERT INTO kv(k, v) VALUES ('offset', ?)"
                             " ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                             (str(self.offset),))

    # -- outbound ----------------------------------------------------------

    def drain(self):
        return self.intake.drain_outbox(sender=self.send_reply)

    def send_reply(self, reply):
        """Sender for the core's outbox. Returns True only when Telegram
        accepted the message, or when this reply id was already sent."""
        reply_id = reply["reply_id"]
        if self._db.execute("SELECT 1 FROM sent_replies WHERE reply_id = ?",
                            (reply_id,)).fetchone():
            return True  # already handled: drop the copy (SPEC.md:303)
        payload = reply.get("payload") or {}
        params = {"chat_id": reply["chat_id"]}
        buttons = payload.get("buttons")
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[
                {"text": str(b.get("label", "OK")),
                 "callback_data": callback_data(b["operation_id"], b.get("answer", "yes"))}
                for b in buttons]]}
        try:
            if payload.get("photo") is not None or payload.get("photo_b64"):
                caption = "\n".join(x for x in (payload.get("text"), payload.get("caption")) if x)
                if caption:
                    params["caption"] = caption
                result = self._send_photo(params, payload)
            else:
                params["text"] = str(payload.get("text") or "")
                result = self._call("sendMessage", params)
        except BotAPIError:
            return False
        with self._db:
            self._db.execute("INSERT OR IGNORE INTO sent_replies(reply_id, message_id, sent_at)"
                             " VALUES (?, ?, ?)", (reply_id, result.get("message_id"), time.time()))
        return True

    def _send_photo(self, params, payload):
        if payload.get("photo_b64"):
            content = base64.b64decode(payload["photo_b64"])
        elif self._photo_resolver is not None:
            content = self._photo_resolver(payload["photo"])
        else:
            content = None
        if content is None:  # a Telegram file id or a URL
            return self._call("sendPhoto", dict(params, photo=payload["photo"]))
        fields = {k: json.dumps(v) if isinstance(v, (dict, list)) else str(v)
                  for k, v in params.items()}
        return self._call("sendPhoto", fields, files={"photo": ("photo.jpg", content)})

    # -- loop --------------------------------------------------------------

    def run_forever(self, poll_timeout=25, stop=lambda: False):
        while not stop():
            try:
                self.poll_once(timeout=poll_timeout)
            except BotAPIError:
                time.sleep(2)
            self.drain()


def _set_user(turn, sender):
    if isinstance(sender, dict) and sender.get("id") is not None and not sender.get("is_bot"):
        turn["user_id"] = str(sender["id"])


def _multipart(fields, files):
    boundary = uuid.uuid4().hex
    out = []
    for name, value in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                   f'\r\n\r\n{value}\r\n'.encode("utf-8"))
    for name, (filename, content) in files.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}";'
                   f' filename="{filename}"\r\nContent-Type: application/octet-stream'
                   f'\r\n\r\n'.encode("utf-8") + content + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(out), f"multipart/form-data; boundary={boundary}"
