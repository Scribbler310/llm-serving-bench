from datetime import date

from money import fmt


def next_month(day):
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def monthly(ledger, account):
    """[(YYYY-MM, change, balance)] from the first to the last month with entries, gaps included."""
    entries = ledger.entries(account)
    if not entries:
        return []
    month = min(e.day for e in entries).replace(day=1)
    last = max(e.day for e in entries)
    rows, running = [], 0
    while month <= last:
        change = sum(e.cents for e in entries if month <= e.day < next_month(month))
        running += change
        rows.append((f"{month:%Y-%m}", change, running))
        month = next_month(month)
    return rows


def table(rows):
    return "\n".join(f"{m}  {fmt(c):>12}  {fmt(b):>12}" for m, c, b in rows)
