import heapq


class CycleError(ValueError):
    pass


def order(deps):
    """Run order for `deps` ({job: [jobs it needs]}). Jobs that are ready together run alphabetically.

    Raises KeyError for a need that is not a job, and CycleError when jobs need each other.
    """
    for job, needs in deps.items():
        for need in needs:
            if need not in deps:
                raise KeyError(f"{job} needs unknown job {need}")
    waiting = {job: set(needs) for job, needs in deps.items()}
    ready = [job for job, needs in waiting.items() if not needs]
    heapq.heapify(ready)
    done = []
    while ready:
        job = heapq.heappop(ready)
        done.append(job)
        for other, needs in waiting.items():
            if job in needs:
                needs.remove(job)
                if not needs:
                    heapq.heappush(ready, other)
    if len(done) < len(deps):
        raise CycleError("cycle among: " + ", ".join(sorted(set(deps) - set(done))))
    return done
