#!/usr/bin/env bash
# Same sweep as tools/run-baseline.ps1, but llama-server runs in the ROCm container
# (llama-server-rocm:b13468) on the GPU through WSL2's /dev/dxg. One fresh container per
# concurrency level (DECISIONS D1.3), identical server flags and load-generator settings.
# Usage (Git Bash, repo root): tools/run-container-baseline.sh [QUANT] [LABEL]
set -euo pipefail
QUANT=${1:-Q4_K_M}
LABEL=${2:-container-$(echo "$QUANT" | tr 'A-Z' 'a-z')}
OUT=results/k8s
PORT=8081
MODEL=/models/qwen3-4b-instruct-2507-$QUANT.gguf
if [ "$(ollama ps | wc -l)" -gt 1 ]; then echo "Ollama has a model loaded; stop it first" >&2; exit 1; fi
FLAGS="-m $MODEL -ngl 99 -fa on -c 32768 -np 16 --metrics --host 0.0.0.0 --port 8080"
CMD="docker run --device /dev/dxg -v libdxcore.so -v models:/models:ro llama-server-rocm:b13468 $FLAGS"
mkdir -p "$OUT" results/raw
rm -rf "${OUT:?}/$LABEL"
for c in 1 4 8 16; do
  MSYS_NO_PATHCONV=1 docker run -d --rm --name llama-bench-c$c --device /dev/dxg \
    -v /usr/lib/wsl/lib/libdxcore.so:/usr/lib/libdxcore.so:ro \
    -v "$(pwd -W)/models/gguf:/models:ro" -p 127.0.0.1:$PORT:8080 \
    llama-server-rocm:b13468 $FLAGS > /dev/null
  trap 'docker rm -f llama-bench-c$c >/dev/null 2>&1 || true' EXIT
  for i in $(seq 1 120); do
    [ "$(curl -s localhost:$PORT/health)" = '{"status":"ok"}' ] && break; sleep 1
  done
  .venv/Scripts/python.exe -I bench/loadgen.py --url "http://127.0.0.1:$PORT" --label "$LABEL" --out "$OUT" \
    --concurrency $c --warmup 2 --append --server-flags "$CMD"
  docker logs llama-bench-c$c > "results/raw/server-$LABEL-c$c.log" 2>&1 || true
  docker rm -f llama-bench-c$c > /dev/null
  sleep 2
done
