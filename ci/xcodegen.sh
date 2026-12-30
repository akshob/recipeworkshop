#!/usr/bin/env bash
set -euo pipefail
if [[ ${GITHUB_ACTIONS:-} == true ]]; then
  # Homebrew tracks latest; use the exact reviewed binary and its adjacent presets.
  tools=$(mktemp -d "${RUNNER_TEMP:?}/xcodegen.XXXXXXXX")
  curl --fail --silent --show-error --location --retry 3 --max-time 90 \
    https://github.com/yonaskolb/XcodeGen/releases/download/2.46.0/xcodegen.zip \
    -o "$tools/xcodegen.zip"
  (cd "$tools" && echo '4d9e34b62172d645eed6457cac13fc222569974098ef4ee9c3368bedf0196806  xcodegen.zip' | shasum -a 256 -c -)
  unzip -q "$tools/xcodegen.zip" -d "$tools"
  export PATH="$tools/xcodegen/bin:$PATH"
  echo "$tools/xcodegen/bin" >> "${GITHUB_PATH:?}"
fi
[[ $(xcodegen --version) == 'Version: 2.46.0' ]] ||
  { echo "XcodeGen 2.46.0 required; review a toolchain update instead of drifting."; exit 1; }
