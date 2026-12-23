from dataclasses import dataclass


@dataclass(frozen=True)
class Backoff:
    """`retries` extra attempts, waiting base, base*factor, ... seconds, never more than `limit`."""

    retries: int = 0
    base: float = 1.0
    factor: float = 2.0
    limit: float = 60.0

    def delay(self, attempt):
        """Seconds to wait after failed attempt number `attempt` (the first is 1)."""
        return min(self.limit, self.base * self.factor ** (attempt - 1))
