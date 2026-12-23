class TokenBucket:
    """Allows bursts of `size` requests and `rate` requests per second on average.

    Each key has its own bucket, which starts full. Tokens come back continuously, never beyond
    `size`. `now` is a function that returns the time in seconds.
    """

    def __init__(self, size, rate, now):
        self.size = size
        self.rate = rate
        self.now = now
        self._buckets = {}  # key -> (tokens, time)

    def allow(self, key, cost=1):
        """Take `cost` tokens if there are enough. A refused request takes nothing."""
        now = self.now()
        tokens, then = self._buckets.get(key, (self.size, now))
        tokens = min(self.size, tokens + (now - then) * self.rate)
        ok = tokens >= cost
        self._buckets[key] = (tokens - cost if ok else tokens, now)
        return ok

    def wait(self, key, cost=1):
        """Seconds until `cost` tokens will be there (0 when they are)."""
        now = self.now()
        tokens, then = self._buckets.get(key, (self.size, now))
        tokens = min(self.size, tokens + (now - then) * self.rate)
        return max(0.0, (cost - tokens) / self.rate)
