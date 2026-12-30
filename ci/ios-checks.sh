#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: bash ci/ios-checks.sh phone|duo" >&2; exit 2; }
device=$1
case "$device" in
  phone)
    model=com.apple.CoreSimulator.SimDeviceType.iPhone-18-Pro
    runtime=com.apple.CoreSimulator.SimRuntime.iOS-27-2
    ;;
  duo)
    model=com.apple.CoreSimulator.SimDeviceType.iPhone-Duo
    runtime=com.apple.CoreSimulator.SimRuntime.iOS-27-2-iPhone19-4
    ;;
  *) echo "Expected destination phone or duo" >&2; exit 2 ;;
esac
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
# One destination per hosted matrix job; each runs the complete unit/UI suite.
simulator=$(xcrun simctl create "Recipe Workshop $device" "$model" "$runtime")
xcrun simctl boot "$simulator"
xcrun simctl bootstatus "$simulator" -b
xcodebuild test -project RecipeWorkshop.xcodeproj -scheme RecipeWorkshop \
  -destination "platform=iOS Simulator,id=$simulator" \
  -parallel-testing-enabled NO -test-timeouts-enabled YES \
  -maximum-test-execution-time-allowance 240 \
  -resultBundlePath "$RUNNER_TEMP/RecipeWorkshop-$device.xcresult" \
  CODE_SIGNING_ALLOWED=NO -quiet
python3 ../../ci/check-ios-results.py "$RUNNER_TEMP/RecipeWorkshop-$device.xcresult"
