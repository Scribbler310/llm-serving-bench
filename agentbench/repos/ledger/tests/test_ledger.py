from datetime import date

import pytest
from book import Ledger, UnbalancedError
from money import fmt, parse
from report import monthly
from store import load, save


def sample():
    book = Ledger()
    book.post(date(2026, 1, 5), {"assets:cash": 5000, "income:sales": -5000}, "first sale")
    book.post(date(2026, 3, 9), {"assets:cash": -1200, "expenses:rent": 1200})
    return book


def test_parse_and_fmt():
    assert parse("1,234.50") == 123450
    assert parse("(5.00)") == -500
    assert fmt(-123450) == "-1,234.50"
    with pytest.raises(ValueError):
        parse("1.234")


def test_unbalanced():
    with pytest.raises(UnbalancedError):
        Ledger().post(date(2026, 1, 1), {"a": 1})


def test_balance():
    book = sample()
    assert book.balance("assets") == 3800
    assert book.balance("assets:cash", on=date(2026, 1, 5)) == 5000


def test_monthly_fills_gaps():
    assert monthly(sample(), "assets") == [("2026-01", 5000, 5000), ("2026-02", 0, 5000), ("2026-03", -1200, 3800)]


def test_store_round_trip(tmp_path):
    save(sample(), tmp_path / "book.csv")
    assert load(tmp_path / "book.csv").entries() == sample().entries()
