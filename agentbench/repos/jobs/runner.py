from dataclasses import dataclass

from backoff import Backoff
from clock import SystemClock
from graph import order


@dataclass
class Result:
    status: str  # ok, failed or skipped
    attempts: int = 0
    seconds: float = 0.0
    error: str = ""


class Runner:
    def __init__(self, deps, actions, backoff=None, clock=None):
        self.deps = deps
        self.actions = actions
        self.backoff = backoff or Backoff()
        self.clock = clock or SystemClock()

    def run(self):
        """Run every job once its needs are ok. Returns {job: Result} in run order."""
        results = {}
        for job in order(self.deps):
            if any(results[need].status != "ok" for need in self.deps[job]):
                results[job] = Result("skipped")
            else:
                results[job] = self._attempt(job)
        return results

    def _attempt(self, job):
        start = self.clock.now()
        attempt = 0
        while True:
            attempt += 1
            try:
                self.actions[job]()
                return Result("ok", attempt, self.clock.now() - start)
            except Exception as e:
                if attempt > self.backoff.retries:
                    return Result("failed", attempt, self.clock.now() - start, str(e))
                self.clock.sleep(self.backoff.delay(attempt))
