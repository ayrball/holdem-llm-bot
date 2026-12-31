"""Validate both frozen policy histories before reporting block-level statistics."""
from collections import Counter

from eval import history_metrics as metrics
from eval.history_drift import inspect, OUT as REFERENCE

ARMS = ("adaptive", "large")


def check_pause(root, out):
    if any((p/"PAUSE").exists() for p in (root, REFERENCE, out, *list(out.parents)[:3])):
        raise SystemExit("Paused")


def validated(collect, out):
    from eval import deep_report as report
    check_pause(report.ROOT,out)
    source = report.read(report.ROOT/"results.json")
    reference = report.read(REFERENCE/"report.json")
    if (not source.get("done") or report.ARMS != ARMS or report.NAMES != ("cfr","wiz")
            or report.cm.BLOCKS != 500 or metrics.PAIR_SIZE != 2*report.cm.BLOCK):
        raise ValueError("Unexpected source protocol")
    signatures = {(a,n):report.signature(n,a) for n in report.NAMES for a in ARMS}
    seen = {}
    for name in report.NAMES:
        archive = reference[name]
        samples = {arm:[] for arm in ARMS}
        flags = []
        net = Counter()
        for i in range(report.cm.BLOCKS):
            check_pause(report.ROOT,out)
            pair = report.pair(name,i,signatures,seen)
            if pair is None:
                raise ValueError("Missing validated pair")
            totals = pair[0]
            rows = [report.read(report.ROOT/arm/name/f"block{i:03d}.json")["rows"] for arm in ARMS]
            block = inspect(*rows)
            if block["delta"] != totals["delta"] or block["opponent_changes"] != totals["opponent_first"]:
                raise ValueError("Paired ledger changed")
            flags.append(bool(block["events"] or totals["timeouts"]))
            for arm,field,hands in zip(ARMS,("old","new"),rows,strict=True):
                if len(hands)!=metrics.PAIR_SIZE or sum(h["chips"] for h in hands)!=totals[field]:
                    raise ValueError("Mismatch in matched hands")
                net[field] += totals[field]
                samples[arm].append(collect(hands))
            if (i+1)%100==0:
                print(name,i+1,"blocks verified",flush=True)
        if (sum(flags)!=archive["flagged_blocks"] or source[name]["hands"]!=len(flags)*metrics.PAIR_SIZE
                or any(net[k]!=source[name][k] for k in ("old","new"))):
            raise ValueError("Reference scope changed")
        yield name, archive, samples, flags, report.ROOT
