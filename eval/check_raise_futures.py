"""Resample unseen cards and later decisions without updating either policy."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import torch
from engine.deal import Deal, make_deal
from engine.hand import Hand, V1G
from eval import check_raise_breakdown as parts
from eval.cuda_equity import CudaEquity, IDS

source, f = parts.source, parts.source.f
ROOT = source.OUT.parent / "forecast_check_raise_futures01"
SEED, DRAWS = 3204000000, 128


def pause():
    parts.pause()
    if (ROOT/"PAUSE").exists():
        raise SystemExit("Paused before another continuation batch")


def redraw(row,draw):
    d = make_deal(*map(int,row["deal"].split(":")))
    prefix = d.deck[:{"flop":7,"turn":8}[row["street"]]]
    # Deleting known cards from an independent uniform shuffle leaves a uniform suffix.
    shuffle = make_deal(SEED, draw).deck
    deck = prefix + tuple(c for c in shuffle if c not in prefix)
    return Deal(f"continuation/{SEED}/{draw}",deck)


def simulate(row, ordinal, bot, rival, stream, gpu):
    prefix = row["called"].split("/")[:row["step"]+1]
    if prefix[-1]!="call":
        raise ValueError("Expected call")
    seat = row["seat"]
    before = gpu.samples
    boards, outcomes = [], []
    for iteration in range(DRAWS):
        if iteration%16==0:
            pause()
        draw = ordinal*DRAWS+iteration
        d = redraw(row,draw)
        game = Hand(d,20000,V1G,action_key=f"new-actions/{SEED}/{draw}")
        for token in prefix:
            game.apply(token)
        if (game.history[-1].seat!=seat or game.history[-1].add!=row["price"]
                or game.history[-1].pot_after!=row["pot_if_called"]):
            raise ValueError("Wrong decision prefix")
        while not game.over:
            s = game.snapshot(game.actor)
            if game.actor==seat:
                mix,_ = bot.decide(s,"calibrated")
                token = f.cm.riverlab.pick(mix,game.rng_u())
            else:
                token,_ = rival.act(s,stream,bot.profile.n+1,game.rng_u())
            game.apply(token)
        boards.append([IDS[c] for c in (*d.hole[seat],*d.hole[1-seat],*d.deck[4:9])])
        paid = [blind+sum(h.add for h in game.history if h.seat==p) for p,blind in enumerate((100,50))]
        last = game.history[-1]
        fold = (1 if last.seat!=seat else -1) if last.token=="fold" else 0
        if sum(game.payoffs()) or (not fold and paid[0]!=paid[1]):
            raise ValueError("Inconsistent chip ledger")
        outcomes.append([game.payoffs()[seat],min(paid),fold])
    signs = torch.as_tensor(gpu.compare(boards),device="cuda",dtype=torch.long)
    net,paid,fold = torch.tensor(outcomes,device="cuda").T
    if not torch.equal(net,torch.where(fold!=0,fold,signs)*paid):
        raise ValueError("GPU settlement mismatch")
    check = signs*(row["pot_if_called"]//2)
    return dict(deal=row["deal"],ordinal=ordinal,comparisons=gpu.samples-before,
                gain=(net-row["fold"]).tolist(),effect=(net-check).tolist())


def collect(entries, gpu):
    bot = f.lp.restore(f.deep.baseline(),3)
    pending = {(r["deal"],r["seat"]):(i,r) for i,r in enumerate(entries) if r["street"]!="river"}
    with (closing(f.cm.opponent("cfr")) as rival,
          patch.object(f.cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(f.cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for b in range(f.BLOCKS):
            pause()
            batch = f.deep.read(f.ROOT/f"cfr-{b:02d}.json")
            f.verify(batch,"cfr",b)
            bot.reset()
            rival.reset()
            for j,hand in enumerate(batch["rows"]):
                stream = f"leg{j%2}"
                bot.start(stream)
                if hand["prior_hands"]!=bot.profile.n:
                    raise ValueError("History drift")
                match = pending.pop((hand["deal"],hand["seat"]),None)
                if match:
                    i,row = match
                    if row["observed"]!=hand["actions"] or b!=row["block"]:
                        raise ValueError("Unmatched public history")
                    path = ROOT/f"spot-{i:02d}.json"
                    if not path.exists():
                        result = simulate(row,i,bot,rival,stream,gpu)
                        f.cm.publish(path,result)
                # Never add a simulated branch to the actual public history.
                bot.observe(hand["actions"],1-hand["seat"])
            print(b+1,"/",f.BLOCKS,"blocks,",len(pending),"spots left",flush=True)
    if pending:
        raise ValueError("Missing decisions")


def summarize(entries, exact):
    samples,comparisons = [],0
    for i,(row,ref) in enumerate(zip(entries,exact,strict=True)):
        if (row["deal"],row["seat"])!=(ref["deal"],ref["seat"]):
            raise ValueError("Wrong exact expectation")
        if row["street"]=="river":
            if ref["average"]!=parts.UNITS*(row["call"]-row["fold"]):
                raise ValueError("River call did not close")
            gain,effect = [row["call"]-row["fold"]]*DRAWS,[0]*DRAWS
        else:
            sample = f.deep.read(ROOT/f"spot-{i:02d}.json")
            gain,effect = sample["gain"],sample["effect"]
            if (sample["deal"]!=row["deal"] or sample["ordinal"]!=i or len(gain)!=DRAWS
                    or len(effect)!=DRAWS or sample["comparisons"]<DRAWS):
                raise ValueError("Incomplete resampling")
            comparisons += sample["comparisons"]
        samples.append([gain,effect,[ref["average"]]*DRAWS])
    values = torch.tensor(samples,device="cuda",dtype=torch.float64)
    raw,later,exact_units = values.unbind(1)
    adjusted = later+exact_units/parts.UNITS
    def stats(values):
        # Standard errors concern simulation noise for this fixed set of hands only.
        return dict(bb=float(values.mean()),simulation_se_bb=float(values.std()/DRAWS**.5))
    result = {}
    for key in ("all","fold","call","raise","flop","turn","river"):
        mask = torch.tensor([key in ("all",r["action"],r["street"]) for r in entries],device="cuda")
        result[key] = dict(hands=int(mask.sum()),**{
            label:stats(item[mask].sum(0)/100)
            for label,item in (("raw",raw),("later",later),("adjusted",adjusted))})
    return dict(comparisons=comparisons,continuations=DRAWS*sum(r["street"]!="river" for r in entries),
                scores=result)


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    cfg = f.deep.read(f.ROOT/"config.json")
    if cfg!=f.config():
        raise ValueError("Changed policy")
    src, check = source.OUT/"report.json",parts.OUT/"report.json"
    base,exact = f.deep.read(src),f.deep.read(check)
    digest = sha256()
    for name in f.deep.NAMES:
        for i in range(f.BLOCKS):
            digest.update(sha256((f.ROOT/f"{name}-{i:02d}.json").read_bytes()).digest())
    if digest.hexdigest()!=base["source"] or exact["source"]!=sha256(src.read_bytes()).hexdigest():
        raise ValueError("Changed histories")
    inputs = dict(config=cfg,seed=SEED,draws=DRAWS,runner=sha256(Path(__file__).read_bytes()).hexdigest(),
                  audit=sha256(check.read_bytes()).hexdigest())
    plan = ROOT/"inputs.json"
    if plan.exists():
        if inputs!=f.deep.read(plan):
            raise ValueError("Changed experiment")
    else:
        f.cm.publish(plan,inputs)
    out = ROOT/"report.json"
    if out.exists():
        print("Preserving completed report")
        return
    collect(base["rows"],gpu)
    pause()
    result = summarize(base["rows"],exact["rows"])
    if f.config()!=cfg:
        raise ValueError("Policy changed during validation")
    f.cm.publish(out,result)
    print(result)


if __name__=="__main__":
    ROOT.mkdir(parents=True,exist_ok=True)
    with f.cm.lt.pc.writer_lock(ROOT):
        run()
