#!/usr/bin/env bash
set -euo pipefail
export HOMEBREW_NO_AUTO_UPDATE=1
if ! command -v xcodegen; then
  brew install xcodegen
fi
[[ $(xcodegen --version) == 'Version: 2.46.0' ]] ||
  { echo "XcodeGen 2.46.0 required; review a toolchain update instead of drifting."; exit 1; }
