"""Read-only paired comparison at fixed stages of the frozen 100-deal sessions."""
import json

from eval import history_metrics as metrics
from eval.history_drift import inspect

WINDOWS = {"warmup": (0, 4), "early": (4, 52), "late": (52, 100)}
OUT = metrics.CANDIDATES / "history_windows01"


def block(control, candidate, *, short=False):
    if len(control) != 200 or len(candidate) != 200:
        raise ValueError("Expected both seats of 100 deals")
    check = inspect(control, candidate)
    result = {"flagged": bool(short or check["events"])}
    for key, (lo, hi) in WINDOWS.items():
        old, new = control[2*lo:2*hi], candidate[2*lo:2*hi]
        result[key] = [sum(r["chips"] for r in rows) for rows in (old, new)]
    if sum(result[k][1]-result[k][0] for k in WINDOWS) != check["delta"]:
        raise ValueError("Wrong block delta")
    return result


def summarize(blocks):
    if not blocks:
        raise ValueError("No blocks")
    out = {"blocks": len(blocks)}
    deltas = {}
    for key, (lo, hi) in WINDOWS.items():
        hands = 2*(hi-lo)
        old, new = (sum(row[key][i] for row in blocks) for i in (0, 1))
        deltas[key] = [(r[key][1]-r[key][0])/hands for r in blocks]
        out[key] = dict(hands=hands*len(blocks), old=old, new=new,
                       delta_bb100=(new-old)/(hands*len(blocks)),
                       interval95=metrics.interval(deltas[key]))
    paired = [late-early for early, late in zip(deltas["early"], deltas["late"], strict=True)]
    out["late_minus_early"] = dict(delta_bb100=sum(paired)/len(paired),
                                   interval95=metrics.interval(paired))
    return out


def audit():
    from eval import deep_report as report
    source = report.read(report.ROOT/"results.json")
    if not source.get("done") or report.ARMS != ("adaptive","large") or report.cm.BLOCK != 100:
        raise ValueError("Unexpected reference")
    signatures = {(a,n):report.signature(n,a) for a in report.ARMS for n in report.NAMES}
    seen, result = {}, {}
    for name in report.NAMES:
        batches = []
        for i in range(report.cm.BLOCKS):
            if any((p/"PAUSE").exists() for p in (OUT,report.ROOT,*list(OUT.parents)[:3])):
                raise SystemExit("Paused")
            checked = report.pair(name, i, signatures, seen)
            if checked is None:
                raise ValueError("Missing source block")
            totals = checked[0]
            rows = [report.read(report.ROOT/arm/name/f"block{i:03d}.json")["rows"]
                    for arm in report.ARMS]
            row = block(*rows, short=totals["timeouts"])
            for j, field in enumerate(("old","new")):
                if sum(row[k][j] for k in WINDOWS) != totals[field]:
                    raise ValueError("Mismatched audited returns")
            batches.append(row)
        full = summarize(batches)
        for field in ("hands", "old", "new"):
            if sum(full[k][field] for k in WINDOWS) != source[name][field]:
                raise ValueError("Reference totals changed")
        kept = [b for b in batches if not b["flagged"]]
        result[name] = {"all":full, "retained":summarize(kept) if kept else None}
    return result


if __name__=="__main__":
    results = audit()
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    text = json.dumps(results, indent=2, allow_nan=False)
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x", encoding="utf8") as f:
            f.write(text)
    print(text)
