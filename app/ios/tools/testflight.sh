#!/usr/bin/env bash
# Offline by default: archive/validate never read Apple credentials or sign.
set -euo pipefail
exec python3 "$(dirname "$0")/testflight.py" "$@"
