"""Score all reachable half-pot hands from a separate validation run."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import gzip
import json
from statistics import mean

from pokerkit import StandardHighHand
from engine.cards import parse_cards
from eval.flop_probe import BOARDS, ROOT, menu_for
from eval.hidden_size import score
from eval.live_replay import game_for
from learning import portable, strategy
from oracle import precompute as pc
from oracle.clean_data import flop_class, hand_error, split_for
from oracle.decision import replay
from riverlab import fallback


def response(directory, run):
    board, name = run["board"], run["pot_type"]
    menu = menu_for(name, 50)
    cfg = run["config"]
    inputs = pc.pot_inputs(name, .05)
    file = directory / (board + ".jsonl.gz")
    if (board not in BOARDS or split_for(flop_class(board)) != "validation"
            or run["menu"] != menu.menu_id or directory.name != menu.menu_id
            or cfg["sizing"] != menu.gtopen_spot_sizes()
            or cfg["menu"] != menu.menu_id or cfg["pot_type"] != name
            or cfg["target"] != .5 or cfg["range_cutoff"] != .05
            or cfg["rake_pct"] or cfg["rake_cap"]
            or cfg["server_sha256"] != pc.sha256(pc.SERVER_EXE)
            or any(cfg[k] != v for k, v in inputs.items())
            or any(run[k] != inputs[k] for k in ("pot", "stack"))
            or any(run["range_"+k] != inputs[k] for k in ("ip", "oop"))
            or not pc.reusable(run, cfg, pc.fingerprint(cfg), file)):
        raise ValueError("Invalid validation solve")
    index = menu.ip[0].bet.index("50") + 1
    with gzip.open(file) as f:
        matches = [n for n in map(json.loads, f) if n["path"] == [
            {"type":"action", "index":0}, {"type":"action", "index":index}]]
    node, = matches
    replay(node, run["pot"], run["stack"], set(parse_cards(board)), menu=menu)
    if "".join(node["board"]) != board or node["pot"] != run["pot"] * 1.5:
        raise ValueError("Unexpected price or board")
    # Replay the actual integer bet with the normal released game menu.
    opening = ("raise:200", "call") if name == "minraise200_lab" else None
    game = game_for(dict(node, path=[]), run, opening=opening)
    game.apply("check")
    game.apply(f"bet:{int(run['pot'] / 2)}")
    s = game.snapshot(0)
    if (not game.off_tree or s.pot != node["pot"] or s.legal[:2] != ("fold", "call")
            or not s.legal[3].startswith("allin:") or
            s.legal[2] != f"raise:{int(node['actions'][2]['amount'] + .5)}"):
        raise ValueError("Unmatched menu")
    hands = []
    seen = set()
    for h in node["hands"]:
        err = hand_error(h, set(s.board), 3)
        if err in ("zero_reach", "zero_valid"):
            continue
        key = frozenset(parse_cards(h["combo"]))
        if err or key in seen:
            raise ValueError(err or "Duplicate hand")
        seen.add(key)
        hands.append(h)
    if not hands:
        raise ValueError("Missing labels")
    return s, hands


def evaluate(block):
    state, hands = block
    result = []
    for h in hands:
        s = replace(state, hole_own=tuple(parse_cards(h["combo"])))
        old = replace(s, legal=(*s.legal[:2], s.legal[-1]))
        control = replace(s, legal=s.legal[:3])
        live = fallback(old)[0]
        ref = fallback(control)[0]
        new = strategy.half_pot_response(s)
        if not new or set(new) != set(control.legal):
            raise ValueError("Missing estimate")
        def metrics(mix):
            return score([mix[t] for t in control.legal], h, s.pot)[:2]
        # No value for shoving. Only compare the grouped action frequencies.
        grouped = sum(abs(live[k]-v) for k, v in zip(old.legal, h["strategy"], strict=True))/2
        strength = StandardHighHand.from_game(h["combo"], "".join(s.board)).entry.label.value
        result.append(dict(board="".join(s.board), combo=h["combo"], pot=s.pot, strength=strength,
                           live_tv=grouped, control=metrics(ref), model=metrics(new),
                           solver_raise=h["strategy"][2], model_raise=new[s.legal[2]],
                           control_raise=ref[s.legal[2]], live_shove=live[s.legal[3]]))
    return result


def summary(rows):
    return dict(n=len(rows), live_tv=mean(r["live_tv"] for r in rows),
                **{f"{arm}_{key}":mean(r[arm][i] for r in rows)
                   for arm in ("control", "model") for i, key in enumerate(("gap", "tv"))},
                **{key:mean(r[key] for r in rows) for key in (
                    "solver_raise", "model_raise", "control_raise", "live_shove")})


def run(name, workers, minraise=False):
    if not name.isalnum():
        raise ValueError("Invalid run name")
    folder = ROOT / name
    todo = []
    for pot in (("minraise200_lab",) if minraise else ("srp200_lab","3bp200_lab")):
        directory = folder / menu_for(pot, 50).menu_id
        records = pc.latest_rows(directory / "manifest.jsonl")
        if set(records) != set(BOARDS):
            raise ValueError("Missing or unexpected validation boards")
        for board in BOARDS:
            s, hands = response(directory, records[board])
            todo.extend((s, hands[i:i+48]) for i in range(0, len(hands), 48))
    digest = pc.sha256(portable.WEIGHTS)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = [row for block in pool.map(evaluate, todo) for row in block]
    if digest != pc.sha256(portable.WEIGHTS):
        raise ValueError("Weights changed")
    report = dict(overall=summary(rows), weights=digest)
    for key in ("board", "strength", "pot"):
        report[key] = {k:summary([r for r in rows if r[key] == k]) for k in sorted({r[key] for r in rows})}
    with (folder/"scores.jsonl").open("x") as f:
        for row in rows:
            f.write(json.dumps(row, allow_nan=False)+"\n")
    with (folder/"summary.json").open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    print(report["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--minraise", action="store_true")
    options = parser.parse_args()
    run(options.run, options.workers, options.minraise)
