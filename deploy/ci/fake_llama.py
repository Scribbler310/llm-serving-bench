"""Stand-in for llama-server in CI (no GPU, no model): the endpoints the gateway and load generator use.

GET  /health                 {"status": "ok"}
GET  /metrics                a few llamacpp:* counters, so Prometheus has something to scrape
POST /v1/chat/completions    streams N tokens as server-sent events (N = max_tokens, at most 64), with a
                             short delay per token so latency is measurable; non-streaming returns JSON.
Standard library only, so it runs from a ConfigMap in the plain python image.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN_DELAY_S = 0.005
lock = threading.Lock()
counters = {"prompt_tokens_total": 0, "tokens_predicted_total": 0, "n_decode_total": 0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # quiet: probes would flood the log
        pass

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.send(200, b'{"status":"ok"}', "application/json")
        elif self.path == "/metrics":
            with lock:
                text = "".join(f"llamacpp:{k} {v}\n" for k, v in counters.items())
            self.send(200, text.encode(), "text/plain; version=0.0.4")
        else:
            self.send(404, b"{}", "application/json")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        n = max(1, min(int(body.get("max_tokens", 16)), 64))
        with lock:
            counters["prompt_tokens_total"] += 10
            counters["tokens_predicted_total"] += n
            counters["n_decode_total"] += n
        if not body.get("stream"):
            out = {"choices": [{"message": {"role": "assistant", "content": "tok " * n}}],
                   "usage": {"prompt_tokens": 10, "completion_tokens": n}}
            self.send(200, json.dumps(out).encode(), "application/json")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def chunk(obj) -> None:
            data = f"data: {obj if isinstance(obj, str) else json.dumps(obj)}\n\n".encode()
            self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            self.wfile.flush()

        for _ in range(n):
            time.sleep(TOKEN_DELAY_S)
            chunk({"choices": [{"index": 0, "delta": {"content": "tok "}}]})
        chunk({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": n}})
        chunk("[DONE]")
        self.wfile.write(b"0\r\n\r\n")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
