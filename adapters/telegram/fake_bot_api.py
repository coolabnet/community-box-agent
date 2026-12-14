"""A fake Telegram Bot API server for the gateway conformance suite.

Stdlib only. It speaks enough of the Bot API (https://core.telegram.org/bots/api)
for a long-poll gateway: getMe, getUpdates (offset + long-poll timeout),
sendMessage, sendPhoto, sendChatAction, answerCallbackQuery, getFile and file
download, plus edit calls. Any other method is accepted and logged, so a
gateway that calls extra setup methods (setMyCommands, deleteWebhook, ...)
still starts.

The test side drives it in-process:

    api = FakeBotAPI(token="123:abc").start()
    api.push(api.text_update(chat_id=1001, user_id=42, text="hi"))
    ... run the gateway against api.base_url ...
    api.sent  # every accepted outgoing message, in order

Fault injection covers the delivery cases the turn-API contract cares about:
redelivering an update id (duplicate / replay), pushing updates out of order,
failing a send outright, and accepting a send but losing the response (the
"platform accepted, gateway never heard" window, SPEC.md:303).

Every value in an update is synthetic. Nothing here talks to Telegram.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

BOT_USER_ID = 900000001

# A valid 8x8 JPEG, so a gateway that decodes photos sees a real image.
TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAAIAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDHooorhPqD/9k=")


class _Fault:
    def __init__(self, method, mode, count):
        self.method = method
        self.mode = mode  # "fail" | "lose_response"
        self.count = count


class FakeBotAPI:
    def __init__(self, token="123456:TEST-TOKEN", host="127.0.0.1", port=0,
                 first_update_id=500000):
        self.token = token
        self._host = host
        self._port = port
        self._lock = threading.Condition()
        self._next_update_id = first_update_id
        self._queue = []  # pending updates (dicts), in delivery order
        self._confirmed_offset = 0
        self._bot_message_ids = {}  # chat_id -> last message id the bot used
        self._user_message_ids = {}  # chat_id -> last message id a user used
        self._faults = []
        self._files = {}  # file_id -> bytes
        self.calls = []  # (method, params) for every request, in order
        self.sent = []  # accepted outgoing messages, in order
        self.callback_answers = []
        self.file_downloads = []
        self._server = None
        self._thread = None

    # -- lifecycle --------------------------------------------------------

    def start(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # keep test output clean
                pass

            def do_GET(self):
                api._serve(self)

            def do_POST(self):
                api._serve(self)

        self._server = ThreadingHTTPServer((self._host, self._port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        name="fake-bot-api", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._server is not None:
            with self._lock:
                self._lock.notify_all()
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    @property
    def root_url(self):
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def base_url(self):
        """Bot API base, without the token: ``<root>/bot`` (python-telegram-bot style)."""
        return self.root_url + "/bot"

    @property
    def base_file_url(self):
        return self.root_url + "/file/bot"

    # -- update builders ----------------------------------------------------

    def _next_user_message_id(self, chat_id):
        mid = self._user_message_ids.get(chat_id, 0) + 1
        self._user_message_ids[chat_id] = mid
        return mid

    @staticmethod
    def _chat(chat_id):
        return {"id": int(chat_id), "type": "private", "first_name": "Tester"}

    @staticmethod
    def _user(user_id):
        return {"id": int(user_id), "is_bot": False, "first_name": "Tester",
                "language_code": "pt-br"}

    def _message(self, chat_id, user_id, **fields):
        msg = {"message_id": self._next_user_message_id(chat_id),
               "date": int(time.time()), "chat": self._chat(chat_id)}
        if user_id is not None:
            msg["from"] = self._user(user_id)
        msg.update(fields)
        return msg

    def text_update(self, chat_id, user_id, text):
        return {"message": self._message(chat_id, user_id, text=text)}

    def anonymous_update(self, chat_id, text):
        """A message with no ``from`` (an anonymous admin or channel post)."""
        msg = self._message(chat_id, None, text=text)
        msg["sender_chat"] = {"id": int(chat_id), "type": "channel", "title": "x"}
        return {"message": msg}

    def callback_update(self, chat_id, user_id, data, message_id=None):
        message_id = message_id or self._bot_message_ids.get(chat_id, 1)
        return {"callback_query": {
            "id": f"cbq-{chat_id}-{len(self.calls)}-{time.monotonic_ns()}",
            "from": self._user(user_id),
            "chat_instance": f"ci-{chat_id}",
            "data": data,
            "message": {"message_id": message_id, "date": int(time.time()),
                        "chat": self._chat(chat_id),
                        "from": {"id": BOT_USER_ID, "is_bot": True, "first_name": "Box"},
                        "text": "question"},
        }}

    def add_file(self, file_id, content):
        self._files[file_id] = bytes(content)
        return file_id

    def voice_update(self, chat_id, user_id, file_id, content=b"OggS-fake-audio"):
        self.add_file(file_id, content)
        return {"message": self._message(chat_id, user_id, voice={
            "file_id": file_id, "file_unique_id": "u-" + file_id,
            "duration": 2, "mime_type": "audio/ogg", "file_size": len(content)})}

    def photo_update(self, chat_id, user_id, file_id, caption=None,
                     content=TINY_JPEG):
        self.add_file(file_id, content)
        fields = {"photo": [{"file_id": file_id, "file_unique_id": "u-" + file_id,
                             "width": 90, "height": 90, "file_size": len(content)}]}
        if caption is not None:
            fields["caption"] = caption
        return {"message": self._message(chat_id, user_id, **fields)}

    # -- queue control --------------------------------------------------------

    def push(self, update, update_id=None, force=False):
        """Queue an update for delivery. Assigns the next update id unless one
        is given. ``force`` delivers it once even if the gateway's offset has
        already confirmed that id: a duplicate or replay as the gateway sees
        it (a lost offset, a platform glitch)."""
        with self._lock:
            if update_id is None:
                update_id = self._next_update_id
                self._next_update_id += 1
            item = dict(update)
            item["update_id"] = int(update_id)
            if force:
                item["_force"] = True
            self._queue.append(item)
            self._lock.notify_all()
            return item

    def redeliver(self, update):
        """Queue an exact copy of a delivered update (same update id)."""
        return self.push({k: v for k, v in update.items()
                          if k not in ("update_id", "_force")},
                         update_id=update["update_id"], force=True)

    def pending(self):
        with self._lock:
            return list(self._queue)

    def has_deliverable(self, offset):
        """True while getUpdates(offset) would still return something."""
        with self._lock:
            return any(u["update_id"] >= offset or u.get("_force") for u in self._queue)

    def fail_next(self, method, count=1):
        """The next ``count`` calls to ``method`` fail with HTTP 500 and do nothing."""
        with self._lock:
            self._faults.append(_Fault(method, "fail", count))

    def lose_next_response(self, method, count=1):
        """The next ``count`` calls to ``method`` take effect, but the caller
        gets a 502: the platform accepted, the gateway never heard."""
        with self._lock:
            self._faults.append(_Fault(method, "lose_response", count))

    def sent_texts(self, chat_id=None):
        return [m.get("text") if m["method"] == "sendMessage" else m.get("caption")
                for m in self.sent
                if chat_id is None or str(m["chat_id"]) == str(chat_id)]

    def wait_for(self, predicate, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.02)
        return predicate()

    # -- HTTP --------------------------------------------------------------------

    def _take_fault(self, method):
        with self._lock:
            for fault in self._faults:
                if fault.method == method and fault.count > 0:
                    fault.count -= 1
                    return fault.mode
        return None

    @staticmethod
    def _read_params(handler):
        parsed = urlparse(handler.path)
        params = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        ctype = handler.headers.get("Content-Type", "")
        if body and ctype.startswith("application/json"):
            params.update(json.loads(body.decode("utf-8")))
        elif body and ctype.startswith("application/x-www-form-urlencoded"):
            params.update({k: v[-1] for k, v in parse_qs(body.decode("utf-8")).items()})
        elif body and ctype.startswith("multipart/form-data"):
            params.update(_parse_multipart(body, ctype))
        for key in ("reply_markup", "allowed_updates", "entities", "caption_entities",
                    "link_preview_options", "reply_parameters"):
            value = params.get(key)
            if isinstance(value, str) and value[:1] in "[{":
                try:
                    params[key] = json.loads(value)
                except ValueError:
                    pass
        return unquote(parsed.path), params

    def _reply(self, handler, status, payload, raw=None):
        data = raw if raw is not None else json.dumps(payload).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json" if raw is None
                            else "application/octet-stream")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def _serve(self, handler):
        path, params = self._read_params(handler)
        file_prefix = f"/file/bot{self.token}/"
        if path.startswith(file_prefix):
            file_id = path[len(file_prefix):].split("/", 1)[-1]
            content = self._files.get(file_id)
            self.file_downloads.append(file_id)
            if content is None:
                return self._reply(handler, 404, {"ok": False, "error_code": 404,
                                                  "description": "Not Found"})
            return self._reply(handler, 200, None, raw=content)
        prefix = f"/bot{self.token}/"
        if not path.startswith(prefix):
            return self._reply(handler, 401, {"ok": False, "error_code": 401,
                                              "description": "Unauthorized"})
        method = path[len(prefix):]
        self.calls.append((method, params))
        fault = self._take_fault(method)
        if fault == "fail":
            return self._reply(handler, 500, {"ok": False, "error_code": 500,
                                              "description": "Internal Server Error"})
        result = self._dispatch(method, params)
        if fault == "lose_response":
            return self._reply(handler, 502, {"ok": False, "error_code": 502,
                                              "description": "Bad Gateway"})
        if isinstance(result, tuple):  # (status, error payload)
            return self._reply(handler, result[0], result[1])
        return self._reply(handler, 200, {"ok": True, "result": result})

    def _dispatch(self, method, params):
        if method == "getMe":
            return {"id": BOT_USER_ID, "is_bot": True, "first_name": "Box",
                    "username": "fake_box_bot", "can_join_groups": False,
                    "can_read_all_group_messages": False,
                    "supports_inline_queries": False}
        if method == "getUpdates":
            return self._get_updates(params)
        if method in ("sendMessage", "sendPhoto"):
            return self._send(method, params)
        if method == "answerCallbackQuery":
            self.callback_answers.append(params)
            return True
        if method == "getFile":
            file_id = params.get("file_id")
            if file_id not in self._files:
                return (400, {"ok": False, "error_code": 400,
                              "description": "Bad Request: invalid file_id"})
            return {"file_id": file_id, "file_unique_id": "u-" + file_id,
                    "file_size": len(self._files[file_id]),
                    "file_path": f"files/{file_id}"}
        if method in ("editMessageReplyMarkup", "editMessageText"):
            return True
        if method == "getWebhookInfo":
            return {"url": "", "has_custom_certificate": False, "pending_update_count": 0}
        if method in ("getMyCommands",):
            return []
        if method == "getChat":
            return self._chat(params.get("chat_id", 0))
        return True  # setMyCommands, deleteWebhook, sendChatAction, ...

    def _get_updates(self, params):
        offset = int(params.get("offset") or 0)
        limit = int(params.get("limit") or 100)
        timeout = float(params.get("timeout") or 0)
        deadline = time.monotonic() + min(timeout, 30.0)
        with self._lock:
            if offset:
                # Bot API: an offset confirms every update with a lower id.
                self._confirmed_offset = max(self._confirmed_offset, offset)
                self._queue = [u for u in self._queue
                               if u["update_id"] >= offset or u.get("_force")]
            while True:
                ready = [u for u in self._queue
                         if u["update_id"] >= offset or u.get("_force")][:limit]
                if ready or self._server is None:
                    forced = [u for u in ready if u.get("_force")]
                    self._queue = [u for u in self._queue
                                   if not any(u is f for f in forced)]
                    return [{k: v for k, v in u.items() if k != "_force"} for u in ready]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return []
                self._lock.wait(remaining)

    def _send(self, method, params):
        chat_id = params.get("chat_id")
        if chat_id is None:
            return (400, {"ok": False, "error_code": 400,
                          "description": "Bad Request: chat_id is empty"})
        key = int(chat_id)
        # The real Bot API's limits, so a gateway can't pass here and fail live.
        text, caption = params.get("text"), params.get("caption")
        if method == "sendMessage" and not str(text or "").strip():
            return (400, {"ok": False, "error_code": 400,
                          "description": "Bad Request: message text is empty"})
        if method == "sendMessage" and len(str(text)) > 4096:
            return (400, {"ok": False, "error_code": 400,
                          "description": "Bad Request: message is too long"})
        if caption is not None and len(str(caption)) > 1024:
            return (400, {"ok": False, "error_code": 400,
                          "description": "Bad Request: message caption is too long"})
        photo = params.get("photo")
        if method == "sendPhoto" and isinstance(photo, str) and not photo.startswith(
                ("<upload", "http://", "https://", "AgAC", "file-")):
            return (400, {"ok": False, "error_code": 400,
                          "description": "Bad Request: wrong remote file identifier specified"})
        with self._lock:
            mid = max(self._bot_message_ids.get(key, 0),
                      self._user_message_ids.get(key, 0)) + 1
            self._bot_message_ids[key] = mid
        record = {"method": method, "chat_id": key, "message_id": mid,
                  "text": params.get("text"), "caption": params.get("caption"),
                  "photo": params.get("photo"),
                  "reply_markup": params.get("reply_markup")}
        self.sent.append(record)
        message = {"message_id": mid, "date": int(time.time()), "chat": self._chat(key),
                   "from": {"id": BOT_USER_ID, "is_bot": True, "first_name": "Box"}}
        if method == "sendMessage":
            message["text"] = params.get("text") or ""
        else:
            message["photo"] = [{"file_id": "sent-photo", "file_unique_id": "sp",
                                 "width": 1, "height": 1}]
            if params.get("caption"):
                message["caption"] = params["caption"]
        return message


def _parse_multipart(body, ctype):
    """Minimal multipart/form-data parser: text fields as str, files as a
    short marker (the suite only checks that a photo was attached)."""
    boundary = None
    for part in ctype.split(";"):
        part = part.strip()
        if part.startswith("boundary="):
            boundary = part[len("boundary="):].strip('"')
    if not boundary:
        return {}
    fields = {}
    for chunk in body.split(b"--" + boundary.encode()):
        chunk = chunk.strip(b"\r\n")
        if not chunk or chunk == b"--":
            continue
        head, _, value = chunk.partition(b"\r\n\r\n")
        disposition = ""
        for line in head.decode("utf-8", "replace").split("\r\n"):
            if line.lower().startswith("content-disposition"):
                disposition = line
        name = None
        is_file = "filename=" in disposition
        for item in disposition.split(";"):
            item = item.strip()
            if item.startswith("name="):
                name = item[len("name="):].strip('"')
        if name is None:
            continue
        fields[name] = (f"<upload {len(value)} bytes>" if is_file
                        else value.decode("utf-8", "replace"))
    return fields
