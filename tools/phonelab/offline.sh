#!/usr/bin/env bash
# Run a command in a fresh network namespace that has only loopback, as the
# calling user, so an emulator started inside has no route to the internet.
# The emulator's 10.0.2.2 still maps to this namespace's loopback, where
# run.py serves the box stub. Needs sudo and iproute2.
#   tools/phonelab/offline.sh python3 tools/phonelab/run.py --avd api34
set -euo pipefail
ns="phonelab-$$"
sudo ip netns add "$ns"
trap 'sudo ip netns delete "$ns"' EXIT
sudo ip netns exec "$ns" ip link set lo up
# A non-127 address (on lo, so it routes nowhere): without one, getaddrinfo's
# AI_ADDRCONFIG refuses even 127.0.0.1 and the emulator can't wire its modem.
sudo ip netns exec "$ns" ip addr add 192.0.2.254/32 dev lo
sudo ip netns exec "$ns" sudo -u "$(id -un)" env \
  PATH="$PATH" HOME="$HOME" ANDROID_HOME="${ANDROID_HOME:-}" \
  ANDROID_SDK_ROOT="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}" \
  ANDROID_AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.android/avd}" \
  GITHUB_STEP_SUMMARY="${GITHUB_STEP_SUMMARY:-}" \
  ANDROID_I_WANT_MY_TCG="${ANDROID_I_WANT_MY_TCG:-}" \
  "$@"
