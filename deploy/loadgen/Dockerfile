# The repo's load generator as an in-cluster client, so llama-server and the gateway can be
# measured from inside the cluster without a port-forward in the way.
# Build (repo root): docker build -f deploy/loadgen/Dockerfile -t llm-loadgen:0.3 .
FROM python:3.12-slim
RUN pip install --no-cache-dir httpx==0.29.0 && useradd --create-home --uid 10001 app
WORKDIR /app
COPY bench/loadgen.py bench/openloop.py bench/
COPY bench/prompts/v1.jsonl bench/prompts/v1.jsonl
USER 10001
ENTRYPOINT ["python", "bench/loadgen.py"]
