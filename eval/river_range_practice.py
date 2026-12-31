"""Build a self-contained river quiz from the three frozen reports. No policy inference."""
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import torch

from engine.deal import Deal
from engine.hand import BB, Hand, STREET_NAMES, V1G
from eval.cuda_equity import CudaEquity, IDS
from oracle.precompute import writer_lock

CANDIDATES = Path(__file__).resolve().parents[1] / "data/candidates"
ROOT = CANDIDATES / "river_range_practice01"
START = "3201000003:481"
N = 27
ACTIONS = ("fold", "call", "raise")
TIE_BB = 1e-10
FILES = tuple(CANDIDATES / name / "report.json" for name in (
    "forecast_check_raise01", "forecast_check_raise_ranges01", "forecast_check_raise_mix01"))
COST_SHA = "56b8668c5a4f78bf28cfa3a4d5127d8576a8da8cabe0d545042b9111b5f189fe"
RANGE_SHA = "d4bdd10f6197a1f7991509864e38baa3ca208a34a420101cbcfacfe2aecb5052"
MIX_SHA = "313f925439bb54af3ad24b4662c6fe455868d11583adc4c7c10b212d93532228"


def pause():
    folders = (ROOT, CANDIDATES, CANDIDATES.parent, CANDIDATES.parent.parent, Path.cwd(),
               CANDIDATES / "deep02", CANDIDATES / "forecast01", *(p.parent for p in FILES))
    if any((folder / "PAUSE").exists() for folder in folders):
        raise SystemExit("Paused river practice build")


def verify_reports(raw):
    for path, data, expected in zip(FILES, raw, (COST_SHA, RANGE_SHA, MIX_SHA), strict=True):
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Changed practice input: {path}")
    cost, ranges, policy = map(json.loads, raw)
    if (cost["hands"] != 82 or len(cost["rows"]) != 82 or ranges["hands"] != N
            or ranges["summary"]["comparisons"] != N * 990 or policy["comparisons"] != N * 990
            or policy["summary"]["replayed"] != N or ranges["inputs"]["source"] != COST_SHA
            or policy["inputs"]["source"] != COST_SHA or policy["inputs"]["ranges"] != RANGE_SHA
            or policy["inputs"]["dataset"] != cost["source"]):
        raise ValueError("Wrong source or incomplete practice set")

    def index(rows):
        by_deal = {r["deal"]: r for r in rows}
        if len(rows) != N or len(by_deal) != N:
            raise ValueError("Expected 27 distinct river decisions")
        return by_deal

    spots = index([r for r in cost["rows"] if r["street"] == "river"])
    labels, moves = index(ranges["rows"]), index(policy["rows"])
    if spots.keys() != labels.keys() or spots.keys() != moves.keys() or START not in spots:
        raise ValueError("Mismatched practice deals")

    # Preserve report order after the designated first hand.
    joined = []
    for number, key in enumerate(sorted(spots, key=lambda k: k != START), 1):
        spot, label, move = spots[key], labels[key], moves[key]
        weighted = label["weighted"]
        token = spot["observed"].split("/", spot["step"] + 1)[spot["step"]]
        action = "raise" if token.startswith(("raise:", "allin:")) else token
        if (not (spot["seat"] == label["seat"] == move["seat"] == 1)
                or not (spot["step"] == label["step"] == move["step"])
                or spot["block"] != move["block"] or label["comparisons"] != 990
                or spot["price"] != label["price"] or spot["pot_if_called"] != label["pot_if_called"]
                or token != move["token"] or not (action == spot["action"] == label["action"] == move["observed"])
                or any(weighted[k] != move["weighted"][k] for k in ("best", "call_minus_fold_bb"))
                or weighted["action_disagreement"] != move["sample"]["disagreement"]):
            raise ValueError(f"Inconsistent practice hand {number}")
        joined.append((number, spot, label, move))
    if joined[0][1]["deal"] != START:
        raise ValueError("Wrong first practice hand")
    return joined


def prepare(number, spot, label, policy):
    pause()
    hero, board = tuple(label["hero"]), tuple(label["board"])
    pool = tuple(c for c in IDS if c not in hero + board)
    if len(hero) != 2 or len(board) != 5 or len(pool) != 45:
        raise ValueError("Invalid cards")
    # Replay only public actions. The actual rival hand never enters the engine.
    game = Hand(Deal("practice", pool[:2] + hero + board + pool[2:]), 20000, V1G)
    actions = []
    for token in spot["observed"].split("/", spot["step"])[:spot["step"]]:
        h = game.apply(token)
        actions.append(dict(street=STREET_NAMES[h.street], seat=h.seat, token=h.token, add=h.add))
    s = game.snapshot(1)
    check, bet, raise_ = s.history[-3:]
    if (game.actor != 1 or s.board != board or check.street != 3 or check.token != "check"
            or not bet.token.startswith("bet:") or not raise_.token.startswith(("raise:", "allin:"))
            or not {"call", "fold"}.issubset(s.legal) or s.bounds.call_add != spot["price"]
            or s.pot + s.bounds.call_add != spot["pot_if_called"] or len(actions) != spot["step"]):
        raise ValueError("Wrong public check-raise")
    # Explicit allowlist. Do not serialize any complete report or continuation.
    row = dict(number=number, seat=1, step=len(actions), hero=hero, board=board,
               actions=actions, pot_before=s.pot, price=s.bounds.call_add,
               pot_if_called=spot["pot_if_called"], break_even=label["break_even"],
               observed=policy["observed"],
               probabilities={a: policy["deep01"]["probabilities"][a] for a in ACTIONS})
    for name in ("uniform", "weighted"):
        row[name] = {k: label[name][k] for k in ("equity", "call_minus_fold_bb", "best")}
    return row


def audit(rows, gpu):
    """Check the serialized payload. Prices use chips. Margins use big blinds."""
    if [r["number"] for r in rows] != list(range(1, N + 1)):
        raise ValueError("Invalid practice numbering")
    outcomes = []
    for r in rows:
        pause()
        pool = [c for c in IDS if c not in r["hero"] + r["board"]]
        cards = [[IDS[c] for c in (*r["hero"], *pair, *r["board"])] for pair in combinations(pool, 2)]
        outcomes.append(torch.as_tensor(gpu.compare(cards), device="cuda", dtype=torch.float64))
    if gpu.samples != N * 990:
        raise ValueError("Incomplete showdown coverage")

    def tensor(data):
        return torch.tensor(data, device="cuda", dtype=torch.float64)

    def check(actual, target):
        if not torch.allclose(actual, target, atol=1e-10, rtol=0):
            raise ValueError("Inconsistent practice arithmetic")

    fields = ("pot_before", "price", "pot_if_called", "break_even")
    pot, price, total, needed = tensor([[r[k] for k in fields] for r in rows]).T
    check(pot + price, total)
    check(price / total, needed)
    p = tensor([[r["probabilities"][a] for a in ACTIONS] for r in rows])
    if not ((p >= 0) & (p <= 1)).all() or (price <= 0).any():
        raise ValueError("Invalid action weights or price")
    check(p.sum(1), torch.ones_like(price))
    observed = torch.tensor([ACTIONS.index(r["observed"]) for r in rows], device="cuda")
    if (p.gather(1, observed[:, None]) <= 0).any():
        raise ValueError("Impossible recorded move")

    # The range report stores weighted shares, not individual CFR likelihoods.
    uniform = (torch.stack(outcomes) + 1).mean(1) / 2
    for name in ("uniform", "weighted"):
        shares, margin = tensor([[r[name]["equity"], r[name]["call_minus_fold_bb"]] for r in rows]).T
        if name == "uniform":
            check(shares, uniform)
        if not ((shares >= 0) & (shares <= 1)).all():
            raise ValueError("Invalid pot share")
        check((shares * pot - (1 - shares) * price) / BB, margin)
        best = torch.tensor([("fold", "call").index(r[name]["best"]) for r in rows], device="cuda")
        if (margin.abs() <= TIE_BB).any() or not torch.equal(best.bool(), shares > needed):
            raise ValueError("Wrong call or fold label")
    return gpu.samples


def run():
    pause()
    gpu = CudaEquity()
    torch.set_num_threads(1)
    raw = [p.read_bytes() for p in FILES]
    rows = [prepare(*entry) for entry in verify_reports(raw)]
    payload = json.dumps(dict(bb=BB, rows=rows), allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c")
    comparisons = audit(json.loads(payload)["rows"], gpu)
    html = PAGE.replace("QUIZ_JSON", payload).encode("utf-8")
    if any(path.read_bytes() != data for path, data in zip(FILES, raw, strict=True)):
        raise ValueError("Practice inputs changed during generation")
    pause()
    path = ROOT / "index.html"
    if path.exists():
        if path.read_bytes() != html:
            raise ValueError(f"Preserving different practice file {path}")
    else:
        # Publish atomically without replacing a concurrent writer's output.
        with NamedTemporaryFile(dir=ROOT, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_bytes(html)
            pause()
            os.link(temp, path)
        finally:
            temp.unlink()
    print(path, len(rows), "hands,", comparisons, "CUDA comparisons")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Riverlab · River check-raises</title>
<style>
*{box-sizing:border-box}
[hidden]{display:none!important}
:root{--ink:#142e2b;--green:#105744;--muted:#516661;--line:#ced9d1;--sand:#f5f4ec;--gold:#f5ce81}
body{margin:0;color:var(--ink);background:var(--sand);font:1rem/1.48 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(64rem,94%);margin:0 auto;padding:1.6rem 0 3rem}
header,.flex,.brand,.actions,.cards,.hands,.stats,.choices{display:flex;align-items:center;gap:.75rem}
header,.flex{justify-content:space-between;flex-wrap:wrap}
header{border-bottom:1px solid var(--line);padding-bottom:1rem}
.brand{font-weight:800;font-size:1.16rem;letter-spacing:-.04em}
.mark{display:grid;place-items:center;width:2rem;height:2rem;border-radius:50%;background:var(--green);color:var(--gold);font:1.5rem Georgia,serif}
.eyebrow,dt,.label{text-transform:uppercase;font-size:.75rem;letter-spacing:.11em;font-weight:750}
.eyebrow,small,.muted{color:var(--muted)}
h1,h2,p,dl,dd{margin:0}
h1,h2{font:normal clamp(2rem,5vw,3.25rem)/1.1 Georgia,serif;letter-spacing:-.035em}
h1{margin:1.3rem 0 .45rem}
h2{font-size:1.75rem}
p{margin:.45rem 0}
.tracker{margin:1.3rem 0 .95rem}
.tracker .flex{gap:.3rem;font-size:.92rem}
progress{display:block;appearance:none;width:100%;height:.5rem;margin-top:.55rem;border:0;border-radius:2rem;overflow:hidden;background:#d7dfd7;accent-color:var(--green)}
progress::-webkit-progress-bar{background:#d7dfd7}
progress::-webkit-progress-value{background:var(--green)}
progress::-moz-progress-bar{background:var(--green)}
.panel{border:1px solid var(--line);border-radius:1.25rem;background:#fffefa;overflow:hidden;box-shadow:0 5px 20px #10373509}
.layout{display:grid;grid-template-columns:minmax(0,1.46fr) minmax(17.8rem,1fr)}
.felt{background:radial-gradient(ellipse at 50% 24%,#206953,#0b4639 74%);color:#fcfaf1;padding:1.4rem}
.felt .flex{font-size:.85rem;color:#d4eee3}
.felt .label{color:var(--gold)}
.hands{justify-content:center;text-align:center;gap:1.7rem;padding:1.4rem 0 1.8rem;flex-wrap:wrap}
.cards{gap:clamp(.22rem,.5vw,.35rem);margin-top:.6rem;justify-content:center}
.card{display:flex;flex-direction:column;justify-content:space-between;align-items:flex-start;padding:.35rem;
width:clamp(2.65rem,5.5vw,3.8rem);aspect-ratio:.7;background:#fffcf4;color:#182e30;border-radius:.42rem;
box-shadow:0 3px 0 #d7d8cc,0 6px 10px #052a2440;font:bold clamp(1.15rem,2.5vw,1.55rem)/1 Georgia,serif}
.card span{align-self:flex-end;font-size:1.28em}
.red{color:#b1243b}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:.25rem;border-top:1px solid #ffffff47;padding-top:1rem;text-align:center}
.stats dt{font-size:.76rem;letter-spacing:.015em;text-transform:none;color:#d4eee3}
.stats dd{font-size:clamp(1rem,2.4vw,1.4rem);font-weight:700}
.stats div:last-child dd{color:var(--gold)}
.history{padding:1.2rem 1.45rem;align-self:center}
.history h2{font:700 1.02rem system-ui;letter-spacing:0}
.street{margin-top:.65rem;padding-top:.55rem;border-top:1px solid var(--line);display:grid;grid-template-columns:4rem 1fr;gap:.3rem;font-size:.9rem}
.street b{color:var(--muted)}
.street:last-child,.street:last-child b{font-weight:700;color:var(--green)}
.question{padding:1.25rem;border-top:1px solid var(--line);text-align:center}
.question h2{font:700 1.1rem system-ui;letter-spacing:0}
.choices{justify-content:center;margin:.85rem auto .4rem;max-width:29rem}
button,summary{cursor:pointer;touch-action:manipulation}
button{min-height:3.1rem;font:700 1rem system-ui;color:white;background:var(--green);border:2px solid var(--green);border-radius:.75rem;padding:.7rem 1.2rem}
.choices button{flex:1;font-size:1.2rem}
button:hover{background:#083f32}
button.secondary{background:white;color:var(--green)}
button.secondary:hover{background:#edf6ee}
:focus-visible,[tabindex="-1"]:focus{outline:3px solid #ae4b0e;outline-offset:4px}
#position:focus{outline-offset:2px}
#feedback,#finish{padding:clamp(1rem,3vw,1.7rem);border-top:1px solid var(--line)}
#feedback h2,#finish h2{margin:.4rem 0 .8rem}
#verdict{color:var(--green)}
#verdict.miss{color:#994117}
.review{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:1.4rem;margin:1rem 0}
table{border-collapse:collapse;width:100%;font-size:.95rem}
th,td{text-align:right;border-bottom:1px solid var(--line);padding:.6rem .28rem}
th:first-child{text-align:left}
thead th{color:var(--muted);font-weight:500}
tbody tr:last-child{font-weight:700;background:#e7f2ea}
.record{padding:1.1rem;border-radius:.85rem;background:#f1f0e8}
.record strong{font-size:1.08rem}
.record dl{display:grid;grid-template-columns:repeat(3,1fr);text-align:center;gap:.4rem;margin:.8rem 0}
.record dd{font-weight:700}
.actions{flex-wrap:wrap;justify-content:flex-end;margin-top:1rem}
footer{color:var(--muted);font-size:.9rem;margin-top:1rem}
summary{padding:.75rem 0;font-weight:700;color:var(--green)}
details{border-bottom:1px solid var(--line);margin-bottom:.8rem}
details p{max-width:48rem;margin-bottom:.85rem}
@media(max-width:57rem){
.layout,.review{grid-template-columns:1fr}
.hands{gap:1rem}
.history{padding:1rem 1.25rem}
.street{margin-top:.4rem;padding-top:.4rem}
}
@media(max-width:36rem){
main{padding-top:.85rem}
header{padding-bottom:.7rem}
h1{margin-top:.85rem}
.tracker{margin-top:.8rem}
.felt,.history,.question{padding:1rem .8rem}
.hands{padding:1rem 0 1.2rem;flex-direction:column}
.hand{display:flex;align-items:center;justify-content:space-between;width:100%;gap:.35rem}
.hand .label{max-width:3.8rem;font-size:.7rem;letter-spacing:.04em;text-align:left}
.cards{margin:0}
.card{width:clamp(1.9rem,10.9vw,3.3rem);font-size:clamp(.94rem,4.7vw,1.38rem);padding:.22rem}
.stats dt{font-size:.73rem}
.actions button{width:100%}
.review{gap:.65rem}
table{font-size:.84rem}
.record{padding:.8rem}
}
@media(max-width:21rem){.hand{flex-direction:column}.hand .label{max-width:none}.stats{grid-template-columns:1fr}.stats div{display:flex;justify-content:space-between}}
</style>
</head>
<body>
<main>
<header><div class="brand"><span class="mark" aria-hidden="true">♠</span>Riverlab</div>
<span class="eyebrow">Offline practice</span></header>
<h1>River check-raises</h1>
<p class="muted">Your opponent checked, then raised your bet. Which move has more value against CFR-NLHE?</p>
<noscript>Enable JavaScript to use this offline quiz.</noscript>
<div class="tracker">
<div class="flex"><strong id="position" tabindex="-1"></strong><span id="score" role="status"></span></div>
<progress id="progress" aria-label="Hands answered this round" value="0" max="27"></progress>
</div>
<div class="panel">
<section id="play" hidden aria-label="Current decision">
<div class="layout">
<div class="felt">
<div class="flex"><span class="label">You · Button</span><span>Blinds 0.5 / 1 BB · Start 200 BB</span></div>
<div class="hands">
<div class="hand"><div class="label">Your cards</div><div class="cards" id="hero"></div></div>
<div class="hand"><div class="label">Board</div><div class="cards" id="board"></div></div>
</div>
<dl class="stats">
<div><dt>Pot before call</dt><dd id="pot"></dd></div>
<div><dt>Price to call</dt><dd id="price"></dd></div>
<div><dt>Share needed</dt><dd id="need"></dd></div>
</dl>
</div>
<div class="history">
<h2>Action so far</h2>
<small>Amounts in big blinds (BB). Raises show totals.</small>
<div id="line"></div>
</div>
</div>
<div id="question" class="question">
<h2>What would you do?</h2>
<div class="choices">
<button id="fold" class="secondary">Fold</button><button id="call">Call</button>
</div>
<small>Use Tab to select a move. Press Enter or Space to choose.</small>
</div>
<section hidden id="feedback" aria-labelledby="verdict">
<div id="choice" class="eyebrow"></div>
<h2 id="verdict" tabindex="-1"></h2>
<p id="reason"></p>
<div class="review">
<div>
<table aria-label="Expected pot share and value of calling relative to folding">
<thead><tr><th scope="col">Opponent hands</th><th scope="col">Share</th><th scope="col">Call − fold</th></tr></thead>
<tbody id="values"></tbody>
</table>
<p id="change"></p>
<small id="math"></small>
</div>
<div class="record">
<span class="eyebrow">deep01 · One sample</span>
<p><strong id="sample"></strong></p>
<dl id="mix"></dl>
<p id="context"></p>
<small id="practiceNumber"></small>
</div>
</div>
<div class="actions"><button id="next">Next hand</button></div>
</section>
</section>
<section hidden id="finish">
<div class="eyebrow">Round complete</div>
<h2 id="result" tabindex="-1"></h2>
<p id="recap"></p>
<div class="actions">
<button id="restart" class="secondary">Start all 27 again</button>
<button id="retry">Retry misses</button>
</div>
</section>
</div>
<footer>
<details><summary>How do I read the price and score?</summary>
<p>Divide the call price by the pot after calling. You need that share to break even.
A tie earns half the pot. Folding costs nothing more.</p>
<p>The quiz compares 990 possible opponent hands. Each starts with equal weight.
It then weights each hand by how likely CFR-NLHE was to take its public actions through the raise.</p>
<p>Only the weighted estimate determines a match. The quiz compares folding and calling. It never scores raises.
The estimates assume this specific opponent. They cannot predict a single result or your win rate.</p>
</details>
<p>This quiz keeps progress in this tab only. Reloading clears it.</p>
</footer>
</main>
<script id="data" type="application/json">QUIZ_JSON</script>
<script>
'use strict';
const {bb,rows} = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
const pct = x => (100*x).toFixed(2) + '%';
const amount = chips => String(chips/bb);
const signed = x => (x < 0 ? '−' : '+') + Math.abs(x).toFixed(2) + ' BB';
const title = text => text[0].toUpperCase() + text.slice(1);
const suits = {s:['♠','spades'],h:['♥','hearts'],d:['♦','diamonds'],c:['♣','clubs']};
const ranks = {T:'10',J:'jack',Q:'queen',K:'king',A:'ace'};
let queue, misses, index, answered, retrying;

function element(tag,text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function showCards(id,cards) {
  const hand = $(id);
  hand.replaceChildren();
  for (const [rank,suit] of cards) {
    const card = element('span',rank==='T'?'10':rank);
    card.className = 'card' + ('hd'.includes(suit)?' red':'');
    card.setAttribute('role','img');
    card.setAttribute('aria-label',(ranks[rank] || rank)+' of '+suits[suit][1]);
    card.append(element('span',suits[suit][0]));
    hand.append(card);
  }
}

function describe(a) {
  const [move,to] = a.token.split(':');
  const verb = {call:'call '+amount(a.add), check:'check', bet:'bet '+amount(to),
    raise:'raise to '+amount(to), allin:'go all-in to '+amount(to)};
  return (a.seat===1?'You · ':'CFR · ')+verb[move];
}

function historyFor(r) {
  $('line').replaceChildren();
  for (const street of ['preflop','flop','turn','river']) {
    const line = document.createElement('div');
    line.className = 'street';
    const actions = r.actions.filter(a=>a.street===street).map(describe);
    line.append(element('b',title(street)),element('span',actions.join(' → ')));
    $('line').append(line);
  }
}

function updateProgress() {
  const n = index + Number(answered);
  $('progress').max = queue.length;
  $('progress').value = n;
  $('score').textContent = (n-misses.length)+' matched · '+misses.length+' missed';
}

function showHand(focus) {
  const r = queue[index];
  answered = false;
  $('position').textContent = (retrying?'Retry ':'Hand ')+(index+1)+' of '+queue.length;
  $('finish').hidden = $('feedback').hidden = true;
  $('play').hidden = $('question').hidden = false;
  showCards('hero',r.hero);
  showCards('board',r.board);
  historyFor(r);
  $('pot').textContent = amount(r.pot_before)+' BB';
  $('price').textContent = amount(r.price)+' BB';
  $('need').textContent = pct(r.break_even);
  updateProgress();
  if (focus) {
    $('position').focus({preventScroll:true});
    $('position').scrollIntoView({block:'start'});
  }
}

function choose(move) {
  if (answered || $('play').hidden) return;
  answered = true;
  const r = queue[index], w = r.weighted, u = r.uniform;
  const hit = move===w.best;
  if (!hit) misses.push(r);
  updateProgress();
  $('question').hidden = true;
  $('choice').textContent = 'You chose '+move;
  $('verdict').classList.toggle('miss',!hit);
  $('verdict').textContent = (hit?'Match. ':'Miss. ')+title(w.best)+' has the higher estimated value.';
  const edge = Math.abs(w.call_minus_fold_bb).toFixed(2);
  $('reason').textContent = 'Your weighted share is '+pct(w.equity)+', '+(w.best==='call'?'above':'below')+
    ' the '+pct(r.break_even)+' you need. Calling '+(w.best==='call'?'gains ':'costs ')+edge+' BB compared with folding.';
  $('values').replaceChildren();
  for (const [name,value] of [['Uniform',u],['CFR-NLHE weighted',w]]) {
    const tr = document.createElement('tr');
    const th = element('th',name);
    th.scope = 'row';
    tr.append(th,element('td',pct(value.equity)),element('td',signed(value.call_minus_fold_bb)));
    $('values').append(tr);
  }
  const delta = w.call_minus_fold_bb-u.call_minus_fold_bb;
  $('change').textContent = 'Weighting changes the call value by '+signed(delta)+'. '+
    'Hands more likely to produce this betting sequence count more. '+
    (w.best===u.best?'The preferred move stays the same.':'The preference changes from '+u.best+' to '+w.best+'.');
  $('math').textContent = 'Call value = share × '+amount(r.pot_if_called)+' BB after calling − '+amount(r.price)+' BB.';
  $('sample').textContent = 'deep01 chose '+r.observed+'.';
  $('mix').replaceChildren();
  for (const action of ['fold','call','raise']) {
    const entry = document.createElement('div');
    entry.append(element('dt',title(action)),element('dd',pct(r.probabilities[action])));
    $('mix').append(entry);
  }
  const common = Object.keys(r.probabilities).reduce((a,b)=>r.probabilities[a]>=r.probabilities[b]?a:b);
  $('context').textContent = r.observed==='raise'?'The quiz leaves the sampled raise unscored.':
    (common===r.observed?'The sample matches the most likely move.':
      'The random draw picked '+r.observed+', although deep01 chooses '+common+' more often.');
  $('practiceNumber').textContent = 'Practice hand '+r.number;
  $('next').textContent = index+1===queue.length?'See round summary':'Next hand →';
  $('feedback').hidden = false;
  $('verdict').focus({preventScroll:true});
  $('feedback').scrollIntoView({block:'nearest'});
}

function start(list,retry,focus=true) {
  queue = list;
  retrying = retry;
  misses = [];
  index = 0;
  showHand(focus);
}

$('fold').onclick = () => choose('fold');
$('call').onclick = () => choose('call');
$('next').onclick = () => {
  if (!answered || $('play').hidden) return;
  if (++index < queue.length) return showHand(true);
  $('play').hidden = true;
  $('finish').hidden = false;
  $('position').textContent = retrying?'Retry complete':'All hands complete';
  $('result').textContent = (queue.length-misses.length)+' of '+queue.length+' matched the weighted estimate.';
  $('recap').textContent = misses.length?'Retry only the hands you missed this round.':'You matched every decision this round.';
  $('retry').hidden = !misses.length;
  $('retry').textContent = 'Retry misses ('+misses.length+')';
  $('result').focus();
};
$('retry').onclick = () => start(misses,true);
$('restart').onclick = () => start(rows,false);
start(rows,false,false);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    pause()
    ROOT.mkdir(parents=True, exist_ok=True)
    with writer_lock(ROOT):
        run()
