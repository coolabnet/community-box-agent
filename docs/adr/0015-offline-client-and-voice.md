# ADR 0015: Offline client and one voice transport, decided on real phones

Status: Proposed (decided at gate G1) · 2026-12-12

## Context

Browser microphone, service workers and WebCrypto need HTTPS, and public certificates lapse after a few months offline. Android may open a captive-portal view without a microphone, route traffic over mobile data, or bypass the box's DNS through Private DNS.

## Decision

M0 tests 2–3 cheap Android phones plus the champion's phone model on the box hotspot with no internet, and fixes one supported client path. The web chat works on plain HTTP and has a complete button-only path. M0 picks exactly one voice transport for the pilot; box-side voice (USB speakerphone plus push-to-talk button) is the lead candidate, ahead of the phone microphone over HTTPS and the phone recorder. Sessions use an HttpOnly cookie. Pairing does not depend on the voice transport: the box shows the code on a screen and speaks it when it can, and with neither the phone shows dots to press on the box button. Names are picked from suggestions. Only cards, templates and checked sentences are spoken.

## Consequences

Someone on the box Wi-Fi could copy a cookie on plain HTTP; R2 and R2-H still need the box button. E4 voice is part of gate G2. Before the pilot gate, the essential journey is rehearsed once with buttons only: no audio, no keyboard, no prepared phone.

See [SPEC.md](../SPEC.md).
