import json

from index import Index


def save(index, path):
    data = {"version": 1, "docs": index._docs, "postings": index._postings}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True)


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("version") != 1:
        raise ValueError(f"unknown index version {data.get('version')!r}")
    index = Index()
    index._docs = data["docs"]
    index._postings = data["postings"]
    return index
