"""Compare the source review's early-call amounts with CUDA and PokerKit."""
import json
from pathlib import Path
import subprocess

import torch
from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import check_raise_cost as audit
from eval.cuda_equity import CudaEquity, IDS


def project(records):
    src = (Path(__file__).parents[1]/"web/app.js").read_text(encoding="utf8")
    def section(start,end):
        i = src.index(start)
        return src[i:src.index(end,i)]
    js = "\n".join([
        "'use strict';",
        section("const streets =", "const percent ="),
        section("function reviewTimeline(", "function nextCardChoices("),
        section("function endedByFold(", "function replayBounds("),
        section("function savedSettlement(", "function savedSettlementNote("),
        section("function laterCallFacts(", "function closingCall("),
        """
        const records=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const values=records.flatMap((h,index)=>{
          const frames=reviewTimeline(h),s=savedSettlement(h,frames);
          const entries=laterCallFacts(h,frames,s);
          const html=laterCallPanel(h,frames,s);
          const steps=[...html.matchAll(/data-later-step="([0-9]+)"/g)].map(a=>Number(a[1]));
          if (steps.length!==entries.length || (!entries.length && html)) throw Error('Wrong links');
          if (endedByFold(h) && html.includes('Net without later bets')) throw Error('Private cards');
          return entries.map((e,i)=>[index,steps[i],e.street,e.price,e.after,e.paid,e.refund,
            e.fold,e.net,e.change,e.check??99999,e.later??99999]);
        });
        process.stdout.write(JSON.stringify(values));
        """
    ])
    output = subprocess.run(["node","-e",js],input=json.dumps(records),text=True,check=True,
                            capture_output=True,timeout=45)
    return json.loads(output.stdout)


def examples():
    for r in audit.f.deep.read(audit.OUT/"report.json")["rows"]:
        yield make_deal(*map(int,r["deal"].split(":"))),r["seat"],r["called"]
    # Include an uncalled raise, two matched calls, a closing all-in and a free river.
    for i in range(64):
        deal = make_deal(3203000000,i)
        for line in ("bet:400/call/check/check/bet:925/call",
                     "bet:400/call/bet:1100/call/check/check",
                     "check/bet:300/call/check/bet:850/call/bet:2350/fold",
                     "bet:400/call/bet:1100/raise:2500/fold",
                     "bet:400/call/check/check/check/check",
                     "bet:400/call/allin:19500/call",
                     "check/bet:300/raise:900/call/check/check/check/bet:100/fold"):
            for seat in (0,1):
                yield deal,seat,"call/check/"+line


def run():
    audit.pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    records, deck, reference, finals = [], [], [], []
    invalid = 0
    for i,(deal,seat,line) in enumerate(examples()):
        if i%100==0:
            audit.pause()
        game = Hand(deal,20000,V1G)
        spots = []
        history = []
        for j,t in enumerate(line.split("/")):
            before = game.state.stacks[seat]
            m = game.apply(t)
            history.append(dict(street=m.street,seat=m.seat,token=t,add=m.add))
            if m.seat==seat and t=="call" and m.street in (1,2) and not game.over:
                spots.append([j,m.street,m.add,20000-before])
        paid = [blind+sum(a.add for a in game.history if a.seat==p) for p,blind in enumerate((100,50))]
        net,matched = game.payoffs()[seat],min(paid)
        folded = line.endswith("/fold")
        deck.append([IDS[c] for c in (*deal.hole[seat],*deal.hole[1-seat],*deal.deck[4:9])])
        finals.append([int(folded),net,matched])
        record = dict(seat=seat,history=history,hole=deal.hole[seat],board=game.board,
                      villain=[] if folded else deal.hole[1-seat],over=True,profit=net,pot=2*matched)
        for j,street,price,prior in spots:
            reference.append([len(records),j,street,price,prior,i,paid[seat]-matched])
        records.append(record)
        if spots:
            for patch in (dict(returned=99999),dict(pot=2*matched+1),dict(history=history[:-1])):
                records.append(dict(record,**patch))
                invalid += 1
    signs = torch.as_tensor(gpu.compare(deck),device="cuda",dtype=torch.long)
    folded,net,matched = torch.tensor(finals,device="cuda").T
    if ((1-folded)*(net-signs*matched)).any():
        raise ValueError("GPU payoff differs from PokerKit")
    index,step,street,price,prior,source,refund = torch.tensor(reference,device="cuda").T
    cut = prior+price
    later_paid = matched[source]-cut
    actual = net[source]
    check = signs[source]*cut
    hidden = folded[source].bool()
    expected = torch.stack([index,step,street,price,2*cut,later_paid,refund,-prior,actual,actual+prior,
                            check.masked_fill(hidden,99999),(actual-check).masked_fill(hidden,99999)],1)
    audit.pause()
    seen = torch.tensor(project(records),device="cuda")
    if not torch.equal(expected,seen):
        raise ValueError(f"Different early-call results: {expected.shape} versus {seen.shape}")
    print(gpu.samples,"lines,",invalid,"damaged copies,",len(seen),"calls,",int(hidden.sum()),
          "before folds,",int((refund>0).sum()),"with refunds,",int(((actual==0)&~hidden).sum()),"split")


if __name__=="__main__":
    run()
