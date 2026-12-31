"""Compare Riverlab's saved-hand projections with CUDA settlements on fresh rivers."""
import json
from pathlib import Path
import subprocess

import torch
from engine.cards import CANONICAL_DECK
from engine.deal import make_deal
from eval.cuda_equity import CudaEquity, IDS
from learning.legal_raise_deals import pause


def project(records):
    """Run only the web projection functions. Use no browser or storage."""
    source = (Path(__file__).parents[1] / "web/app.js").read_text(encoding="utf8")
    def code(start, end):
        i = source.index(start)
        return source[i:source.index(end, i)]
    js = "\n".join([
        "'use strict';",
        code("const defaultReviewFilters", "function nextCardChoices"),
        code("function endedByFold", "function replayBounds"),
        code("function savedSettlement(", "function savedSettlementNote"),
        code("function resultBands(", "function potExtremes"),
        code("function closingCall(", "function riverOpening"),
        """
        const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const run=options=>reviewRows(hands,{...defaultReviewFilters,...options});
        const all=run({});
        const bands=resultBands(all);
        const large=new Set(bands.large.splits.map(r=>r.index));
        const splits=new Set(run({minimum:'20',result:'split',order:'size'}).map(r=>r.index));
        const verified=new Set(run({record:'checked',ending:'showdown'}).map(r=>r.index));
        const values=all.map(({h,index,pot,frames},i)=>[
          index, pot ?? -1, Number(large.has(index)), Number(splits.has(index)),
          Number(verified.has(index)), closingCall(h,frames)?.finalPot ?? -1,
          Number(bands.checks[i]==='checked'), Number(hands[index].pot!=null)
        ]);
        process.stdout.write(JSON.stringify(values));
        """
    ])
    output = subprocess.run(["node", "-e", js], input=json.dumps(records), text=True,
                            check=True, capture_output=True, timeout=45)
    return json.loads(output.stdout)


def line(size):
    if size == 20000:
        return [dict(street=0, seat=1, token="allin:20000", add=19950),
                dict(street=0, seat=0, token="call", add=19900)]
    return [
        dict(street=0, seat=1, token="call", add=50),
        dict(street=0, seat=0, token="check", add=0),
        *(dict(street=s, seat=p, token="check", add=0) for s in (1, 2) for p in (0, 1)),
        dict(street=3, seat=0, token=f"bet:{size-100}", add=size-100),
        dict(street=3, seat=1, token="call", add=size-100)
    ]


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    # Include a board on which both players can use the same straight flush.
    starts = [tuple("2d 3d 7s 8s Ac Kc Qc Jc".split())]
    starts.extend(make_deal(3200027000, i).deck[:8] for i in range(5))
    deals = [d+(c,) for d in starts for c in CANONICAL_DECK if c not in d]
    signs = gpu.compare([[IDS[c] for c in d] for d in deals])
    records, expected = [], []
    for d, sign in zip(deals, signs, strict=True):
        for seat in [0,1]:
            for size in (999,1000,20000):
                history = line(size)
                profit = int(sign)*(1-2*seat)*size
                pot = 2*size
                record = dict(hole=d[2*seat:2*seat+2], villain=d[2-2*seat:4-2*seat],
                              board=d[4:], seat=seat, over=True, street=3, history=history,
                              profit=profit)
                large_split = int(profit == 0 and pot >= 2000)
                closes = seat == history[-1]["seat"]
                expected.append([len(records), pot, large_split, large_split, 1,
                                 pot if closes else -1, 1, 0])
                records.append(record)
                if profit == 0:
                    # Unknown private cards, stale refund, inconsistent saved pot, broken history.
                    for patch in (dict(villain=[]), dict(returned=100), dict(pot=800),
                                  dict(history=history[:-1])):
                        expected.append([len(records), patch.get("pot",-1), 0, 0, 0,
                                         -1, 0, int("pot" in patch)])
                        records.append(dict(record, **patch))
    pause()
    reference = torch.tensor(expected, device="cuda")
    projections = torch.tensor(project(records), device="cuda")
    if reference.shape != projections.shape:
        raise ValueError("Missing saved-hand projections")
    differences = (reference != projections).sum(0).tolist()
    print(torch.cuda.get_device_name(), gpu.samples, "boards,", len(records), "records,",
          int((signs == 0).sum()), "tied boards, differences by column", differences)
    if any(differences) or not (signs == 0).any():
        raise ValueError("Review does not match CUDA results")


if __name__ == "__main__":
    run()
