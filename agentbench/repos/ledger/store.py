import csv
from datetime import date

from book import Entry, Ledger

FIELDS = ["day", "account", "cents", "memo"]


def save(ledger, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(FIELDS)
        for e in ledger.entries():
            out.writerow([e.day.isoformat(), e.account, e.cents, e.memo])


def load(path):
    ledger = Ledger()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ledger._entries.append(Entry(date.fromisoformat(row["day"]), row["account"], int(row["cents"]), row["memo"]))
    return ledger
