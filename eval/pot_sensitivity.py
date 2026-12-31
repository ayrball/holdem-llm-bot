"""Audit first-change contributions without touching source match or training artifacts."""
from eval import history_metrics as metrics

TARGET = "10-20/flop"
OUT = metrics.CANDIDATES / "flop_audit01"


def sensitivity(blocks, group, expected):
    """Keep empty groups as zeros and preserve the denominator in every resample."""
    n = len(blocks)
    if n < 10 or set(blocks) != set(range(n)):
        raise ValueError("Need ten or more contiguous, paired blocks")
    rows = [blocks[i][1].get(group, {}) for i in range(n)]
    counts = [r.get("hands", 0) for r in rows]
    chips = [r.get("delta", 0) for r in rows]
    if sum(counts) != expected["hands"] or sum(chips) != expected["delta"]:
        raise ValueError("Group totals do not match the original report")
    size = metrics.PAIR_SIZE
    if any(k < 0 or k > size or (k == 0 and v != 0) for k, v in zip(counts, chips)):
        raise ValueError("Invalid group")
    total = sum(chips)
    leave_out = [(total - x) / ((n-1)*size) for x in chips]
    return dict(hands=sum(counts), paired_blocks=n, active_blocks=sum(x>0 for x in counts),
                contribution=total/(n*size), interval95=metrics.interval([v/size for v in chips]),
                omit_one_range=[min(leave_out), max(leave_out)])


def audit():
    from eval import deep_report as report
    if metrics.PAIR_SIZE != 2*report.cm.BLOCK:
        raise ValueError("The match protocol changed")
    baseline = report.read(report.ROOT / "results.json")
    if not baseline.get("done"):
        raise ValueError("The reference comparison is incomplete")
    signatures = {(a, n): report.signature(n, a) for n in report.NAMES for a in report.ARMS}
    result = {}
    seen = {}
    for name in report.NAMES:
        blocks = {}
        for i in range(report.cm.BLOCKS):
            if any((p/"PAUSE").exists() for p in (OUT,report.ROOT,report.ROOT.parent)):
                raise SystemExit("Paused")
            block = report.pair(name, i, signatures, seen)
            if block is None:
                raise ValueError("Missing paired block")
            blocks[i] = block
        totals = report.summarize(blocks)
        for key in ("hands", "old", "new", "delta", "cases"):
            if totals[key] != baseline[name][key]:
                raise ValueError(f"Original comparison changed for {name} / {key}")
        result[name] = sensitivity(blocks, TARGET, baseline[name]["cases"][TARGET])
    return dict(source=report.ROOT.name, group=TARGET, results=result)


if __name__ == "__main__":
    from eval import deep_report as report
    OUT.mkdir(exist_ok=True)
    with report.cm.lt.pc.writer_lock(OUT):
        out = audit()
        report.cm.publish(OUT / "sensitivity.json", out)
        print(out)

