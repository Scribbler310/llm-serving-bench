#!/usr/bin/env bash
# Open-loop capacity sweep (DECISIONS D4.1) from inside the cluster, through one gateway.
# Usage (Git Bash, repo root): tools/run-slo.sh <gateway service> <label> [rates...]
#   tools/run-slo.sh gateway k8s-pod 1 2 3 4 5 6 7 8
#   tools/run-slo.sh gateway-native native 1 2 3 4 5 6 7 8 9 10
# Optional environment: SLO_ARGS (extra openloop.py flags, e.g. "--warmup 2 --window 10"),
#   SLO_OUT (output folder, default results/slo), LOADGEN_IMAGE (default llm-loadgen:0.3).
set -euo pipefail
SVC=$1; LABEL=$2; shift 2
RATES=${*:-1 2 3 4 5 6 7 8 9 10}
OUT=${SLO_OUT:-results/slo}/$LABEL
IMAGE=${LOADGEN_IMAGE:-llm-loadgen:0.3}
mkdir -p "$OUT"
cmd="python bench/openloop.py --url http://$SVC:8000 --api-key \"\$KEY\" --label $LABEL --rates $RATES --out /tmp/o --print-csv ${SLO_ARGS:-}"
overrides=$(printf '{"spec":{"containers":[{"name":"lg","image":"%s","imagePullPolicy":"Never","command":["sh","-c",%s],"env":[{"name":"KEY","valueFrom":{"secretKeyRef":{"name":"gateway-keys","key":"keys"}}}]}]}}' \
  "$IMAGE" "$(python -c 'import json,sys;print(json.dumps(sys.argv[1]))' "$cmd")")
kubectl -n llm delete pod "slo-$LABEL" --ignore-not-found >/dev/null
kubectl -n llm run "slo-$LABEL" --restart=Never --image="$IMAGE" --overrides="$overrides" >/dev/null
kubectl -n llm wait --for=condition=Ready "pod/slo-$LABEL" --timeout=60s >/dev/null || true
kubectl -n llm logs -f "slo-$LABEL" > "$OUT/run.log"
kubectl -n llm delete pod "slo-$LABEL" >/dev/null
grep -E "^rate|^capacity" "$OUT/run.log"
python - "$OUT" <<'PY'
import sys
from pathlib import Path
out = Path(sys.argv[1]); text = (out / "run.log").read_text(encoding="utf-8")
parts = text.split("=== ")
for p in parts[1:]:
    name, _, body = p.partition("\n")
    (out / name.strip()).write_text(body.strip() + "\n", encoding="utf-8")
PY
