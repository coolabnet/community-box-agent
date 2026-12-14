"""Gateway drivers for contract/test_telegram_gateway.py.

A driver wraps one Telegram gateway implementation so the identical suite
can run against it. Select one with TELEGRAM_GATEWAY_DRIVER="module:attr"
(default: the native adapter). Interface:

    driver = Driver(intake, api, state_dir, gateway_id)
    driver.pump()                 # handle every update queued on the fake API
    driver.drain()                # send the core's outbox through the gateway
    driver.fetch_audio(audio_ref) # bytes of a voice note, for the core's STT
    driver.close()                # stop; a new Driver on the same state_dir
                                  # is a gateway restart
"""

import os

from adapters.telegram.native_adapter import NativeTelegramAdapter


class NativeDriver:
    name = "native"

    def __init__(self, intake, api, state_dir, gateway_id):
        self.api = api
        self.adapter = NativeTelegramAdapter(
            intake, base_url=api.base_url, token=api.token, gateway_id=gateway_id,
            state_path=os.path.join(state_dir, "native-adapter.sqlite3"),
            http_timeout=5.0)

    def pump(self):
        for _ in range(100):
            self.adapter.poll_once(timeout=0)
            if not self.api.has_deliverable(self.adapter.offset):
                return
        raise AssertionError("updates kept arriving")

    def drain(self):
        return self.adapter.drain()

    def fetch_audio(self, audio_ref):
        prefix = "tg-file:"
        if not str(audio_ref).startswith(prefix):
            raise ValueError(f"not a Telegram file ref: {audio_ref!r}")
        return self.adapter.fetch_file(audio_ref[len(prefix):])

    def close(self):
        self.adapter.close()
