import pytest
from engine import search
from index import Index
from store import load, save
from tokens import tokens


@pytest.fixture
def index():
    index = Index()
    index.add("a", "The red car is in the garage")
    index.add("b", "Two red boxes on a blue car")
    index.add("c", "A blue bicycle")
    return index


def test_tokens():
    assert tokens("The Boxes of glass, and 2 cars") == ["box", "glass", "2", "car"]


def test_words_and_phrases(index):
    assert set(search(index, "red car")) == {"a", "b"}
    assert search(index, '"red car"') == ["a"]
    assert search(index, "bicycle OR garage") == ["a", "c"]


def test_exclude_a_word(index):
    assert search(index, "car -blue") == ["a"]


def test_remove(index):
    index.remove("c")
    assert len(index) == 2
    assert search(index, "bicycle") == []


def test_round_trip(index, tmp_path):
    save(index, tmp_path / "i.json")
    assert search(load(tmp_path / "i.json"), "blue") == search(index, "blue")
