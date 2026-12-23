def text_report(results):
    counts = {"ok": 0, "failed": 0, "skipped": 0}
    total = 0.0
    slowest = None
    for job, r in results.items():
        counts[r.status] += 1
        total += r.seconds
        if r.status != "skipped" and (slowest is None or r.seconds > results[slowest].seconds):
            slowest = job
    lines = []
    for job, r in results.items():
        lines.append(f"{job}: {r.status}" + (f" ({r.error})" if r.error else ""))
    lines.append(f"{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped in {total:.1f}s")
    if slowest is not None:
        lines.append(f"slowest: {slowest}")
    return "\n".join(lines)


def markdown_report(results):
    counts = {"ok": 0, "failed": 0, "skipped": 0}
    total = 0.0
    slowest = None
    for job, r in results.items():
        counts[r.status] += 1
        total += r.seconds
        if r.status != "skipped" and (slowest is None or r.seconds > results[slowest].seconds):
            slowest = job
    lines = ["| Job | Status | Error |", "|---|---|---|"]
    for job, r in results.items():
        lines.append(f"| {job} | {r.status} | {r.error} |")
    lines.append("")
    lines.append(f"**{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped** in {total:.1f}s")
    if slowest is not None:
        lines.append(f"Slowest: `{slowest}`")
    return "\n".join(lines)
