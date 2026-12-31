"""Validation-only paired experiment. See docs/LARGE_POTS.md for the fixed design."""
from contextlib import closing
import hashlib
from pathlib import Path
from unittest.mock import patch

import torch

from eval import deep_match as deep
from eval.cycle_report import check, interval
from eval.loss_audit import decisions
from learning import large_pot as lp

cm = deep.cm
ROOT = deep.ROOT.parent / "flop_pair01"
SEED = 3059000000
BLOCKS = 12
ARMS = ("control", "skip")


def target(street, pot_after_call):
    return street == 1 and 1000 <= pot_after_call < 2000


class SkipFlop(lp.Specialist):
    """Keep the adaptive baseline on the selected flop decisions alone."""

    def decide(self, s, arm):
        if target(s.street, s.pot + s.bounds.call_add):
            return self.base.decide(s, arm)
        return super().decide(s, arm)


def paused():
    return any((d / "PAUSE").exists() for d in (ROOT, *list(ROOT.parents)[:3]))


def check_pause():
    if paused():
        raise SystemExit("Paused before publishing another pair")


def signature(name):
    original = deep.signature(name, "large")
    if original != deep.read(deep.ROOT / "large" / name / "block000.json")["signature"]:
        raise ValueError("The original large policy changed")
    digest = hashlib.sha256(original.encode())
    for path in [Path(__file__), Path(__file__).with_name("cycle_report.py"),
                 Path(__file__).with_name("loss_audit.py"), Path(__file__).with_name("wiz_cycle.py")]:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def origin(a, b):
    """Classify the first different action when previous hands match."""
    if a["actions"] == b["actions"]:
        if a["chips"] != b["chips"]:
            raise ValueError("Payoffs disagree on an identical hand")
        return "same"
    for decision, left, right in zip(decisions(a["actions"]), a["actions"].split("/"), b["actions"].split("/")):
        if left == right:
            continue
        if decision["actor"] != a["seat"]:
            return "opponent"
        if a["prior_hands"] < 4 or not target(decision["street"], 2*(decision["prior"] + decision["call"])):
            raise ValueError("Unexpected first change outside the experiment")
        return "target"
    raise ValueError("Incomplete action history")


def expected_deals(seed):
    keys = []
    for d in cm.deals(seed, cm.BLOCK, cm.BLOCKED):
        group = cm.flop_class("".join(d.flop))
        if group in cm.BLOCKED or cm.split_for(group) != "validation":
            raise ValueError("Unexpected flop class")
        keys.append(d.deal_key)
    return keys


def audit(rows, seed):
    keys = expected_deals(seed)
    for arm in ARMS:
        check(rows[arm], seed, [arm])
    diverged = [False, False]
    first = {"target": 0, "opponent": 0}
    result = dict(control=0, skip=0, changed=0, short=0)
    for j, (a, b) in enumerate(zip(rows["control"], rows["skip"], strict=True)):
        i, leg = divmod(j, 2)
        for arm, r in zip(ARMS, (a, b)):
            if (r["deal"], r["seat"], r["prior_hands"]) != (keys[i], (i+leg)%2, i):
                raise ValueError("Deal order, seat or history mismatch")
            result[arm] += r["chips"]
            result["short"] += sum(n for k, n in r["sources"].items() if k.endswith(":short"))
        if a["actions"] == b["actions"]:
            if a["chips"] != b["chips"]:
                raise ValueError("Payoff mismatch")
            continue
        result["changed"] += 1
        if not diverged[leg]:
            first[origin(a, b)] += 1
            diverged[leg] = True
    return dict(result, first=first, delta=result["skip"]-result["control"])


def summarize(stats):
    n = len(stats)*cm.BLOCK*2
    clean = [r for r in stats if not r["short"] and not r["first"]["opponent"]]
    return dict(hands_per_policy=n, changed=sum(r["changed"] for r in stats),
                blocks=len(stats), clean_blocks=len(clean),
                first={k:sum(r["first"][k] for r in stats) for k in ("target", "opponent")},
                short=sum(r["short"] for r in stats),
                bb100={k:sum(r[k] for r in stats)/n for k in (*ARMS,"delta")},
                interval95=interval([r["delta"]/(cm.BLOCK*2) for r in stats]),
                clean_delta=sum(r["delta"] for r in clean)/(len(clean)*cm.BLOCK*2) if clean else None)


def run():
    check_pause()
    torch.set_num_threads(1)
    ROOT.mkdir(exist_ok=True)
    with cm.lt.pc.writer_lock(ROOT):
        gpu = cm.CudaEquity()
        report = {}
        for name in deep.NAMES:
            check_pause()
            sig = signature(name)
            stats = []
            folder = ROOT/name
            folder.mkdir(exist_ok=True)
            control = lp.restore(deep.baseline(), 3)
            models = {"control": control, "skip": SkipFlop(deep.baseline(), control.net)}
            with (closing(cm.opponent(name)) as rival,
                  patch.object(cm.riverlab, "random_hand_equity", gpu.equity),
                  patch.object(cm.riverlab, "cannot_lose", gpu.cannot_lose)):
                for i in range(BLOCKS):
                    check_pause()
                    seed = SEED+i
                    path = folder / f"pair{i:02d}.json"
                    header = dict(opponent=name, seed=seed, signature=sig)
                    if path.exists():
                        doc = deep.read(path)
                        if any(doc[k] != v for k, v in header.items()):
                            raise ValueError("Existing pair has different inputs")
                        result = audit(doc["rows"], seed)
                    else:
                        rows = {}
                        # Reverse the order on alternate blocks to balance runtime effects.
                        for arm in (ARMS if i%2 == 0 else ARMS[::-1]):
                            check_pause()
                            rows[arm] = deep.pm.block(seed, models[arm], rival, arm)
                        result = audit(rows, seed)
                        check_pause()
                        cm.publish(path, dict(header, rows=rows))
                    stats.append(result)
                    print(name, i+1, "of", BLOCKS, result, flush=True)
            if signature(name) != sig:
                raise RuntimeError("Policy or audit changed during the pilot")
            report[name] = summarize(stats)
        check_pause()
        cm.publish(ROOT / "report.json", report)
        print(report)


if __name__ == "__main__":
    run()

