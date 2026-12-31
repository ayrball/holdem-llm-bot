"""Read-only CPU verification of both archived all-in reports. Optionally check CUDA per board."""
import argparse
from itertools import combinations
import json

from engine.cards import CANONICAL_DECK
from eval import history_runouts, runout_influence
from eval.hunl_progress import rank


def cpu_sign(row):
    cards=tuple(CANONICAL_DECK[i] for i in row)
    first,second=(max(map(rank,combinations(cards[k:k+2]+cards[4:],5))) for k in (0,2))
    return int(first>second)-int(first<second)


class Comparisons:
    def __init__(self, gpu=None):
        self.gpu=gpu
        self.checked={}
        self.prefixes=set()
        self.samples=0

    def __call__(self, rows):
        # Check the complete set of available cards independently of the payout code.
        size={44:8,990:7}.get(len(rows))
        if not size:
            raise ValueError("Incomplete board sample")
        prefix=tuple(rows[0][:size])
        available=set(range(52)).difference(prefix)
        if len(available)!=52-size or any(type(i) is not int or not 0<=i<52 for i in prefix):
            raise ValueError("Invalid exposed cards")
        expected={prefix+draw for draw in combinations(sorted(available),9-size)}
        if set(rows)!=expected:
            raise ValueError("Missing, repeated or incorrect board")
        self.prefixes.add(prefix)
        if prefix not in self.checked:
            signs=tuple(map(cpu_sign,rows))
            if self.gpu is not None and tuple(self.gpu(rows))!=signs:
                raise ValueError("GPU and CPU differ on an individual board")
            self.checked[prefix]=dict(zip(rows,signs,strict=True))
            self.samples+=len(rows)
        return [self.checked[prefix][row] for row in rows]


def verify(check):
    reports=(history_runouts,runout_influence)
    saved=[json.loads((m.OUT/"report.json").read_text(encoding="utf8")) for m in reports]
    first=None
    for module,reference in zip(reports,saved,strict=True):
        check.prefixes.clear()
        result=module.audit(check)
        if not check.prefixes:
            raise ValueError("No boards checked")
        if first is not None and first!=check.prefixes:
            raise ValueError("Reports used different exposed cards")
        first=check.prefixes.copy()
        if json.dumps(result,sort_keys=True,allow_nan=False)!=json.dumps(reference,sort_keys=True,allow_nan=False):
            raise ValueError(f"{module.OUT.name} totals differ from archived report")
    return len(first),check.samples


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu",action="store_true",help="Also compare every board on CUDA")
    args=parser.parse_args()
    gpu=None
    if args.gpu:
        from eval.cuda_equity import CudaEquity
        gpu=CudaEquity().compare
    count,samples=verify(Comparisons(gpu))
    print(f"Verified both reports across {count} exposed card sets and {samples:,} possible boards.")
    if args.gpu:
        print("CUDA matched the CPU on every board.")


if __name__=="__main__":
    main()

