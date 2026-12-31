"""CUDA loss diagnostics on frozen paired results. Does not produce training examples."""
from collections import defaultdict

import torch
from eval import large_refresh_confirm as source

pair = source.pair
OUT = source.OUT.parent / "deep02_losses01"


def pause():
    pair.refresh.check_pause()
    if any((folder / "PAUSE").exists() for folder in (source.OUT, OUT)):
        raise SystemExit("Loss review paused")


def describe(row):
    trace = pair.decisions(row["actions"])
    seat, net = row["seat"], row["chips"]
    first = next((d for d in trace if d["actor"] == seat and d["street"] and d["call"]
                  and 2*(d["prior"]+d["call"]) >= 2000), None)
    # Counterfactual fold gives up exactly the amount already invested.
    if first:
        reply = {"fold": 1, "call": 2, "raise": 3, "allin": 3}[first["kind"]]
        gain = net + first["prior"]
        if reply == 1 and gain:
            raise ValueError("Inconsistent fold payoff")
    else:
        reply, gain = 0, 0
    last = trace[-1]
    closes = last["street"] == 3 and last["actor"] == seat and last["kind"] == "call"
    call_gain = net + last["prior"] if closes else 0
    if closes and (last["call"] <= 0 or (net < 0 and call_gain != -last["call"])):
        raise ValueError("Inconsistent closing price")
    return [net, reply, gain, int(closes), call_gain]


def stats(values, expected):
    net, reply, gain, closes, call_gain = values.T
    losses = net < 0
    if (net.numel() != expected["hands"] or int(losses.sum()) != expected["losses"]
            or int(net.sum()) != expected["net"] or int((net > 0).sum()) != expected["wins"]):
        raise ValueError("Results differ from confirmation")
    def group(mask, delta):
        return dict(hands=int(mask.sum()), losses=int((mask & losses).sum()),
                    gross_lost=int(-net[mask & losses].sum()), net=int(net[mask].sum()),
                    vs_fold=int(delta[mask].sum()))
    groups = {label: group(reply == i, gain) for i, label in enumerate(
        ("no_large_wager_faced", "fold", "call", "raise"))}
    if sum(g["losses"] for g in groups.values()) != expected["losses"]:
        raise ValueError("Unclassified losses")
    large = net <= -5000
    return dict(first_large_reply=groups, closing_river_calls=group(closes.bool(), call_gain),
                gross_lost=int(-net[losses].sum()), lost_50bb_or_more=int(large.sum()),
                gross_lost_50bb_or_more=int(-net[large].sum()), full_losses=int((net == -20000).sum()))


def analyze(name, report, review):
    by_arm = defaultdict(list)
    differences = []
    for i in range(source.BLOCKS):
        pause()
        doc = pair.deep.read(source.OUT / f"{name}-{i:02d}.json")
        if doc["header"] != dict(seed=source.SEED+i, opponent=name, signature=report["signature"]):
            raise ValueError("Unexpected confirmation block")
        rows = doc["rows"]
        if any(len(rows[a]) != 2*pair.cm.BLOCK for a in pair.ARMS):
            raise ValueError("Truncated block")
        earlier = [False, False]
        for j, (a, b) in enumerate(zip(*(rows[k] for k in pair.ARMS), strict=True)):
            if (a["deal"], a["seat"]) != (b["deal"], b["seat"]):
                raise ValueError("Missing pair")
            for arm, r in zip(pair.ARMS, (a, b)):
                by_arm[arm].append(describe(r))
            if a["actions"] != b["actions"]:
                differences.append(source.review.change(a, b, earlier[j%2]))
                earlier[j%2] = True
    if differences != review[name]["changes"]:
        raise ValueError("Changed sequences differ from reviewed hands")
    data = torch.tensor([by_arm[a] for a in pair.ARMS], device="cuda", dtype=torch.int64)
    out = {arm: stats(v, report[name]["models"][arm]) for arm, v in zip(pair.ARMS, data)}
    change = data[1, :, 0] - data[0, :, 0]
    if int(change.sum()) != review[name]["net_change"]:
        raise ValueError("Net difference mismatch")
    out["paired"] = dict(better=int((change > 0).sum()), worse=int((change < 0).sum()),
                         gained_chips=int(change[change > 0].sum()), lost_chips=int(-change[change < 0].sum()))
    return out


def run():
    pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    report = pair.deep.read(source.OUT / "report.json")
    review = pair.deep.read(source.OUT / "review.json")
    if report["signature"] != review["source"] or report["seed"] != review["seed"] or report["seed"] != source.SEED:
        raise ValueError("Incompatible inputs")
    result = dict(gpu=torch.cuda.get_device_name(), seed=source.SEED, signature=report["signature"])
    for name in pair.deep.NAMES:
        result[name] = analyze(name, report, review)
        print(name, result[name], flush=True)
    pause()
    path = OUT / "report.json"
    if not path.exists():
        pair.cm.publish(path, result)
    elif pair.deep.read(path) != result:
        raise ValueError("Preserve existing report")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with pair.cm.lt.pc.writer_lock(OUT):
        run()
