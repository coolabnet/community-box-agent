# Phone bootstrap probes on Android emulators (plan item C4, issues #1 and #6)

The web chat doesn't exist yet, so `box_stub.py` stands in for it on
`http://10.0.2.2:8080` (the emulator's name for the host, a plain-HTTP numeric
origin like the box's fallback address). The emulator boots inside a network
namespace with only loopback (`offline.sh`), so the phone has no internet.

| Result | Kind | Question it answers |
| --- | --- | --- |
| `host_offline` | check | the namespace really has no route out, so the phone has no internet |
| `page_loads_on_plain_http` | check | the stock browser opens the page with no internet |
| `pairing_cookie_round_trip` | check | a session cookie set by `/pair` comes back on the next request |
| `session_cookie_is_httponly` | check | page scripts can't read it (SPEC: Sessions) |
| `session_survives_browser_restart` | check | the session holds when the browser is force-stopped 45 s after pairing |
| `session_survives_kill_2s_after_pairing` | probe | the same, killed 2 s after pairing (cheap phones kill browsers often) |
| `page_secure_context`, `page_service_worker`, `page_webcrypto_subtle`, `page_get_user_media` | probe | what a plain-HTTP origin gets (ADR 0015 expects none of them) |
| `connectivity_stock`, `connectivity_204`, `connectivity_portal` | probe | how Android rates a Wi-Fi with no internet, and when the box answers its check with 204 or a portal page: validated, captive portal, default network |

The `204` and `portal` probes point both of Android's check URLs at the box
over plain HTTP. A real box can answer Android's HTTP check through its DNS,
but not the HTTPS one (`https://www.google.com/generate_204`) without a valid
certificate, so `connectivity_stock` is the realistic case.

## Run locally

```bash
export ANDROID_HOME=$HOME/android-sdk
tools/phonelab/setup_sdk.sh 34      # pinned cmdline-tools, emulator, image, AVD api34
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$PATH"
tools/phonelab/offline.sh python3 tools/phonelab/run.py --avd api34
```

It needs KVM. Without it the emulator refuses to start unless
`ANDROID_I_WANT_MY_TCG=yes` and `--accel off` are given, and boot then takes
a very long time.

## What stays on real phones

Captive-portal UI, vendor Private DNS behaviour, mobile data fallback on a
real SIM, the microphone, and vendor browsers. Issue #1 decides on real
phones; these results only narrow what to look at.
