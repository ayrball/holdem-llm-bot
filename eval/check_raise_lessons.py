"""Offline decision drills with an independent CUDA audit of later wagers and folds."""
from hashlib import sha256
from html import escape
from pathlib import Path

import torch
from engine.deal import make_deal
from engine.hand import Hand, STREET_NAMES, V1G
from eval import check_raise_breakdown as parts
from eval.cuda_equity import CudaEquity, IDS
from eval.paired_workbook import cards, move

OUT = parts.OUT.parent / "forecast_check_raise_lessons01"


def pause():
    parts.pause()
    if (OUT/"PAUSE").exists():
        raise SystemExit("Paused check-raise lessons")


def collect(rows, metrics, gpu):
    deck, amounts, examples = [], [], []
    for index, (r,m) in enumerate(zip(rows,metrics,strict=True)):
        pause()
        if any(r[k]!=m[k] for k in ("deal","seat","action","street")):
            raise ValueError("Mismatched lesson")
        deal = make_deal(*map(int,r["deal"].split(":")))
        seat = r["seat"]
        game = Hand(deal,20000,V1G)
        snap = parts.replay(r,game,"called","call")
        deck.append([IDS[c] for c in (*deal.hole[seat],*deal.hole[1-seat],*deal.deck[4:9])])
        # Matched payments after the selected call exclude any refund to the final bettor.
        later = game.history[r["step"]+1:]
        paid = [sum(h.add for h in later if h.seat==p) for p in (0,1)]
        last = game.history[-1]
        fold = (1 if last.seat!=seat else -1) if last.token=="fold" else 0
        if not fold and paid[0]!=paid[1]:
            raise ValueError("Unbalanced showdown")
        amounts.append([min(paid),fold,r["pot_if_called"],r["call"],m["later"]])
        examples.append((r,m,deal,snap,game))
    signs = torch.as_tensor(gpu.compare(deck),device="cuda",dtype=torch.long)
    paid,fold,pot,net,target = torch.tensor(amounts,device="cuda",dtype=torch.long).T
    final = torch.where(fold!=0,fold,signs)
    transfer = final*paid
    ownership = (final-signs)*(pot//2)
    if not torch.equal(net,final*(pot//2+paid)) or not torch.equal(
            target,(transfer+ownership)*parts.UNITS):
        raise ValueError("Later payment or fold mismatch")
    result = {}
    for group in ("all","fold","call","raise"):
        mask = torch.tensor([group in ("all",r["action"]) for r in rows],device="cuda")
        result[group] = dict(hands=int(mask.sum()),matched_change=int(transfer[mask].sum()),
                             share_change=int(ownership[mask].sum()),folds=int((fold[mask]!=0).sum()),
                             lost_share=int((ownership[mask]<0).sum()),gained_share=int((ownership[mask]>0).sum()))
    return result, list(zip(examples,transfer.tolist(),ownership.tolist(),strict=True))


def sequence(actions,seat):
    text = []
    street = None
    for a in actions:
        if street!=a.street:
            street = a.street
            text.append(f"<b>{STREET_NAMES[street].title()}</b>")
        text.append(("You " if a.seat==seat else "CFR ")+move(a.token))
    return " · ".join(text)


def lesson(index,entry):
    (r,m,deal,snap,game),transfer,ownership = entry
    step,seat = r["step"],r["seat"]
    next_cards = game.board[len(snap.board):]
    later = sequence(game.history[step+1:],seat) or "The call ends the betting."
    price,pot = r["price"],r["pot_if_called"]
    future = snap.street<3 and snap.stacks[seat]>price
    warning = ("Further bets can change this comparison." if future else "Calling ends the betting.")
    units = 100*parts.UNITS
    actual_move = move(r["observed"].split("/")[step])
    share = (m["wins"]+.5*m["ties"])/m["boards"]
    return f"""
<article class="{r['street']}">
<header>HAND {index:02d} · {r['street'].upper()} · BUTTON</header>
<div class="table"><div>Your cards<br>{cards(snap.hole_own)}</div><div>Board<br>{cards(snap.board)}</div></div>
<p>{sequence(snap.history,seat)}</p>
<p>Pot <b>{snap.pot/100:g} BB</b> · Stack <b>{snap.stacks[seat]/100:g} BB</b></p>
<details><summary>1. How much would you call?</summary>
<p>Subtract your bet of {snap.bets[seat]/100:g} from the raise to {snap.bets[1-seat]/100:g}.
You owe <b>{price/100:g} BB</b>. Calling brings the pot to {pot/100:g} BB.</p>
<p>Without further bets, you need <b>{price/pot:.2%}</b> of the pot to break even.
That is {price/100:g} divided by {pot/100:g}. {warning}</p></details>
<details><summary>2. Would you fold or call? Compare the replays</summary>
<p>Riverlab chose <b>{actual_move}</b>. It finished at {r['actual']/100:+.2f} BB.</p>
<p><b>After calling</b> · {later}</p>
{f'<p>Later public cards {cards(next_cards)}</p>' if next_cards else ''}
<table><caption>Net result from the start of the hand</caption>
<tr><th>Fold here</th><td>{r['fold']/100:+.2f} BB</td></tr>
<tr><th>Call and play on</th><td>{r['call']/100:+.2f} BB</td></tr>
<tr><th>Call minus fold</th><td>{(r['call']-r['fold'])/100:+.2f} BB</td></tr></table>
<details><summary>3. Reveal the opponent and explain the difference</summary>
<p>CFR-NLHE held {cards(deal.hole[1-seat])}</p>
<p>Against these cards you won {m['wins']} and tied {m['ties']} of {m['boards']} possible finishes.
Your share with no further betting was {share:.2%}. This uses information hidden during play.</p>
<p>Full board if neither player folds {cards(deal.deck[4:9])}</p>
<table><caption>What changed the result relative to folding?</caption>
<tr><th>Average with no more bets</th><td>{m['average']/units:+.2f} BB</td></tr>
<tr><th>Effect of the recorded board</th><td>{m['cards']/units:+.2f} BB</td></tr>
<tr><th>Later matched payments</th><td>{transfer/100:+.2f} BB</td></tr>
<tr><th>Change in pot share from a later fold</th><td>{ownership/100:+.2f} BB</td></tr></table>
<p>Matched payments exclude uncalled chips. A later fold can change who wins the pot that existed after your call.
The four amounts add to the difference above, subject to rounding.</p>
<small>Simulation {escape(r['deal'])} · Seat {seat}</small></details></details></article>"""


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Riverlab | Facing a check-raise</title>
<style>
body{max-width:44rem;margin:auto;padding:2rem 1rem;background:#101d24;color:#e6efef;font:16px/1.55 system-ui}
header,small,caption{color:#a9bbc7;font-size:.88rem}header{letter-spacing:.1em}h1{line-height:1.2}
article{background:#192e39;border:1px solid #3b525b;border-radius:14px;margin:1rem 0;padding:1.1rem}
.table{display:flex;flex-wrap:wrap;gap:.6rem 2rem;margin-top:1rem}
.card{display:inline-block;background:#faf6ed;color:#172634;font-size:1.18rem;margin:.25rem .22rem 0 0;
padding:.3rem .38rem;border-radius:5px}.d,.h{color:#a52c40}summary,label{cursor:pointer;color:#88efd1}
summary{padding:.7rem;background:#103c38;border-radius:.5rem;margin:.55rem 0}
table{width:100%;margin:.85rem 0;border-collapse:collapse}th,td{border-bottom:1px solid #465963;padding:.35rem}
th{text-align:left;font-weight:500}td{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
label{display:inline-block;padding:.4rem .4rem .4rem 0}input{accent-color:#88efd1}
summary:focus-visible,input:focus-visible{outline:3px solid #f6c970}
#flop:checked~main article:not(.flop),#turn:checked~main article:not(.turn),#river:checked~main article:not(.river){display:none}
</style><body><header>RIVERLAB / PRACTICE</header><h1>Facing a check-raise</h1>
<p>You are on the button against CFR-NLHE. Start with 200 big blinds (BB).
All amounts use BB. A raise shows the total bet on that street.</p>
<p>Estimate the price first. Choose a move before opening the replay.
Each replay uses one simulated deal. Its payout cannot tell you which move is best.</p>"""


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    src = parts.source.OUT/"report.json"
    raw = parts.source.f.deep.read(src)
    report = parts.source.f.deep.read(parts.OUT/"report.json")
    if (report["source"]!=sha256(src.read_bytes()).hexdigest() or report["units_per_chip"]!=parts.UNITS
            or not all(r["seat"]==1 for r in raw["rows"])):
        raise ValueError("Incompatible drill data")
    summary, entries = collect(raw["rows"],report["rows"],gpu)
    entries.sort(key=lambda e:sha256(e[0][0]["deal"].encode()).digest())
    page = [PAGE]
    for key in ("all","flop","turn","river"):
        page.append(f'<input type="radio" id="{key}" name="street" {"checked" if key=="all" else ""}>'
                    f'<label for="{key}">{key.title()} ({report["summary"][key]["hands"]})</label>')
    page.append("<main>")
    page.extend(lesson(i,e) for i,e in enumerate(entries,1))
    page.append("</main></body></html>")
    pause()
    path = OUT/"index.html"
    value = "".join(page).encode()
    if path.exists() and path.read_bytes()!=value:
        raise ValueError("Preserve existing workbook")
    if not path.exists():
        temp = path.with_suffix(".tmp")
        temp.write_bytes(value)
        temp.replace(path)
    print(path,gpu.samples,summary)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with parts.source.f.cm.lt.pc.writer_lock(OUT):
        run()
