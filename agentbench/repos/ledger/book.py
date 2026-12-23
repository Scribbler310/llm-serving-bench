from dataclasses import dataclass
from datetime import date, timedelta


class UnbalancedError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    day: date
    account: str
    cents: int
    memo: str = ""


def within(account, parent):
    """True when `account` is `parent` or one of its sub-accounts."""
    return account == parent or account.startswith(parent + ":")


class Ledger:
    def __init__(self):
        self._entries = []

    def post(self, day, moves, memo=""):
        """Record one transaction. `moves` maps account -> cents and must add up to zero."""
        if sum(moves.values()) != 0:
            raise UnbalancedError(f"moves add up to {sum(moves.values())}, not 0")
        self._entries.extend(Entry(day, a, c, memo) for a, c in moves.items() if c)

    def entries(self, account=None, start=None, end=None):
        """Entries in posting order. `start` is inclusive, `end` is exclusive."""
        return [
            e
            for e in self._entries
            if (account is None or within(e.account, account))
            and (start is None or e.day >= start)
            and (end is None or e.day < end)
        ]

    def balance(self, account, on=None):
        """Balance at the end of day `on` (default: all entries)."""
        end = None if on is None else on + timedelta(days=1)
        return sum(e.cents for e in self.entries(account, end=end))
