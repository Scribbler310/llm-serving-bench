from tokens import tokens


class Index:
    def __init__(self):
        self._docs = {}  # id -> text
        self._postings = {}  # word -> {id: [positions]}

    def __len__(self):
        return len(self._docs)

    def text(self, doc):
        return self._docs[doc]

    def positions(self, word):
        """{id: [positions]} of the documents holding `word`."""
        return self._postings.get(word, {})

    def add(self, doc, text):
        """Add a document. An id that is already there is replaced."""
        if doc in self._docs:
            self.remove(doc)
        self._docs[doc] = text
        for i, word in enumerate(tokens(text)):
            self._postings.setdefault(word, {}).setdefault(doc, []).append(i)

    def remove(self, doc):
        for word in set(tokens(self._docs.pop(doc))):
            del self._postings[word][doc]
            if not self._postings[word]:
                del self._postings[word]
