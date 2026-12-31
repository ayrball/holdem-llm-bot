"""Separate the cost of the call, remaining cards and subsequent play in recorded replays."""
from hashlib import sha256
from itertools import combinations
from pathlib import Path

import torch
from engine.deal import make_deal
from engine.hand import Hand, STREET_NAMES, V1G
from eval import check_raise_cost as source
from eval.cuda_equity import CudaEquity, IDS
from eval.hunl_progress import settle, winner

OUT = source.OUT.parent / "forecast_check_raise_breakdown01"
UNITS = 1980  # two times 990. Ties use exactly half the pot.


def pause():
    source.pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Paused before check-raise breakdown")


def replay(row, game, field, result):
    prefix = row["observed"].split("/")[:row["step"]]
    tokens = row[field].split("/")
    if prefix != tokens[:row["step"]] or (field=="called" and tokens[row["step"]]!="call"):
        raise ValueError("Wrong branch")
    for step,t in enumerate(tokens):
        if step == row["step"]:
            snap = game.snapshot(game.actor)
            if (snap.seat != row["seat"] or STREET_NAMES[snap.street]!=row["street"]
                    or snap.bounds.call_add!=row["price"] or snap.pot+row["price"]!=row["pot_if_called"]
                    or snap.stacks[snap.seat]-20000!=row["fold"]
                    or [m.token.split(":")[0] for m in snap.history[-3:]] not in
                    (["check","bet","raise"],["check","bet","allin"])
                    or snap.history[-3].street!=snap.street):
                raise ValueError("Wrong check-raise price")
        game.apply(t)
    if (not game.over or game.payoffs()[row["seat"]]!=row[result]
            or settle(row["deal"],row["seat"],row[field])!=row[result]):
        raise ValueError("Payout mismatch")
    return snap


def measure(row, gpu):
    seat = row["seat"]
    deal = make_deal(*map(int,row["deal"].split(":")))
    replay(row,Hand(deal,20000,V1G),"observed","actual")
    game = Hand(deal,20000,V1G)
    snap = replay(row,game,"called","call")
    pot, price = row["pot_if_called"],row["price"]
    known = (*deal.hole[seat],*deal.hole[1-seat],*snap.board)
    prefix = tuple(IDS[c] for c in known)
    unseen = [i for i in range(52) if i not in prefix]
    finishes = [prefix+tail for tail in combinations(unseen,9-len(prefix))]
    n = len(finishes)
    if n != {1:990,2:44,3:1}[snap.street]:
        raise ValueError("Board count mismatch")
    outcomes = gpu.compare(finishes)
    actual = prefix+tuple(sorted(IDS[c] for c in deal.deck[len(prefix):9]))
    sign = int(outcomes[finishes.index(actual)])
    if sign != winner(row["deal"])*(1-2*seat):
        raise ValueError("Wrong winner")
    wins,ties = int((outcomes>0).sum()),int((outcomes==0).sum())
    # Every amount below is relative to folding at the selected decision.
    average = (2*wins+ties)*(UNITS//(2*n))*pot - UNITS*price
    recorded = ((sign+1)*(pot//2)-price)*UNITS
    total = (row["call"]-row["fold"])*UNITS
    later = game.history[row["step"]+1:]
    if not any(m.add for m in later) and recorded!=total:
        raise ValueError("Chips changed without a later wager")
    if snap.street==3 and (average!=recorded or later):
        raise ValueError("Invalid river result")
    return dict(deal=row["deal"],seat=seat,action=row["action"],street=row["street"],
                wins=wins,ties=ties,boards=n,average=average,cards=recorded-average,
                later=total-recorded,total=total,later_wager=any(m.add for m in later))


def summarize(items):
    data = torch.tensor([[r[k] for k in ("average","cards","later","total")] for r in items],
                        dtype=torch.int64,device="cuda")
    if not torch.equal(data[:,:3].sum(1),data[:,3]):
        raise ValueError("Unbalanced decomposition")
    stats = {}
    for key in ("all","fold","call","raise","flop","turn","river"):
        selected = torch.tensor([key in ("all",r["action"],r["street"]) for r in items],device="cuda")
        group = data[selected]
        stats[key] = dict(hands=len(group),average_bb=float(group[:,0].sum())/(100*UNITS),
                          cards_bb=float(group[:,1].sum())/(100*UNITS),
                          later_bb=float(group[:,2].sum())/(100*UNITS),
                          total_bb=float(group[:,3].sum())/(100*UNITS),
                          later_changed=int((group[:,2]!=0).sum()))
    return stats


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    output = OUT/"report.json"
    if output.exists():
        print("Preserving existing report")
        return
    file = source.OUT/"report.json"
    src = source.f.deep.read(file)
    if (src["runner"]!=sha256(Path(source.__file__).read_bytes()).hexdigest()
            or src["source"]!=source.f.deep.read(source.f.ROOT/"forecast.json")["dataset"]
            or src["hands"]!=len(src["rows"]) or len({r["deal"] for r in src["rows"]})!=src["hands"]):
        raise ValueError("Incompatible replay set")
    items = []
    for row in src["rows"]:
        pause()
        items.append(measure(row,gpu))
    stats = summarize(items)
    for key in ("all","fold","call","raise"):
        original = src["summary"][key]
        value = original["actual_minus_fold"]["bb"]+original["call_minus_actual"]["bb"]
        if abs(value-stats[key]["total_bb"])>1e-8 or original["hands"]!=stats[key]["hands"]:
            raise ValueError("Different results from replay")
    pause()
    source.f.cm.publish(output,dict(source=sha256(file.read_bytes()).hexdigest(),units_per_chip=UNITS,
                                    comparisons=gpu.samples,summary=stats,rows=items))
    print(gpu.samples,stats)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with source.f.cm.lt.pc.writer_lock(OUT):
        run()
