#!/usr/bin/env bash
# End-to-end smoke test of the deployment on a throwaway kind cluster, with deploy/ci/fake_llama.py in place
# of the GPU server. Runs in GitHub Actions (.github/workflows/ci.yml) and locally next to the main cluster.
# Usage (Git Bash or Linux, repo root): tools/ci-smoke.sh
# Environment: KIND (kind binary, default: kind, or tools/bin/kind.exe if present), CLUSTER (default llm-ci),
#   KEEP=1 to leave the cluster running afterwards.
set -euo pipefail
KIND=${KIND:-$( [ -x tools/bin/kind.exe ] && echo tools/bin/kind.exe || echo kind )}
CLUSTER=${CLUSTER:-llm-ci}
# First interpreter that actually runs (on Windows, python3 can be the Microsoft Store stub).
PY=$(for c in python3 python; do "$c" -c '' 2>/dev/null && { echo "$c"; break; }; done)
[ -n "$PY" ] || { echo "no Python found" >&2; exit 1; }
PREV_CTX=$(kubectl config current-context 2>/dev/null || true)
TMP=$(mktemp -d)
PF_PID=
step() { echo; echo "== $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
cleanup() {
  [ -n "$PF_PID" ] && kill "$PF_PID" 2>/dev/null || true
  if [ "${KEEP:-0}" != 1 ]; then "$KIND" delete cluster --name "$CLUSTER" >/dev/null 2>&1 || true; fi
  [ -n "$PREV_CTX" ] && kubectl config use-context "$PREV_CTX" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

step "cluster $CLUSTER"
"$KIND" get clusters 2>/dev/null | grep -qx "$CLUSTER" || "$KIND" create cluster --name "$CLUSTER" --config deploy/ci/kind-ci.yaml
kubectl config use-context "kind-$CLUSTER" >/dev/null

step "images"
docker build -q -t llm-gateway:0.2 deploy/gateway
docker build -q -f deploy/loadgen/Dockerfile -t llm-loadgen:0.3 .
"$KIND" load docker-image llm-gateway:0.2 llm-loadgen:0.3 --name "$CLUSTER" >/dev/null

step "manifests: server-side dry run of everything, including the GPU server"
kubectl create namespace llm --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl apply --dry-run=server -f deploy/k8s/llama-server.yaml -f deploy/k8s/gateway.yaml -f deploy/k8s/gateway-native.yaml
kubectl apply --dry-run=server -k deploy/k8s/monitoring

step "deploy: fake llama-server, gateway, monitoring"
KEY=$("$PY" -c "import secrets;print(secrets.token_urlsafe(24))")
kubectl -n llm create configmap fake-llama --from-file=deploy/ci/fake_llama.py --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n llm create secret generic gateway-keys --from-literal=keys="$KEY" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n llm create secret generic grafana-admin --from-literal=password="$("$PY" -c "import secrets;print(secrets.token_urlsafe(16))")" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl apply -f deploy/ci/fake-llama.yaml -f deploy/k8s/gateway.yaml >/dev/null
kubectl apply -k deploy/k8s/monitoring >/dev/null
for d in llama-server gateway prometheus grafana; do kubectl -n llm rollout status "deploy/$d" --timeout=300s; done

step "gateway checks through a port-forward"
kubectl -n llm port-forward svc/gateway 18000:8000 >/dev/null 2>&1 &
PF_PID=$!
for _ in $(seq 30); do curl -sf localhost:18000/health >/dev/null && break; sleep 1; done
G=http://localhost:18000
CHAT='{"messages":[{"role":"user","content":"hi"}],"max_tokens":4}'
curl -sf $G/health | grep -q '"upstream":"ok"' || fail "health"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST $G/v1/chat/completions -d "$CHAT")" = 401 ] || fail "no key should be 401"
curl -s -D "$TMP/h" -o "$TMP/b" -H "Authorization: Bearer $KEY" -H "X-Request-ID: ci-1" -H 'content-type: application/json' \
  $G/v1/chat/completions -d "$CHAT"
grep -qi '^x-request-id: ci-1' "$TMP/h" || fail "request id not echoed"
grep -q '"completion_tokens": *4' "$TMP/b" || fail "non-streaming answer: $(cat "$TMP/b")"
curl -sN -H "Authorization: Bearer $KEY" -H 'content-type: application/json' $G/v1/chat/completions \
  -d '{"messages":[{"role":"user","content":"hi"}],"max_tokens":8,"stream":true}' | grep -q '\[DONE\]' || fail "stream"
echo "health, 401 without key, request id, JSON and streaming answers: ok"
# The token bucket allows a burst of 60 per key; 120 requests at once must see some 429s.
seq 120 | xargs -P 30 -I{} curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $KEY" \
  -H 'content-type: application/json' $G/v1/chat/completions -d "$CHAT" > "$TMP/codes"
n429=$(grep -c '^429$' "$TMP/codes" || true); n200=$(grep -c '^200$' "$TMP/codes" || true)
echo "burst of 120: $n200 x 200, $n429 x 429"
[ "$n429" -gt 0 ] && [ "$n200" -ge 60 ] || fail "rate limit"
sleep 8   # let the bucket refill before the load test

step "open-loop load test in the cluster: 2 and 5 req/s, 15 s each"
SLO_OUT="$TMP/slo" SLO_ARGS="--warmup 2 --window 15 --max-tokens 32" tools/run-slo.sh gateway ci-smoke 2 5
grep -q '^capacity.*: 5.0 req/s' "$TMP/slo/ci-smoke/run.log" || fail "SLOs not met against the fake server"

step "Prometheus scrapes the pods"
for _ in $(seq 30); do
  up=$(kubectl -n llm exec deploy/prometheus -- wget -qO- 'http://localhost:9090/api/v1/query?query=sum(up{job="llm-pods"})' \
    | "$PY" -c "import json,sys;r=json.load(sys.stdin)['data']['result'];print(int(float(r[0]['value'][1])) if r else 0)")
  [ "$up" -ge 3 ] && break; sleep 2
done
echo "llm-pods targets up: $up (2 gateway + 1 llama-server)"
[ "$up" -ge 3 ] || fail "Prometheus targets"
kubectl -n llm exec deploy/prometheus -- wget -qO- 'http://localhost:9090/api/v1/query?query=sum(gateway_requests_total)' | grep -q '"value"' \
  || fail "gateway metrics missing"

echo; echo "SMOKE TEST PASSED"
