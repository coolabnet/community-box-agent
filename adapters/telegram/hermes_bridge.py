"""Hermes bridge: runs the pinned Hermes Telegram adapter in front of the core.

This is the Hermes side of the go/no-go (SPEC.md:412, ADR 0018, issue #3).
It drives the REAL Telegram platform adapter from hermes-agent (pinned in
ci/hermes-pin.env) against the fake Bot API, and bridges what Hermes hands
out into turns for the reference core:

- inbound: Hermes' public message handler (``set_message_handler``) gets a
  ``MessageEvent``; the bridge maps it to a turn (event id from
  ``platform_update_id``, order key = that update id, identity from
  ``event.source``) and calls the core.
- outbound: the core's outbox is sent through Hermes' public ``send`` and
  ``send_image_file``.

The bridge uses only Hermes' public adapter surface and its documented
config (``platforms.telegram.extra.base_url``). It does not patch Hermes
internals. Anything Hermes does not expose there (for example a generic
inline button carrying the core's operation id) is reported as a failed
case, because working around it is exactly the integration cost the
go/no-go weighs against the ~200-line native adapter.

Needs hermes-agent importable (``HERMES_AGENT_SRC`` on sys.path, or installed)
plus its Telegram extra (python-telegram-bot). Used as a gateway driver:

    TELEGRAM_GATEWAY_DRIVER=adapters.telegram.hermes_bridge:HermesDriver
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import time

_SRC = os.environ.get("HERMES_AGENT_SRC")
if _SRC and _SRC not in sys.path:
    sys.path.insert(0, _SRC)
os.environ.setdefault("HERMES_HOME", tempfile.mkdtemp(prefix="hermes-home-"))
# A loopback Bot API needs no fallback-IP discovery (it would call public DoH).
os.environ.setdefault("HERMES_TELEGRAM_DISABLE_FALLBACK_IPS", "1")

from gateway.config import PlatformConfig  # noqa: E402
from plugins.platforms.telegram.adapter import TelegramAdapter  # noqa: E402

# Hermes batches quick messages for up to HERMES_TELEGRAM_TEXT_BATCH_SPLIT_DELAY_SECONDS
# (default 2.0 s). The driver waits this long with no new event before it
# calls a pump finished.
QUIET_SECONDS = float(os.environ.get("HERMES_BRIDGE_QUIET_SECONDS", "2.6"))
_VOICE = {"voice", "audio"}
_PHOTO = {"photo", "image"}


def event_to_turn(event, gateway_id):
    source = event.source
    update_id = event.platform_update_id
    message_type = str(getattr(event.message_type, "value", event.message_type)).lower()
    turn = {"api_version": 1, "gateway_id": gateway_id, "platform": "telegram",
            "chat_id": str(source.chat_id) if source.chat_id is not None else None,
            "order_key": update_id,
            "event_id": f"tg-{update_id}" if update_id is not None else None}
    if source.user_id is not None:
        turn["user_id"] = str(source.user_id)
    media = list(event.media_urls or [])
    if message_type in _VOICE:
        turn.update(kind="voice_note", audio_ref=media[0] if media else None)
    elif message_type in _PHOTO:
        turn.update(kind="photo", photo_ref=media[0] if media else "missing")
        if event.text:
            turn["caption"] = event.text
    else:
        turn.update(kind="text", text=event.text or "")
    return {k: v for k, v in turn.items() if v is not None}


class HermesDriver:
    name = "hermes"

    def __init__(self, intake, api, state_dir, gateway_id):
        self.intake = intake
        self.api = api
        self.gateway_id = gateway_id
        self.events = []
        self.errors = []
        self._last_event = time.monotonic()
        self._media_dir = os.path.join(state_dir, "hermes-media")
        os.makedirs(self._media_dir, exist_ok=True)
        # One Hermes home per gateway state: Hermes keeps its update receipts
        # there, so a restart on the same state_dir keeps them and a fresh
        # test starts clean.
        os.environ["HERMES_HOME"] = os.path.join(state_dir, "hermes-home")
        os.makedirs(os.environ["HERMES_HOME"], exist_ok=True)
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever,
                                        name="hermes-loop", daemon=True)
        self._thread.start()
        config = PlatformConfig(enabled=True, token=api.token,
                                extra={"base_url": api.root_url})
        self.adapter = TelegramAdapter(config)
        self.adapter.set_message_handler(self._on_event)
        if not self._run(self.adapter.connect(), timeout=60):
            raise RuntimeError("Hermes Telegram adapter failed to connect to the fake Bot API")

    def _run(self, coro, timeout=30):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout)

    async def _on_event(self, event):
        self._last_event = time.monotonic()
        self.events.append(event)
        try:
            self.intake.handle(event_to_turn(event, self.gateway_id))
        except Exception as exc:  # surfaced by pump(), like a crashed core
            self.errors.append(exc)
        finally:
            self._last_event = time.monotonic()
        return None  # replies leave through the core's outbox, not Hermes' agent

    def _hermes_offset(self):
        offsets = [int(p.get("offset") or 0) for m, p in list(self.api.calls)
                   if m == "getUpdates"]
        return max(offsets) if offsets else 0

    def pump(self, timeout=30):
        start = time.monotonic()
        deadline = start + timeout
        while time.monotonic() < deadline:
            quiet_since = max(self._last_event, start)
            idle = time.monotonic() - quiet_since >= QUIET_SECONDS
            if idle and not self.api.has_deliverable(self._hermes_offset()):
                break
            time.sleep(0.05)
        if self.errors:
            raise self.errors.pop(0)

    def drain(self):
        return self.intake.drain_outbox(sender=self._send)

    def _send(self, reply):
        payload = reply.get("payload") or {}
        chat_id = str(reply["chat_id"])
        if payload.get("photo") is not None or payload.get("photo_b64"):
            import base64
            path = os.path.join(self._media_dir, reply["reply_id"] + ".jpg")
            if payload.get("photo_b64"):
                with open(path, "wb") as fh:
                    fh.write(base64.b64decode(payload["photo_b64"]))
            else:
                path = payload["photo"]
            caption = "\n".join(x for x in (payload.get("text"), payload.get("caption")) if x)
            result = self._run(self.adapter.send_image_file(chat_id, path, caption=caption or None))
        else:
            # Hermes' send() has no generic inline buttons: payload["buttons"]
            # cannot be carried (see the module docstring).
            result = self._run(self.adapter.send(chat_id, str(payload.get("text") or "")))
        return bool(getattr(result, "success", False))

    def fetch_audio(self, audio_ref):
        with open(audio_ref, "rb") as fh:
            return fh.read()

    def close(self):
        try:
            self._run(self.adapter.disconnect(), timeout=30)
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=10)
