"""Native Telegram long-poll adapter for the turn API (SPEC.md:299-317, ADR 0018).

The G1 fallback: if the pinned Hermes fails any turn-API case, Telegram
reaches the core through this adapter instead. It must pass the identical
gateway suite (contract/test_telegram_gateway.py) before it is used.

Mapping (one Telegram update -> one turn):

- event id   = "tg-<update_id>", the same in every epoch (see below).
- order key  = epoch * 2**40 + update_id. Update ids "increase sequentially"
  per bot, so they only grow within a chat too; a button press has no
  message id of its own, so message ids can't be used. But after a week with
  no updates Telegram picks the next id at random (Bot API docs, Update
  object), so it can be LOWER than the stored offset. Before polling after
  such a gap the adapter drops its offset and starts a new epoch, which
  keeps the order key growing.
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
crash re-delivers and the core's event-id dedupe drops the copy. An update
that crashes the core MAX_UPDATE_ATTEMPTS times in a row is recorded in
``poison_updates`` and skipped, so one bad update can't stop every chat.
Replies go out from the core's outbox; the adapter keeps the reply ids it
already sent and never sends one twice (receiver-side dedupe, SPEC.md:303).
A reply Telegram rejects for good (a 4xx other than 429, or one the adapter
can't build) is recorded as dropped instead of blocking its chat forever.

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
EPOCH_SHIFT = 2 ** 40
# Telegram restarts update ids at random after a week with no updates;
# start a new epoch a little before that, measured on the adapter's clock.
IDLE_EPOCH_SECONDS = 6 * 24 * 60 * 60
MAX_UPDATE_ATTEMPTS = 3
SENT_REPLY_RETENTION = 8 * 24 * 60 * 60  # longer than the core's 7-day window
TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024


class BotAPIError(RuntimeError):
    def __init__(self, message, error_code=None):
        super().__init__(message)
        self.error_code = error_code

    @property
    def permanent(self):
        """A 4xx other than 429 (flood wait) will fail the same way again."""
        return self.error_code is not None and 400 <= self.error_code < 500 \
            and self.error_code != 429


class PermanentSendError(ValueError):
    """The reply can't be built into a Bot API request."""


def assets_resolver(assets_root):
    """Default photo resolver: "asset://<rel>" under ``assets_root`` and
    absolute local paths are read from disk; anything else (a Telegram
    file id, an http(s) URL) is passed through as is."""
    import os

    def resolve(ref):
        ref = str(ref)
        if ref.startswith("asset://"):
            if not assets_root:
                raise PermanentSendError(f"no assets root for {ref!r}")
            root = os.path.realpath(assets_root)
            path = os.path.realpath(os.path.join(root, ref[len("asset://"):]))
            if not path.startswith(root + os.sep):
                raise PermanentSendError(f"asset outside the assets root: {ref!r}")
        elif ref.startswith("/"):
            path = ref
        else:
            return None
        try:
            with open(path, "rb") as fh:
                return fh.read()
        except OSError as exc:
            raise PermanentSendError(f"photo not readable: {ref!r}: {exc}") from exc
    return resolve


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
                 file_base_url=None, photo_resolver=None, assets_root=None,
                 http_timeout=15.0, clock=time.time):
        self.intake = intake
        self.gateway_id = gateway_id
        self._api = f"{base_url.rstrip('/')}{token}/"
        root = base_url.rstrip("/")
        root = root[:-len("/bot")] if root.endswith("/bot") else root
        self._files = f"{(file_base_url or root + '/file/bot').rstrip('/')}{token}/"
        self._photo_resolver = photo_resolver or assets_resolver(assets_root)
        self._http_timeout = http_timeout
        self._clock = clock
        self._db = sqlite3.connect(state_path, check_same_thread=False)
        self._db.executescript(
            "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;"
            "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS sent_replies (reply_id TEXT PRIMARY KEY,"
            " message_id INTEGER, sent_at REAL NOT NULL, dropped TEXT);"
            "CREATE TABLE IF NOT EXISTS poison_updates (update_id INTEGER, epoch INTEGER,"
            " error TEXT, skipped_at REAL NOT NULL);")
        self.offset = int(self._kv("offset", 0))
        self.epoch = int(self._kv("epoch", 0))

    def _kv(self, key, default):
        row = self._db.execute("SELECT v FROM kv WHERE k = ?", (key,)).fetchone()
        return row[0] if row else default

    def _set_kv(self, **values):
        with self._db:
            for key, value in values.items():
                self._db.execute("INSERT INTO kv(k, v) VALUES (?, ?)"
                                 " ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                                 (key, str(value)))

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
        except urllib.error.HTTPError as exc:
            try:
                data = json.loads(exc.read().decode("utf-8"))
            except (ValueError, OSError):
                data = {}
            raise BotAPIError(f"{method}: HTTP {exc.code} {data.get('description', '')}",
                              data.get("error_code") or exc.code) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise BotAPIError(f"{method}: {exc}") from exc
        if not data.get("ok"):
            raise BotAPIError(f"{method}: {data.get('description')}", data.get("error_code"))
        return data["result"]

    def fetch_file(self, file_id):
        info = self._call("getFile", {"file_id": file_id})
        try:
            with urllib.request.urlopen(self._files + info["file_path"],
                                        timeout=self._http_timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, OSError) as exc:
            raise BotAPIError(f"file download: {exc}",
                              getattr(exc, "code", None)) from exc

    # -- inbound -----------------------------------------------------------

    def update_to_turn(self, update):
        """Map one Bot API update to a turn, or None for an update that is
        not a turn (an edit, a join, ...)."""
        update_id = int(update["update_id"])
        turn = {"api_version": 1, "gateway_id": self.gateway_id, "platform": "telegram",
                "event_id": f"tg-{update_id}",
                "order_key": self.epoch * EPOCH_SHIFT + update_id}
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
        self._maybe_new_epoch()
        updates = self._call("getUpdates", {"offset": self.offset, "timeout": int(timeout),
                                            "allowed_updates": _ALLOWED_UPDATES},
                             timeout=timeout + self._http_timeout)
        results = []
        for update in updates:
            update_id = int(update["update_id"])
            cbq = update.get("callback_query")
            if cbq:  # stop the button spinner; best effort, never blocks the turn
                try:
                    self._call("answerCallbackQuery", {"callback_query_id": cbq["id"]})
                except BotAPIError:
                    pass
            try:
                turn = self.update_to_turn(update)
                if turn is not None:
                    results.append(self.intake.handle(turn))
            except Exception as exc:
                if not self._count_failure(update_id, exc):
                    raise  # not saved: the update comes back on the next poll
            self._save_offset(update_id + 1)
        return results

    def _maybe_new_epoch(self):
        last = float(self._kv("last_update_at", 0) or 0)
        if self.offset and last and self._clock() - last >= IDLE_EPOCH_SECONDS:
            # No probe with the old offset: that would confirm (and so
            # discard) any new, lower ids. An old update fetched again keeps
            # its event id, and the core still holds that id (7 days > the
            # 6-day threshold), so it is dropped as a duplicate. Telegram
            # keeps unconfirmed updates for only 24 hours, so after 6 idle
            # days none can be waiting.
            self.epoch += 1
            self.offset = 0
            self._set_kv(epoch=self.epoch, offset=0)

    def _count_failure(self, update_id, exc):
        """Count a crash on this update. True once it has failed
        MAX_UPDATE_ATTEMPTS times: it is recorded and skipped."""
        key = f"fail:{self.epoch}:{update_id}"
        count = int(self._kv(key, 0)) + 1
        self._set_kv(**{key: count})
        if count < MAX_UPDATE_ATTEMPTS:
            return False
        with self._db:
            self._db.execute("INSERT INTO poison_updates(update_id, epoch, error, skipped_at)"
                             " VALUES (?, ?, ?, ?)",
                             (update_id, self.epoch, f"{type(exc).__name__}: {exc}"[:500],
                              self._clock()))
            self._db.execute("DELETE FROM kv WHERE k = ?", (key,))
        return True

    def poison_updates(self):
        return [dict(zip(("update_id", "epoch", "error"), r)) for r in self._db.execute(
            "SELECT update_id, epoch, error FROM poison_updates ORDER BY rowid")]

    def _save_offset(self, offset):
        self.offset = max(self.offset, offset)
        self._set_kv(offset=self.offset, last_update_at=self._clock())

    # -- outbound ----------------------------------------------------------

    def drain(self):
        with self._db:
            self._db.execute("DELETE FROM sent_replies WHERE sent_at < ?",
                             (self._clock() - SENT_REPLY_RETENTION,))
        return self.intake.drain_outbox(sender=self.send_reply)

    def dropped_replies(self):
        return [dict(zip(("reply_id", "reason"), r)) for r in self._db.execute(
            "SELECT reply_id, dropped FROM sent_replies WHERE dropped IS NOT NULL"
            " ORDER BY rowid")]

    def _record(self, reply_id, message_id=None, dropped=None):
        with self._db:
            self._db.execute("INSERT OR IGNORE INTO sent_replies(reply_id, message_id,"
                             " sent_at, dropped) VALUES (?, ?, ?, ?)",
                             (reply_id, message_id, self._clock(), dropped))

    def send_reply(self, reply):
        """Sender for the core's outbox. Returns True when Telegram accepted
        the message, when this reply id was already handled, or when the
        reply failed for good (recorded in ``dropped_replies``, so one bad
        reply can't block its chat forever). False means try again later."""
        reply_id = reply["reply_id"]
        if self._db.execute("SELECT 1 FROM sent_replies WHERE reply_id = ?",
                            (reply_id,)).fetchone():
            return True  # already handled: drop the copy (SPEC.md:303)
        try:
            message_id = self._deliver(reply)
        except BotAPIError as exc:
            if not exc.permanent:
                return False
            self._record(reply_id, dropped=str(exc)[:500])
            return True
        except (PermanentSendError, KeyError, TypeError, ValueError) as exc:
            self._record(reply_id, dropped=f"{type(exc).__name__}: {exc}"[:500])
            return True
        self._record(reply_id, message_id=message_id)
        return True

    def _deliver(self, reply):
        payload = reply.get("payload") or {}
        params = {"chat_id": reply["chat_id"]}
        buttons = payload.get("buttons")
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[
                {"text": str(b.get("label") or "OK"),
                 "callback_data": callback_data(b["operation_id"], b.get("answer", "yes"))}
                for b in buttons]]}
        text = str(payload.get("text") or "")
        if payload.get("photo") is not None or payload.get("photo_b64"):
            caption = "\n".join(x for x in (payload.get("text"), payload.get("caption")) if x)
            if len(caption) <= CAPTION_LIMIT:
                if caption:
                    params["caption"] = caption
                return self._send_photo(params, payload).get("message_id")
            # Too long for a caption: the photo first, then the words with the buttons.
            self._send_photo({"chat_id": reply["chat_id"]}, payload)
            text = caption
        if not text.strip():
            if not buttons:
                raise PermanentSendError("empty reply")
            text = "…"  # Telegram refuses empty text; the buttons still need a message
        chunks = [text[i:i + TEXT_LIMIT] for i in range(0, len(text), TEXT_LIMIT)]
        message_id = None
        for index, chunk in enumerate(chunks):
            last = index == len(chunks) - 1
            part = dict(params, text=chunk) if last else {"chat_id": reply["chat_id"], "text": chunk}
            message_id = self._call("sendMessage", part).get("message_id")
        return message_id

    def _send_photo(self, params, payload):
        if payload.get("photo_b64"):
            content = base64.b64decode(payload["photo_b64"])
        else:
            content = self._photo_resolver(payload["photo"])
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
            except Exception:  # Bot API down, or a crash counted toward skipping
                time.sleep(2)
            try:
                self.drain()
            except Exception:
                time.sleep(2)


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
