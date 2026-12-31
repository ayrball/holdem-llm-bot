"""Offline practice on frozen changed hands. Neither player receives these results."""
from html import escape
from hashlib import sha256
from itertools import combinations, islice
from math import isclose

from engine.deal import make_deal
from engine.hand import Hand, STREET_NAMES, V1G
from eval import large_refresh_runouts as audit
from eval.cuda_equity import CudaEquity, IDS
from eval.hunl_progress import winner

OUT = audit.OUT.parent / "deep02_workbook01"
LABELS = {"cfr": "CFR-NLHE", "wiz": "WizGTO"}


def pause():
    audit.pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Workbook paused")


def cards(values):
    suits = dict(zip("cdhs", "♣♦♥♠"))
    return "".join(f'<b class="card {s}">{r}{suits[s]}</b>' for r, s in values)


def move(token):
    action, _, size = token.partition(":")
    word = "all-in" if action == "allin" else escape(action)
    return word + (f" to {int(size)/100:g}" if size else "")


def replay(row, deal, arm, field):
    line = row[arm]
    game = Hand(deal, 20000, V1G)
    spot = len(row["prefix"].split("/"))
    common, rest = [], []
    for pos, token in enumerate(line["line"].split("/")):
        if pos == spot:
            snap = game.snapshot(game.actor)
            if (game.canon_prefix() != row["prefix"] or token != row[field]
                    or STREET_NAMES[snap.street] != row["street"]
                    or (snap.seat == row["seat"]) != (row["actor"] == "Riverlab")
                    or snap.bounds.call_add != row["call"]
                    or snap.pot + snap.bounds.call_add != row["pot_if_called"]):
                raise ValueError("Invalid first change")
        h = game.apply(token)
        events = common if pos < spot else rest
        if not events or h.street != game.history[pos-1].street:
            events.append(f"<strong>{STREET_NAMES[h.street].title()}</strong>")
        who = "RL" if h.seat == row["seat"] else "Opp"
        events.append(f"{who} {move(token)}")
    if not game.over or game.payoffs()[row["seat"]] != line["net"] or line["net"] != row[field+"_chips"]:
        raise ValueError("Payment mismatch")
    later = game.board[len(snap.board):]
    if later:
        rest.append("Later cards " + cards(later))
    return snap, " · ".join(common), " · ".join(rest)


def showdown(gpu, deal, seat, board):
    # Always put Riverlab's two cards first, even when the rival changed first.
    known = (*deal.hole[seat], *deal.hole[1-seat], *board)
    if tuple(board) != deal.deck[4:4+len(board)]:
        raise ValueError("Board mismatch")
    prefix = tuple(IDS[c] for c in known)
    remaining = [c for c in range(52) if c not in prefix]
    actual = prefix + tuple(sorted(IDS[c] for c in deal.deck[4+len(board):9]))
    stream = (prefix + suffix for suffix in combinations(remaining, 5-len(board)))
    wins = ties = total = 0
    observed = None
    while rows := list(islice(stream, 32768)):
        if not board:
            pause()
        outcomes = gpu.compare(rows)
        if actual in rows:
            observed = int(outcomes[rows.index(actual)])
        wins += int((outcomes > 0).sum())
        ties += int((outcomes == 0).sum())
        total += len(rows)
    if observed != winner(deal.deal_key)*(1-2*seat):
        raise ValueError("Showdown disagrees with independent evaluator")
    if total != {0: 1712304, 3: 990, 4: 44, 5: 1}[len(board)]:
        raise ValueError("Missing finishes")
    return (f"Riverlab won {wins}, tied {ties} and lost {total-wins-ties} of {total} possible boards. "
            f"Its share at showdown was {(wins + ties/2)/total:.1%} against these exact cards.")


def entry(row, name, number, gpu, adjustment):
    deal = make_deal(*map(int, row["deal"].split(":")))
    seat = row["seat"]
    snap, history, left = replay(row, deal, "baseline", "old")
    other, prefix, right = replay(row, deal, "candidate", "new")
    if (prefix != history or other.board != snap.board or row["old"] == row["new"]
            or row["new_chips"]-row["old_chips"] != row["delta"]):
        raise ValueError("Mismatched pair")
    actor = row["actor"] == "Riverlab"
    who = "Riverlab" if actor else LABELS[name]
    title = "Which move would you make?" if actor else "How could the opponent change this hand?"
    price = f"{row['call']/100:g} BB to call" if row["call"] else "Free check"
    earlier = ("Earlier hands differed in this session." if row["history_changed_before"]
               else "Both sessions have the same earlier actions.")
    extra = ""
    if adjustment:
        if adjustment["actual"] != row["delta"]:
            raise ValueError("Wrong all-in comparison")
        extra = (f"<p>Average change after replacing cards dealt after an early all-in call "
                 f"with all legal finishes: {adjustment['average']/100:+.2f} BB.</p>")
    cells = []
    for label, key in (("Already paid", "before"), ("First change", "immediate"),
                       ("Rest of street", "same_street"), ("Later streets", "later_streets"),
                       ("Returned", "refund"), ("Net result", "net")):
        cells.append(f"<tr><th>{label}</th><td>{row['baseline'][key]/100:.2f}</td>"
                     f"<td>{row['candidate'][key]/100:.2f}</td></tr>")
    side = "big blind" if seat == 0 else "button"
    board = tuple(snap.board)
    equity = showdown(gpu, deal, seat, board)
    return f"""
<article class="{name} {row['street']} {'rl' if actor else 'rival'}">
<header>#{number:03d} · {LABELS[name]} · {row['street'].title()} · Riverlab on the {side}</header>
<section><div>Riverlab<br>{cards(deal.hole[seat])}</div><div>Board<br>{cards(board) or 'No cards yet'}</div></section>
<p class="line">{history}</p>
<p><strong>{who} acts</strong> · Pot {snap.pot/100:g} BB · {price} · {snap.stacks[snap.seat]/100:g} BB behind</p>
<details><summary>{title} Compare both hands</summary>
<p>{earlier} {who} changed first.</p>
<p><strong>deep01</strong> &nbsp; {left}</p><p><strong>deep02</strong> &nbsp; {right}</p>
<table><caption>Riverlab payments in BB</caption>
<thead><tr><th>Stage</th><th>deep01</th><th>deep02</th></tr></thead>
<tbody>{''.join(cells)}</tbody></table>
<p><strong>Net change {row['delta']/100:+.2f} BB</strong> from the full hand.</p>{extra}
<details><summary>Reveal simulated opponent cards and showdown share</summary>
<p>{cards(deal.hole[1-seat])}</p><p>{equity}</p>
<p>This assumes both players reach showdown. Riverlab could not see these cards when it acted.</p>
</details><footer>Deal {escape(deal.deal_key)} · seat {seat}</footer></details></article>"""


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Riverlab | Paired hands</title>
<style>
body{background:#101c26;color:#e2ebef;font:16px/1.55 system-ui;margin:2rem auto;max-width:46rem;padding:0 1rem}
h1{font-size:2rem;margin:.3rem 0}header,footer,caption,.line{color:#b4c7d4;font-size:.91rem}
article{background:#192b39;border:1px solid #364957;padding:1.2rem;margin:1rem 0;border-radius:14px}
section{display:flex;gap:.8rem 2rem;flex-wrap:wrap;margin-top:.6rem}
.card{background:#f8f5eb;color:#172634;display:inline-block;font-size:1.18rem;margin:.3rem .2rem 0 0;
padding:.3rem .38rem;border-radius:5px}.h,.d{color:#ae233a}
summary,label{cursor:pointer;color:#90ebce}summary{padding:.6rem;background:#103937;border-radius:6px}
table{width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse}
th,td{text-align:right;padding:.25rem;border-bottom:1px solid #405567}th:first-child{text-align:left}
footer{margin-top:1rem}input{accent-color:#90ebce;margin-left:1rem}label{white-space:nowrap}
input:focus-visible,summary:focus-visible{outline:3px solid #ffdf83}
main::after{content:"End of matching hands. Select All to reset each filter.";color:#b4c7d4}
#cfr:checked~main .wiz,#wiz:checked~main .cfr,#rl:checked~main .rival,#rival:checked~main .rl,
#preflop:checked~main article:not(.preflop),#flop:checked~main article:not(.flop),
#turn:checked~main article:not(.turn),#river:checked~main article:not(.river){display:none}
</style><body><header>RIVERLAB &nbsp; / &nbsp; RESEARCH ARCHIVE</header><h1>Find the first change</h1>
<p>Review the same deals with deep01 and deep02. Only hands with different actions appear here.
Choose a move before you open each comparison. A better payout on one deal cannot prove a better choice.</p>
<p>RL means Riverlab. Opp means opponent. Amounts use big blinds (BB). A raise shows the total for that street.
The payments table shows only Riverlab’s chips. Net results include earlier payments and returns.</p>"""


def run():
    pause()
    gpu = CudaEquity()
    read = audit.pair.deep.read
    archive = read(audit.payments.OUT / "report.json")
    luck = read(audit.OUT / "report.json")
    if (archive["signature"] != luck["signature"] or archive["seed"] != audit.source.SEED
            or archive["seed"] != luck["seed"]):
        raise ValueError("Incompatible archives")
    page = [PAGE]
    for group, options in (("Opponent", [("cfr","CFR-NLHE"),("wiz","WizGTO")]),
                           ("Street", [(k,k.title()) for k in STREET_NAMES]),
                           ("Changed", [("rl","Riverlab first"),("rival","Opponent first")])):
        page.append(f"<br><strong>{group}</strong>")
        for key, label in [("all"+group, "All"), *options]:
            page.append(f'<input type="radio" name="{group}" id="{key}" '
                        f'{"checked" if label=="All" else ""}><label for="{key}">{label}</label>')
    page.append('<main>')
    entries = []
    for name in LABELS:
        rows = archive[name]["rows"]
        corrections = {(r["deal"],r["seat"]):r for r in luck[name]["details"]}
        if (len(rows) != archive[name]["all"]["changed"] or len(corrections) != luck[name]["changed_early_allins"]
                or len({(r["deal"],r["seat"]) for r in rows}) != len(rows)):
            raise ValueError("Incomplete archive")
        adjusted = 0
        for row in rows:
            item = corrections.pop((row["deal"], row["seat"]), None)
            adjusted += item["average"] if item else row["delta"]
            # Use a stable order independent of payoff to avoid giving away the answer.
            key = sha256(f"{name}/{row['deal']}/{row['seat']}".encode()).digest()
            entries.append((key, row, name, item))
        if corrections or not isclose(adjusted/(2*audit.source.BLOCKS*audit.pair.cm.BLOCK),
                                      luck[name]["adjusted_bb100"], abs_tol=1e-8):
            raise ValueError("All-in totals disagree")
    for i, (_, row, name, item) in enumerate(sorted(entries), 1):
        if i % 10 == 1:
            pause()
        page.append(entry(row, name, i, gpu, item))
    page.append("</main></body></html>")
    pause()
    text = "".join(page).encode()
    path = OUT / "index.html"
    if path.exists() and path.read_bytes() != text:
        raise ValueError("Preserve previous workbook")
    if not path.exists():
        temp = path.with_suffix(".tmp")
        temp.write_bytes(text)
        temp.replace(path)
    print(path, len(entries), "pairs,", gpu.samples, "CUDA comparisons")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with audit.pair.cm.lt.pc.writer_lock(OUT):
        run()
