"""Replay changed confirmation hands, then reconcile payments and paired swings on CUDA."""
import torch

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import large_refresh_losses as losses

source, pair = losses.source, losses.pair
OUT = source.OUT.parent / "deep02_payments01"


def pause():
    losses.pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Payment review paused")


def payments(row, spot):
    seat = row["seat"]
    deal = make_deal(*map(int, row["deal"].split(":")))
    game = Hand(deal, 20000, V1G)
    for token in row["actions"].split("/"):
        game.apply(token)
    net = row["chips"]
    if not game.over or game.payoffs()[seat] != net:
        raise ValueError("Replay payoff changed")
    amounts = [100, 50]
    for h in game.history:
        amounts[h.seat] += h.add
    refund = amounts[seat] - min(amounts)
    if net and abs(net) != min(amounts):
        raise ValueError("Matched amount mismatch")
    first = game.history[spot]
    own = [h for h in game.history[spot+1:] if h.seat == seat]
    before = [100, 50][seat] + sum(h.add for h in game.history[:spot] if h.seat == seat)
    immediate = first.add if first.seat == seat else 0
    same = sum(h.add for h in own if h.street == first.street)
    later = sum(h.add for h in own if h.street > first.street)
    if before + immediate + same + later - refund != min(amounts):
        raise ValueError("Payment components do not balance")
    return dict(before=before, immediate=immediate, same_street=same, later_streets=later,
                refund=refund, net=net, line=row["actions"])


def analyze(name, saved, reference):
    rows = []
    current = None
    for item in saved["changes"]:
        seed = int(item["deal"].split(":")[0])
        if current != seed:
            pause()
            current = seed
            block = pair.deep.read(source.OUT / f"{name}-{seed-source.SEED:02d}.json")
            if block["header"] != dict(seed=seed, opponent=name, signature=reference["signature"]):
                raise ValueError("Block mismatch")
        old, new = ([r for r in block["rows"][a] if (r["deal"],r["seat"]) == (item["deal"],item["seat"])]
                    for a in pair.ARMS)
        if len(old) != 1 or len(new) != 1:
            raise ValueError("Missing or duplicate hand")
        if source.review.change(old[0], new[0], item["history_changed_before"]) != item:
            raise ValueError("Unmatched decision")
        spot = len(item["prefix"].split("/")) if item["prefix"] else 0
        a, b = payments(old[0], spot), payments(new[0], spot)
        if a["before"] != b["before"]:
            raise ValueError("Common history changed")
        rows.append(dict(item, baseline=a, candidate=b))

    def vector(fn):
        return torch.tensor([fn(r) for r in rows], device="cuda", dtype=torch.int64)

    delta = vector(lambda r: r["delta"])
    net = vector(lambda r: r["new_chips"])
    if (int(delta.sum()) != saved["net_change"] or
            int(-delta[delta < 0].sum()) != reference[name]["paired"]["lost_chips"]):
        raise ValueError("Paired decline mismatch")
    def summarize(select):
        mask = vector(select).bool()
        worse = mask & (delta < 0)
        lost = worse & (net < 0)
        def paid(key):
            return int(vector(lambda r: r["candidate"][key])[lost].sum())
        parts = {k: paid(k) for k in ("before","immediate","same_street","later_streets")}
        if paid("refund") or sum(parts.values()) != int(-net[lost].sum()):
            raise ValueError("Lost chips do not match payments")
        return dict(changed=int(mask.sum()), worse=int(worse.sum()), decline=int(-delta[worse].sum()),
                    better=int((mask & (delta > 0)).sum()), delta=int(delta[mask].sum()),
                    worse_and_lost=int(lost.sum()), loss_payments=parts)

    streets = {k:summarize(lambda r: r["street"] == k) for k in ("preflop","flop","turn","river")}
    if sum(s["changed"] for s in streets.values()) != len(rows):
        raise ValueError("Unknown street")
    return dict(all=summarize(lambda r: True), by_street=streets,
                opponent_first=summarize(lambda r: r["actor"] == "opponent"),
                unchanged_history=summarize(lambda r: not r["history_changed_before"]),
                rows=sorted(rows, key=lambda r: r["delta"]))


def run():
    pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    review = pair.deep.read(source.OUT / "review.json")
    ref = pair.deep.read(losses.OUT / "report.json")
    if review["source"] != ref["signature"] or review["seed"] != ref["seed"] or ref["seed"] != source.SEED:
        raise ValueError("Wrong source")
    result = dict(seed=source.SEED, signature=ref["signature"], gpu=torch.cuda.get_device_name())
    for name in pair.deep.NAMES:
        result[name] = analyze(name, review[name], ref)
        print(name, {k:v for k,v in result[name].items() if k != "rows"}, flush=True)
    pause()
    path = OUT / "report.json"
    if path.exists():
        if pair.deep.read(path) != result:
            raise ValueError("Preserve previous payment report")
    else:
        pair.cm.publish(path, result)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with pair.cm.lt.pc.writer_lock(OUT):
        run()
