#!/usr/bin/env bash
set -euo pipefail
[[ $(xcodebuild -version) == $'Xcode 27.2\nBuild version 27B52' ]] ||
  { echo "Expected hosted Xcode 27.2 (27B52)"; exit 1; }
source ci/xcodegen.sh
swift test --package-path app/ios-core
swift test --package-path app/ios
swift test --package-path app/ios -c release
cd app/ios
xcodegen generate
simulator=""
cleanup() {
  if [[ -n $simulator ]]; then
    xcrun simctl shutdown "$simulator" || true
    xcrun simctl delete "$simulator"
  fi
}
trap cleanup EXIT
# Sequential on this runner. The Android lane runs independently on hosted Linux.
for device in phone duo; do
  if [[ $device == phone ]]; then
    model=com.apple.CoreSimulator.SimDeviceType.iPhone-18-Pro
    runtime=com.apple.CoreSimulator.SimRuntime.iOS-27-2
  else
    model=com.apple.CoreSimulator.SimDeviceType.iPhone-Duo
    runtime=com.apple.CoreSimulator.SimRuntime.iOS-27-2-iPhone19-4
  fi
  simulator=$(xcrun simctl create "Recipe Workshop $device" "$model" "$runtime")
  xcrun simctl boot "$simulator"
  xcrun simctl bootstatus "$simulator" -b
  xcodebuild test -project RecipeWorkshop.xcodeproj -scheme RecipeWorkshop \
    -destination "platform=iOS Simulator,id=$simulator" \
    -parallel-testing-enabled NO -test-timeouts-enabled YES \
    -maximum-test-execution-time-allowance 120 \
    -resultBundlePath "$RUNNER_TEMP/RecipeWorkshop-$device.xcresult" \
    CODE_SIGNING_ALLOWED=NO -quiet
  python3 ../../ci/check-ios-results.py "$RUNNER_TEMP/RecipeWorkshop-$device.xcresult"
  cleanup
  simulator=""
done
