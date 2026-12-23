import math

from query import parse


def matches(index, phrase):
    """{id: how often the phrase occurs}."""
    first, *rest = phrase
    found = {}
    for doc, positions in index.positions(first).items():
        count = sum(all(p + i in index.positions(w).get(doc, ()) for i, w in enumerate(rest, 1)) for p in positions)
        if count:
            found[doc] = count
    return found


def search(index, text, limit=10):
    """Ids of the best matches. Rare and repeated phrases score higher; ties go by id."""
    query = parse(text)
    scores = None
    for group in query.must:
        part = {}
        for phrase in group:
            found = matches(index, phrase)
            for doc, count in found.items():
                weight = math.log(1 + len(index) / len(found))
                part[doc] = part.get(doc, 0) + (1 + math.log(count)) * weight
        scores = part if scores is None else {d: scores[d] + part[d] for d in scores.keys() & part.keys()}
    scores = scores or {}
    for phrase in query.must_not:
        for doc in matches(index, phrase):
            scores.pop(doc, None)
    return sorted(scores, key=lambda d: (-scores[d], d))[:limit]
