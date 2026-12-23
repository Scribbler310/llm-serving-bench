import re

STOP = {"a", "an", "and", "in", "is", "of", "on", "the", "to"}


def stem(word):
    """Drop a plural ending: 'boxes' -> 'box', 'cars' -> 'car'; 'glass' stays."""
    for ending in ("xes", "ches", "shes", "sses"):
        if word.endswith(ending):
            return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def tokens(text):
    """Lower-case words without stop words, stemmed, in order."""
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]
