#!/usr/bin/env bash
# Phase 4: repeat the 3 req/s step on the default native server to see whether its failure is noise.
# Usage (Git Bash, repo root): tools/run-rate3-reruns.sh
set -euo pipefail
powershell -NoProfile -ExecutionPolicy Bypass -File tools/native-restart.ps1
sleep 5
for r in a b c; do tools/run-slo.sh gateway-native "native-r3-$r" 3; done
