#!/usr/bin/env bash
# Install a pinned Android command-line tools zip, the emulator and one
# google_apis x86_64 system image, then create an AVD for it.
#   ANDROID_HOME=$HOME/android-sdk tools/phonelab/setup_sdk.sh 34
# google_apis images (not google_apis_playstore) allow `adb root`, which the
# probes use to skip Chrome's first-run screens.
set -euo pipefail
api="${1:?usage: setup_sdk.sh <api level>}"
: "${ANDROID_HOME:?set ANDROID_HOME}"
tools_zip="commandlinetools-linux-17093898_latest.zip"
tools_sha256="c71a5ad028f8cd0ed744b0876beb0007f93d082a7ba3e215685bb2b6420da9d3"
if [ ! -x "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" ]; then
  tmp="$(mktemp -d)"
  curl -sSfL -o "$tmp/$tools_zip" "https://dl.google.com/android/repository/$tools_zip"
  echo "$tools_sha256  $tmp/$tools_zip" | sha256sum -c -
  mkdir -p "$ANDROID_HOME/cmdline-tools"
  unzip -q "$tmp/$tools_zip" -d "$tmp"
  rm -rf "$ANDROID_HOME/cmdline-tools/latest"
  mv "$tmp/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
  rm -rf "$tmp"
fi
sdkmanager="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
image="system-images;android-$api;google_apis;x86_64"
yes | "$sdkmanager" --licenses >/dev/null 2>&1 || true
"$sdkmanager" --install platform-tools emulator "$image" | tr '\r' '\n' | tail -3
avd_home="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
mkdir -p "$avd_home"
# -p pins the AVD folder: some avdmanager versions ignore ANDROID_AVD_HOME.
echo no | "$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager" create avd --force \
  -n "api$api" -k "$image" -d pixel_5 -p "$avd_home/api$api.avd" | tail -2
[ -f "$avd_home/api$api.ini" ] || printf 'avd.ini.encoding=UTF-8\npath=%s\ntarget=android-%s\n' \
  "$avd_home/api$api.avd" "$api" > "$avd_home/api$api.ini"
# A small, cheap-phone-sized AVD: 2 GB RAM, no snapshot.
cfg="$avd_home/api$api.avd/config.ini"
sed -i 's/^hw.ramSize=.*/hw.ramSize=2048/' "$cfg"
grep -q '^hw.ramSize' "$cfg" || echo 'hw.ramSize=2048' >> "$cfg"
echo "AVD api$api ready"
