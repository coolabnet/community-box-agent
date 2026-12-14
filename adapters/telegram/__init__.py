"""Telegram gateway adapters for the turn API (SPEC.md:299-317, ADR 0018).

- native_adapter: the native long-poll adapter (the G1 no-go fallback).
- hermes_bridge: runs the pinned Hermes Telegram adapter against the same
  contract, for the Hermes go/no-go (needs hermes-agent installed).
- fake_bot_api: a stdlib fake Telegram Bot API server used by the gateway
  conformance suite in contract/test_telegram_gateway.py.
"""
