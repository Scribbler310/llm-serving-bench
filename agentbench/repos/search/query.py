import re
from dataclasses import dataclass, field

from tokens import tokens


@dataclass
class Query:
    must: list = field(default_factory=list)  # groups; one phrase of each group has to match
    must_not: list = field(default_factory=list)  # phrases


def parse(text):
    """Split a query into phrases. A phrase is a tuple of one or more stemmed words."""
    query = Query()
    join = False
    for minus, quoted, word in re.findall(r'(-?)(?:"([^"]*)"|(\S+))', text):
        if word == "OR" and not minus:
            join = bool(query.must)
            continue
        phrase = tuple(tokens(quoted or word))
        if not phrase:
            continue
        if minus:
            query.must_not.append(phrase)
        elif join:
            query.must[-1].append(phrase)
        else:
            query.must.append([phrase])
        join = False
    return query
