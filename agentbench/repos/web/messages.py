from dataclasses import dataclass, field
from urllib.parse import parse_qs


@dataclass
class Request:
    method: str
    path: str
    query: dict = field(default_factory=dict)  # name -> last value

    @classmethod
    def make(cls, method, url):
        path, _, qs = url.partition("?")
        return cls(method.upper(), path, {k: v[-1] for k, v in parse_qs(qs, keep_blank_values=True).items()})


@dataclass
class Response:
    status: int
    body: object = None
    headers: dict = field(default_factory=dict)
