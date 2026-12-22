#!/usr/bin/env bash
# In-cluster load runs against llama-server directly and through the gateway.
# The client runs as a pod (llm-loadgen image), so no port-forward sits in the path.
# llama-server is restarted before every level (fresh server, DECISIONS D1.3).
# Usage (Git Bash, repo root, cluster from deploy/k8s): tools/run-k8s-baseline.sh
set -euo pipefail
OUT=results/k8s
FLAGS="kind pod: $(kubectl -n llm get deploy llama-server -o jsonpath='{.spec.template.spec.containers[0].args}')"
for target in direct gateway; do
  label=k8s-$target-q4_k_m
  rm -rf "${OUT:?}/$label"; mkdir -p "$OUT/$label"
  for c in 1 4 8 16; do
    kubectl -n llm rollout restart deploy/llama-server >/dev/null
    kubectl -n llm rollout status deploy/llama-server --timeout=300s >/dev/null
    sleep 3
    if [ "$target" = direct ]; then url=http://llama-server:8080; key_env='[]'; key_arg=''
    else url=http://gateway:8000
      key_env='[{"name":"KEY","valueFrom":{"secretKeyRef":{"name":"gateway-keys","key":"keys"}}}]'
      key_arg='--api-key "$KEY"'
    fi
    cmd="python bench/loadgen.py --url $url --label $label --out /tmp/o --concurrency $c --warmup 2 --append $key_arg --server-flags '$FLAGS' && echo SUMMARY && cat /tmp/o/$label/summary.csv && echo REQUESTS && cat /tmp/o/$label/requests.csv"
    overrides=$(printf '{"spec":{"containers":[{"name":"lg","image":"llm-loadgen:0.1","imagePullPolicy":"Never","command":["sh","-c",%s],"env":%s}]}}' \
      "$(python -c 'import json,sys;print(json.dumps(sys.argv[1]))' "$cmd")" "$key_env")
    kubectl -n llm run lg-$target-c$c --rm -i --restart=Never --image=llm-loadgen:0.1 --overrides="$overrides" 2>/dev/null \
      > "$OUT/$label/c$c.log"
    grep -E "^c=" "$OUT/$label/c$c.log"
    # keep the header only from the first level (the check must run before >> creates the file)
    skip=1; [ -f "$OUT/$label/summary.csv" ] && skip=2
    awk '/^SUMMARY/{f=1;next}/^REQUESTS/{f=0}f' "$OUT/$label/c$c.log" | tail -n +$skip >> "$OUT/$label/summary.csv"
    awk '/^REQUESTS/{f=1;next}f' "$OUT/$label/c$c.log" | grep . | tail -n +$skip >> "$OUT/$label/requests.csv"
  done
done
