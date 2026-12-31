"""Compare the original and accelerated WizGTO on fixed public prefixes."""
from collections import Counter
from contextlib import closing
import json

from eval.history_metrics import CANDIDATES
from eval.history_pairs import check_pause
from eval.loss_audit import decisions

OUT = CANDIDATES / "wiz_button_replay01"
SOURCE = CANDIDATES / "deep01"
SAMPLE = (0, 250, 499)


def replay(rows, factory):
    from engine.deal import make_deal
    from engine.hand import Hand, V1G

    # The original code has a wall-clock cutoff. Keep truncated decisions
    # visible in the audit and never use them as evidence of full parity.
    trace = [[], []]
    for leg in (0,1):
        with closing(factory()) as opponent:
            key=f"leg{leg}"
            for number,row in enumerate(rows[leg::2],1):
                check_pause(SOURCE, OUT)
                if number%25==0:
                    print(factory.__name__,leg,number,flush=True)
                seat=1-row["seat"]
                if row["prior_hands"]!=number-1 or row["seat"]!=(number-1+leg)%2:
                    raise ValueError("Wrong history order")
                deal=make_deal(*map(int,row["deal"].split(":")))
                game=Hand(deal,20000,V1G,action_key=f"hunl01/{deal.deal_key}/{row['seat']}")
                for token in row["actions"].split("/"):
                    actor=game.actor
                    choice=label=None
                    if actor==seat:
                        choice,label=opponent.act(game.snapshot(actor),key,number,game.rng_u())
                    trace[leg].append((row["deal"], actor, seat, token, choice, label))
                    game.apply(token)
                if not game.over or game.payoffs()[row["seat"]]!=row["chips"]:
                    raise ValueError("Unexpected recorded payoff")
                opponent.finish(game.history,key,seat,number)
    return trace


def compare(rows, original, fast):
    stats = Counter()
    for leg in (0,1):
        events = iter(zip(original[leg], fast[leg], strict=True))
        for row in rows[leg::2]:
            tokens = row["actions"].split("/")
            trace = decisions(row["actions"])
            start = next((i for i,d in enumerate(trace) if d["street"]==3),None)
            for j,(token,d) in enumerate(zip(tokens,trace,strict=True)):
                ref,other = next(events)
                expected = (row["deal"], d["actor"], 1-row["seat"], token)
                if ref[:4] != expected or other[:4] != expected:
                    raise ValueError("Mismatched public prefix")
                if d["actor"] == row["seat"]:
                    continue
                if not ref[4] or not other[4]:
                    raise ValueError("Missing opponent move")
                short=ref[5].endswith(":short")
                fast_short=other[5].endswith(":short")
                diff=ref[4]!=other[4] or ref[5].removesuffix(":short")!=other[5].removesuffix(":short")
                stats.update(actions=1, evaluator_changes=int(diff),
                             original_short=int(short), accelerated_short=int(fast_short),
                             full_changes=int(diff and not (short or fast_short)),
                             archive_changes=int(ref[4]!=token), fast_archive_changes=int(other[4]!=token))
                if (start is not None and j==start+2 and row["seat"]==1 and
                        tokens[start]=="check" and trace[start+1]["kind"] in ("bet","allin")):
                    reply = token if token in ("call","fold") else "raise"
                    stats.update(replies=1, reply_changes=int(ref[4]!=token),
                                 reply_short=int(short or fast_short),
                                 reply_evaluator_changes=int(diff), fast_reply_changes=int(other[4]!=token))
                    stats[reply] += 1
                    stats["pinned_"+ref[5]] += 1
        if next(events,None) is not None:
            raise ValueError("Excess events")
    return stats


def replay_sample():
    from eval import deep_report as report
    from eval.hunl_rivals import Wiz
    from eval.wiz_cycle import LocalWiz

    check_pause(SOURCE, OUT)
    signatures = {(arm,"wiz"):report.signature("wiz",arm) for arm in report.ARMS}
    totals = Counter()
    by_block = {}
    for i in SAMPLE:
        check_pause(SOURCE, OUT)
        if report.pair("wiz",i,signatures,{}) is None:
            raise ValueError("Missing reference pair")
        rows = report.read(SOURCE / "large" / "wiz" / f"block{i:03d}.json")["rows"]
        count = compare(rows, replay(rows,Wiz), replay(rows,LocalWiz))
        totals.update(count)
        by_block[str(i)] = count
        print(i,dict(count),flush=True)
    return dict(blocks=by_block, totals=totals)


if __name__ == "__main__":
    summary = replay_sample()
    check_pause(SOURCE,OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT / "report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != summary:
            raise ValueError("Existing replay differs")
    else:
        with path.open("x",encoding="utf8") as fp:
            json.dump(summary,fp,indent=2,allow_nan=False)
    print(dict(summary["totals"]))
