"""Validate saved check-raise filters and replay positions against PokerKit and CUDA."""
import json
from pathlib import Path
import subprocess

import torch
from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import forecast_deals as archive
from eval.cuda_equity import CudaEquity, IDS


def projection(records):
    source = (Path(__file__).parents[1] / "web/app.js").read_text(encoding="utf8")
    def section(start, end):
        idx = source.index(start)
        return source[idx:source.index(end, idx)]
    script = "\n".join([
        "'use strict';",
        section("const defaultReviewFilters", "function nextCardChoices("),
        section("function savedSettlement(", "function savedSettlementNote("),
        section("function endedByFold(", "function replayBounds("),
        section("function wagerResponses(", "function replyLimits("),
        section("function replyReplays(", "function replyPrice("),
        """
        const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const rows=reviewRows(hands,defaultReviewFilters);
        const recent=(wager,response='any',afterCall='0')=>{
          const selected=reviewRows(hands,{...defaultReviewFilters,wager,response,afterCall});
          return new Set(selected.flatMap(r=>r.matches.map(step=>r.index+'/'+step)));
        };
        const recentFilters=[recent('checkraise'),recent('checkraise','raise'),
          recent('facingCheckRaise'),recent('facingCheckRaise','call'),
          recent('facingCheckRaise','fold'),recent('facingCheckRaise','raise'),
          recent('facingCheckRaise','any','20')];
        const out=[];
        for (const [side,name] of ['you','opponent'].entries()) {
          const {events,verified}=wagerResponses(rows,name);
          if (verified!==rows.length) throw Error('Dropped a replay');
          const ids=(kind,minimum,action='any',street='any')=>{
            const selected=filterReplies(events,street,kind,minimum);
            const queue=replyReplays(rows,selected,'all',action);
            return new Set(queue.flatMap(r=>r.matches.map(step=>r.index+'/'+step)));
          };
          const filters=[ids('open','0'),ids('allin','0'),ids('any','under20'),ids('any','20'),
            ids('checkraise','0'),ids('checkraise','under20'),ids('checkraise','20'),
            ids('checkraise','0','raise'),ids('checkraise','0','any','3'),
            ids('facingCheckRaise','0'),ids('facingCheckRaise','under20'),
            ids('facingCheckRaise','20'),ids('facingCheckRaise','0','raise'),...recentFilters];
          for (const e of events) out.push([side,e.index,e.step,e.street,e.after,
            ...filters.map(set=>Number(set.has(e.index+'/'+e.step)))]);
        }
        process.stdout.write(JSON.stringify(out));
        """
    ])
    result = subprocess.run(["node","-e",script],input=json.dumps(records),capture_output=True,
                            text=True,check=True,timeout=45)
    return json.loads(result.stdout)


def evaluate(rows, gpu):
    records, expected, showdowns, stakes = [], [[],[]], [], []
    for index,r in enumerate(rows):
        if index % 100 == 0:
            archive.pause()
        seat = r["seat"]
        deal = make_deal(*map(int,r["deal"].split(":")))
        game = Hand(deal,20000,V1G)
        street_steps = []
        history = []
        for step,t in enumerate(r["actions"].split("/")):
            if not street_steps or street_steps[-1][0] != game.street:
                street_steps = []
            actor, street = game.actor, game.street
            b = game.bounds()
            if street and b.call_add:
                side = int(actor!=seat)
                after = game.state.total_pot_amount + b.call_add
                checked = len(street_steps)==2 and street_steps[0][1]=="check"
                facing = len(street_steps)==3 and street_steps[0][1]=="check"
                raised = t not in ("call","fold")
                expected[side].append([side,index,step,street,after,int(b.agg_min_to is not None),
                                       int(checked),int(raised),int(r["prior_hands"]>=4),
                                       int(facing),int(t=="call"),int(t=="fold")])
            street_steps.append((street,t))
            move = game.apply(t)
            history.append(dict(street=street,seat=actor,token=t,add=move.add))
        net = game.payoffs()[seat]
        if not game.over or net!=r.get("chips",net):
            raise ValueError("Inconsistent settlement")
        fold = history[-1]["token"]=="fold"
        pot = history[-1]["add"] + game.history[-2].pot_after if not fold else 2*abs(net)
        if not fold:
            showdowns.append([IDS[c] for c in (*deal.hole[seat], *deal.hole[1-seat], *game.board)])
            stakes.append([pot,net])
        records.append(dict(seat=seat,hole=deal.hole[seat],villain=[] if fold else deal.hole[1-seat],
                            over=True,board=game.board,history=history,pot=pot,profit=net))
    signs = torch.as_tensor(gpu.compare(showdowns),device="cuda",dtype=torch.long)
    pot,net = torch.tensor(stakes,device="cuda").T
    if (signs*pot != 2*net).any():
        raise ValueError("Showdown payout differs from GPU")
    archive.pause()
    expected = torch.tensor(expected[0]+expected[1],device="cuda")
    side,idx,step,street,after,live,checked,raised,warm,facing,called,folded = expected.T
    chance = live & checked
    big = (after>=2000).long()
    mine = (1-side)*chance
    reply = (1-side)*facing
    reference = torch.stack([side,idx,step,street,after,live,1-live,1-big,big,chance,
                             chance*(1-big),chance*big,chance*raised,chance*(street==3),
                             facing,facing*(1-big),facing*big,facing*raised,
                             mine,mine*raised,reply,reply*called,reply*folded,reply*raised,
                             reply*big],dim=1)
    actual = torch.tensor(projection(records),device="cuda")
    if not torch.equal(reference,actual):
        raise ValueError("Incorrect filters or replay positions")
    opp = side*warm*chance
    response = reply*warm
    if not torch.equal(response.sum(),(opp*raised).sum()):
        raise ValueError("Missing immediate response")
    return torch.stack([torch.ones_like(side),chance,chance*raised,opp,opp*raised,
                        opp*big,opp*big*raised,response*folded,response*called,response*raised,
                        response*big,response*big*folded,response*big*called,response*big*raised]).sum(1)


def run():
    archive.pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    scores = archive.deep.read(archive.ROOT / "forecast.json")["scores"]
    if archive.config()!=archive.deep.read(archive.ROOT / "config.json"):
        raise ValueError("Validation inputs changed")
    cases = ["bet:899/call","bet:900/call","allin:19900/call",
             "bet:900/raise:1800/raise:3600/call","bet:900/allin:19900/fold"]
    examples = [dict(deal=f"3202000000:{i}",seat=seat,prior_hands=4,
                     actions="call/check/check/check/check/check/check/"+line)
                for i,line in enumerate(cases) for seat in (0,1)]
    print("Boundary cases",evaluate(examples,gpu).tolist(),flush=True)
    for name in archive.deep.NAMES:
        total = torch.zeros(14,device="cuda",dtype=torch.long)
        for start in range(0,archive.BLOCKS,4):
            archive.pause()
            records = []
            for i in range(start,min(start+4,archive.BLOCKS)):
                batch = archive.deep.read(archive.ROOT / f"{name}-{i:02d}.json")
                archive.verify(batch,name,i)
                records.extend(batch["rows"])
            total += evaluate(records,gpu)
        stats = scores[name]["check_raise"]
        if total[3:5].tolist()!=[stats["opportunities"],stats["hits"]]:
            raise ValueError("Check-raise counts differ from the forecast audit")
        print(name,total.tolist(),flush=True)
    print(gpu.samples,"CUDA showdowns")


if __name__ == "__main__":
    run()
