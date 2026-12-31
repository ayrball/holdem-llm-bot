"""One decision per recorded hand. Replay a call and a fold without changing later histories."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import torch
from engine.deal import make_deal
from engine.hand import Hand, STREET_NAMES, V1G
from eval import forecast_deals as f
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = f.ROOT.parent / "forecast_check_raise01"


def pause():
    f.pause()
    if (OUT/"PAUSE").exists():
        raise SystemExit("Paused check-raise analysis")


def qualifying(row):
    line = row["actions"]
    trace = decisions(line)
    for k,d in enumerate(trace):
        if (k>=3 and d["actor"]==row["seat"] and d["street"] and d["call"]
                and trace[k-3]["street"]==d["street"] and trace[k-3]["kind"]=="check"
                and trace[k-1]["kind"] in ("raise","allin")
                and 2*(d["prior"]+d["call"])>=f.lp.BIG_POT):
            yield k,d


def branch(row, bot, rival, stream, index, move):
    key, seat = row["deal"], row["seat"]
    deal = make_deal(*map(int,key.split(":")))
    game = Hand(deal,20000,V1G,action_key=f"hunl01/{key}/{seat}")
    tokens = row["actions"].split("/")
    while not game.over:
        pos = len(game.history)
        s = game.snapshot(game.actor)
        if pos==index and move:
            if s.seat!=seat or move not in s.legal:
                raise ValueError("Invalid alternative")
            token = move
        elif s.seat==seat:
            mix,_ = bot.decide(s,"calibrated")
            token = f.cm.riverlab.pick(mix,game.rng_u())
        else:
            token,_ = rival.act(s,stream,row["prior_hands"]+1,game.rng_u())
        if (not move or pos<index) and token!=tokens[pos]:
            raise ValueError("Changed original decisions")
        game.apply(token)
    net = game.payoffs()[seat]
    if net!=settle(key,seat,game.canon_prefix()):
        raise ValueError("Settlement mismatch")
    if not move and (net!=row["chips"] or game.canon_prefix()!=row["actions"]):
        raise ValueError("Replay differs from archived hand")
    return net,game.canon_prefix()


def analyze(bot, rival):
    entries = []
    count = 0
    for block in range(f.BLOCKS):
        pause()
        batch = f.deep.read(f.ROOT / f"cfr-{block:02d}.json")
        f.verify(batch,"cfr",block)
        bot.reset()
        rival.reset()
        for j,row in enumerate(batch["rows"]):
            stream = f"leg{j%2}"
            bot.start(stream)
            if bot.profile.n!=row["prior_hands"]:
                raise ValueError("Leaked future actions")
            spots = list(qualifying(row)) if bot.profile.n>=4 else []
            count += len(spots)
            if spots:
                k,d = spots[0]
                actual,_ = branch(row,bot,rival,stream,k,None)
                fold,_ = branch(row,bot,rival,stream,k,"fold")
                call,line = branch(row,bot,rival,stream,k,"call")
                action = d["kind"] if d["kind"] in ("fold","call") else "raise"
                if (fold!=-d["prior"] or (action=="call" and actual!=call)
                        or (action=="fold" and actual!=fold)):
                    raise ValueError("Invalid action value")
                entries.append(dict(block=block,deal=row["deal"],seat=row["seat"],step=k,
                                    street=STREET_NAMES[d["street"]],action=action,
                                    pot_if_called=2*(d["prior"]+d["call"]),price=d["call"],
                                    actual=actual,fold=fold,call=call,observed=row["actions"],called=line))
            # Only the actual public line updates the profile. CFR-NLHE is stateless.
            bot.observe(row["actions"],1-row["seat"])
    return count, entries


def summarize(entries):
    # Net over the recorded sample, in BB. Hold the two seat rotations together.
    data = torch.tensor([[r["block"],r["actual"],r["fold"],r["call"]] for r in entries],
                        device="cuda",dtype=torch.float64)
    ids = torch.randint(f.BLOCKS,(5000,f.BLOCKS),device="cuda",
                        generator=torch.Generator(device="cuda").manual_seed(3202001))
    results = {}
    for group in ("fold","call","raise","all"):
        mask = torch.tensor([group=="all" or r["action"]==group for r in entries],device="cuda")
        if not mask.any():
            continue
        block,actual,fold,call = data[mask].T
        delta = torch.stack([actual-fold,call-actual],dim=1)/100
        sums = data.new_zeros((f.BLOCKS,2))
        sums.index_add_(0,block.long(),delta)
        bounds = torch.quantile(sums[ids].sum(1),data.new_tensor([.025,.975]),dim=0)
        results[group] = dict(hands=len(block),active_blocks=int(torch.unique(block).numel()))
        for j,label in enumerate(("actual_minus_fold","call_minus_actual")):
            results[group][label] = dict(bb=float(sums[:,j].sum()),interval95=bounds[:,j].tolist(),
                                         better=int((delta[:,j]>0).sum()),worse=int((delta[:,j]<0).sum()))
    return results


def run():
    pause()
    torch.set_num_threads(1)
    gpu = f.cm.CudaEquity()
    path = OUT/"report.json"
    if path.exists():
        print("Preserving finished report")
        return
    cfg = f.deep.read(f.ROOT/"config.json")
    if f.config()!=cfg or not (f.ROOT/"complete.json").exists():
        raise ValueError("Changed or incomplete sessions")
    digest = sha256()
    for name in f.deep.NAMES:
        for i in range(f.BLOCKS):
            digest.update(sha256((f.ROOT/f"{name}-{i:02d}.json").read_bytes()).digest())
    if digest.hexdigest()!=f.deep.read(f.ROOT/"forecast.json")["dataset"]:
        raise ValueError("Changed forecast data")
    bot = f.lp.restore(f.deep.baseline(),3)
    with (closing(f.cm.opponent("cfr")) as rival,
          patch.object(f.cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(f.cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        count,entries = analyze(bot,rival)
    if count!=82 or not gpu.samples or cfg!=f.config():
        raise ValueError("Incomplete or changed comparison")
    summary = summarize(entries)
    pause()
    f.cm.publish(path,dict(source=digest.hexdigest(),gpu=cfg["gpu"],runner=sha256(Path(__file__).read_bytes()).hexdigest(),
                           decisions=count,hands=len(entries),comparisons=gpu.samples,summary=summary,rows=entries))
    print(count,len(entries),gpu.samples,summary)


if __name__ == "__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with f.cm.lt.pc.writer_lock(OUT):
        run()
