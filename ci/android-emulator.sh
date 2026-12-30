#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
apk=app/android/app/build/outputs/apk/debug/app-debug.apk
[[ -s $apk ]] || { echo "Build the Debug APK before the emulator smoke"; exit 1; }
# The hosted action owns this disposable emulator. Never discover a connected device.
adb="${ANDROID_HOME:?}/platform-tools/adb"
"$adb" -s emulator-5554 install --no-streaming -r "$apk"
"$adb" -s emulator-5554 shell input keyevent KEYCODE_WAKEUP
"$adb" -s emulator-5554 shell wm dismiss-keyguard
# A barrier misses follow-up work enqueued by first-boot receivers such as Quickstep.
timeout 90 "$adb" -s emulator-5554 shell am wait-for-broadcast-idle --flush-broadcast-loopers
python3 -u app/android/smoke/emulator_smoke.py --adb "$adb" \
  --serial emulator-5554 --replace-debug-state
