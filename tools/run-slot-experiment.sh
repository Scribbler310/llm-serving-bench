#!/usr/bin/env bash
# Phase 4 slot experiment on the native server: restart with each flag set, then the open-loop
# sweep through gateway-native. Usage (Git Bash, repo root): tools/run-slot-experiment.sh
set -euo pipefail
run() {  # label, extra flags...
  local label=$1; shift
  powershell -NoProfile -ExecutionPolicy Bypass -File tools/native-restart.ps1 ${1:+-Extra "$*"}
  sleep 5
  tools/run-slo.sh gateway-native "$label" 2 3 4 5 6
}
run native-nocacheprompt --no-cache-prompt
run native-kvunified --kv-unified
