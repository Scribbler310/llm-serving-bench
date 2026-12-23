"""A small client for OpenAI-compatible servers (llama-server and Caldera)."""

import json
import time
import urllib.error
import urllib.request


class ServerError(RuntimeError):
    pass


class ServerGone(RuntimeError):
    """Nothing listens at the address. Not a result of the model, so the run stops."""


class ContextFull(ServerError):
    pass


class Client:
    """`extra` goes into every request: sampling, thinking level, and so on."""

    def __init__(self, url, model, extra=None, max_tokens=48000, context=65536):
        self.url = url.rstrip("/") + "/v1/chat/completions"
        self.model = model
        self.extra = extra or {}
        self.max_tokens = max_tokens
        self.context = context

    def room(self, messages, tools=None):
        """Tokens left for the reply. Caldera refuses a request whose prompt and max_tokens do not fit
        the context together. Counted as 2.5 characters per token, which is more than code needs."""
        used = len(json.dumps([messages, tools or []], ensure_ascii=False)) / 2.5
        return int(max(4096, min(self.max_tokens, self.context - used - 1024)))

    def chat(self, messages, tools=None, timeout=600):
        """(message, stats) for one reply."""
        body = {"model": self.model, "messages": messages, "max_tokens": self.room(messages, tools), **self.extra}
        if tools:
            body["tools"] = tools
        request = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=max(1, timeout)) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:500]
            if e.code in (400, 413) and "context" in text.lower():
                raise ContextFull(text) from None
            raise ServerError(f"HTTP {e.code}: {text}") from None
        except TimeoutError:
            raise
        except (OSError, ValueError) as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise TimeoutError from None
            if isinstance(getattr(e, "reason", None), ConnectionRefusedError):
                raise ServerGone(self.url) from None
            raise ServerError(repr(e)) from None
        choice, usage = data["choices"][0], data.get("usage") or {}
        stats = {
            "seconds": time.perf_counter() - start,
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "finish": choice.get("finish_reason"),
            "timings": data.get("timings"),
        }
        return choice["message"], stats
