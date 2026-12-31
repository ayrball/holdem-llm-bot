"""Opens a complete run, checks every hand again and writes the report.

    python -m strength.report data/strength/<name>
"""
from __future__ import annotations

import argparse
from functools import lru_cache
from pathlib import Path

from engine.deal import make_deal
from eval.hunl_progress import settle
from oracle.clean_data import flop_class, split_for
from strength import core, records, runner, stats

# The same names as in strength/opponents.py and bots.py, which are heavy to import.
NEEDED = dict(development=("cfr", "wiz", "wiz75", "shove", "pressure"),
              exploit=("flop-half", "flop-pot", "turn-half", "turn-pot", "river-pot", "river-2pot"),
              exam=("rock", "caller", "bluffer", "trapper", "oddsizes", "counter"))
APP, CANDIDATES = "app", ("price01", "deep01")
SHOWN = ("leg", "deal", "seat", "actions", "chips", "sources")


class Rejected(ValueError):
    """The run cannot be reported."""


def _need(ok, message):
    if not ok:
        raise Rejected(message)


@lru_cache(maxsize=None)
def _expected(run_key, block, split, count):
    return tuple(d.deal_key for d in core.deals(run_key, block, split, count))


def _in_split(key: str, split: str) -> bool:
    group = flop_class("".join(make_deal(*map(int, key.split(":"))).flop))
    return split_for(group) == split and group not in core.trained_boards()


def _check_key(folder: Path, plan: dict, digest: str):
    out, key, name = folder.parent, plan["run_key"], plan["name"]
    ledger = runner.read_json(out/"run_keys.json") if (out/"run_keys.json").exists() else {}
    entry = ledger.get(key)
    _need(entry and (entry["plan"] if name == entry["name"] else entry["repeats"].get(name)) == digest,
          f"The run key ledger does not list this run for the key {key!r}")
    for other in out.glob("*/plan.json"):
        theirs = runner.read_json(other)["plan"]
        if theirs["run_key"] == key and other.parent != folder:
            _need(theirs["name"] == entry["name"] or theirs["name"] in entry["repeats"],
                  f"Run key used twice: {key!r} by {name!r} and {other.parent.name!r}")


def load(run, check_files: bool = True):
    """Return (plan, {(opponent, arm, block): rows}) or raise Rejected."""
    folder = Path(run).resolve()
    _need((folder/"plan.json").is_file(), f"No run in {folder}")
    _need(not (folder/"FAILED").exists(), "This run failed and cannot be reported")
    _need((folder/"complete.json").is_file(), "The run is not complete")
    saved, done = runner.read_json(folder/"plan.json"), runner.read_json(folder/"complete.json")
    plan = saved["plan"]
    _need(runner.text_hash(plan) == saved["digest"] == done["plan"], "The plan was changed")
    _need(folder.name == plan["name"], "The folder name is not the name of the run")
    _check_key(folder, plan, saved["digest"])

    pairs = [(o, a) for o in plan["opponents"] for a in plan["arms"]]
    found = {p.relative_to(folder).as_posix() for p in folder.glob("*/*/*.json") if p.parts[-3] != "manifests"}
    wanted = {runner.block_path(folder, o, a, b).relative_to(folder).as_posix()
              for o, a in pairs for b in range(plan["blocks"])}
    _need(not wanted-found, f"Missing block: {', '.join(sorted(wanted-found)[:3])}")
    _need(not found-wanted, f"Extra block: {', '.join(sorted(found-wanted)[:3])}")

    files, manifests = {}, {}
    for o, a in pairs:
        name = done["manifests"].get(f"{o}/{a}")
        _need(name, f"No manifest for {o}/{a}")
        try:
            manifests[o, a] = made = runner.load_manifest(folder, name)
        except ValueError as error:
            raise Rejected(str(error)) from None
        for path, value in made["files"].items():
            _need(files.setdefault(path, value) == value, f"Changed file: two hashes of {path} in this run")
    if check_files:
        altered = records.changed(files)
        _need(not altered, f"Changed file since the run: {', '.join(altered[:5])}")

    rows, used = {}, set()
    for block in range(plan["blocks"]):
        shared = {}
        for o, a in pairs:
            where = f"opponent {o}, arm {a}, block {block}"
            data = runner.read_json(runner.block_path(folder, o, a, block))
            _need((data["opponent"], data["arm"], data["block"]) == (o, a, block), f"Wrong block in file: {where}")
            _need(data["hash"] == runner.text_hash(data["rows"]), f"Changed row: {where}")
            _need(data["manifest"] == done["manifests"][f"{o}/{a}"],
                  f"Blocks from different manifests for one arm and opponent: {where}")
            hands = data["rows"]
            _need(len(hands) == len(core.LEGS)*plan["count"], f"Wrong number of hands: {where}")
            keys = [h["deal"] for h in hands]
            count = plan["count"]
            _need(all(len(set(keys[leg*count:(leg+1)*count])) == count for leg in core.LEGS),
                  f"Repeated deal: {where}")
            _need(shared.setdefault(o, keys) == keys, f"Deals differ between arms: {where}")
            expected = _expected(plan["run_key"], block, plan["split"], count)
            for n, hand in enumerate(hands):
                leg, i = divmod(n, count)
                if hand["deal"] != expected[i]:
                    _need(_in_split(hand["deal"], plan["split"]), f"Wrong split of a flop: {where}, {hand['deal']}")
                    _need(False, f"Wrong deal: {where}, {hand['deal']}")
                _need(hand["leg"] == leg and hand["seat"] == (i+leg) % 2, f"Wrong seat order: {where}, hand {n}")
                try:
                    chips = settle(hand["deal"], hand["seat"], hand["actions"])
                except (ValueError, IndexError):
                    chips = None
                _need(chips == hand["chips"], f"Wrong payoff: {where}, {hand['deal']}")
            rows[o, a, block] = hands
        # All opponents play the same deals in the same block.
        _need(len({tuple(k) for k in shared.values()}) == 1, f"Deals differ between opponents: block {block}")
        _need(not used.intersection(expected), f"Repeated deal in another block: block {block}")
        used.update(expected)
    return plan, rows


def _values(plan, rows, opponent, arm) -> dict:
    return {b: sum(h["chips"] for h in rows[opponent, arm, b])/len(rows[opponent, arm, b])
            for b in range(plan["blocks"])}


def _not_judged(plan, test, base, candidate, folder, checked=True) -> list[str]:
    split = "test" if test == "exam" else "validation"
    arms = plan["arms"]
    checks = [(plan["registry"] is None, "it used a rehearsal registry"),
              (plan["repeat_of"] is None, "it is a repeat of another run"),
              (folder.parent == runner.OUT.resolve(), "it is outside data/strength"),
              (checked, "the project files were not checked"),
              (plan["blocks"] == 500, "it does not have 500 blocks"),
              (plan["count"] == core.DEALS, "a block does not have 100 deals"),
              (sorted(plan["opponents"].values()) == sorted(NEEDED[test]),
               f"a {test} test needs exactly these opponents: {', '.join(NEEDED[test])}"),
              (arms[base] == APP, "the base arm is not the app bot"),
              (arms.get(candidate) in CANDIDATES, "the new arm is not a candidate"),
              (plan["split"] == split, f"a {test} test needs {split} flops")]
    why = [why for ok, why in checks if not ok]
    if test == "exam" and not why:
        from strength import exam
        try:
            exam.gate(plan)
        except exam.Locked as error:
            why.append(str(error))
    return why


def _line(m) -> str:
    return f"{m['mean']:+.1f} ({m['low']:+.1f} to {m['high']:+.1f})"


def _markdown(out: dict) -> str:
    lines = [f"# Strength report: {out['name']}", "",
             f"Test: {out['test']}. {out['blocks']} blocks of {out['count']} deals. "
             "Results are BB/100 with 95% limits.", "",
             f"App bot (base): {out['base']}. New bot: {out['candidate'] or 'none'}.", ""]
    if out["not_judged"]:
        lines += [f"**No pass or fail: {'; '.join(out['not_judged'])}.**", ""]
    lines += ["Worst opponent first.", "",
              "| Opponent | Base result | New result | Gain | Words |", "|---|---|---|---|---|"]
    for row in out["opponents"]:
        lines.append(f"| {row['opponent']} | {_line(row['base'])} | {_line(row['new']) if row['new'] else '-'} "
                     f"| {_line(row['gain']) if row['gain'] else '-'} | {row['gain']['words'] if row['gain'] else '-'} |")
    if out["average"]:
        lines += ["", f"Average gain over opponents: {_line(out['average'])}. {out['average']['words']}."]
    if out["rules"]:
        lines += ["", "## Pass rules", ""]
        text = {True: "PASS", False: "FAIL", None: "NOT COMPLETE"}
        lines += [f"- {'NOT JUDGED' if out['not_judged'] else text[r['passed']]}: {r['rule']}" for r in out["rules"]]
        if not out["not_judged"]:
            lines += ["", f"**Result: {text[out['passed']]}**"]
    if out["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in out["warnings"]]
    return "\n".join(lines)+"\n"


def kind(plan) -> str:
    """The test that this plan belongs to, from its opponents."""
    names = set(plan["opponents"].values())
    return next((t for t, needed in NEEDED.items() if names & set(needed)), "development")


def _exploit(run, base: str, candidate: str, check_files: bool) -> dict:
    """The exploit test of the same two bots, judged again from its hands."""
    plan, rows = load(run, check_files)
    label = {name: arm for arm, name in plan["arms"].items()}
    _need(base in label and candidate in label, "The exploit run has other bots")
    why = _not_judged(plan, "exploit", label[base], label[candidate], Path(run).resolve(), check_files)
    _need(not why, f"The exploit run cannot be judged: {'; '.join(why)}")
    return stats.exploit({o: stats.paired(_values(plan, rows, o, label[base]), _values(plan, rows, o, label[candidate]))
                          for o in plan["opponents"]})


def report(run, test: str | None = None, base: str | None = None, candidate: str | None = None,
           probe_run=None, exploit_run=None, check_files: bool = True) -> dict:
    """Check the run, then save report.json and report.md in it and print the text.

    base and candidate are arm labels. By default they are the first and second arm.
    probe_run and exploit_run are folders of runs with the same two bots. A development pass needs both.
    """
    plan, rows = load(run, check_files)
    arms = list(plan["arms"])
    test = test or kind(plan)
    base = base or arms[0]
    candidate = candidate or next((a for a in arms if a != base), None)
    _need(test in NEEDED and base in arms and (candidate is None or candidate in arms),
          "Unknown test or arm")
    mine = {o: _values(plan, rows, o, base) for o in plan["opponents"]}
    out = dict(name=plan["name"], run_key=plan["run_key"], test=test, blocks=plan["blocks"], count=plan["count"],
               base=base, candidate=candidate, rules=[], passed=None,
               not_judged=_not_judged(plan, test, base, candidate, Path(run).resolve(), check_files),
               average=None, warnings=[] if check_files else ["Project files were not checked"])
    gains, news, probe, direct = {}, {}, None, None
    if probe_run and candidate:
        from strength import weakness
        probe = out["probe"] = weakness.rule(probe_run, plan["arms"][base], plan["arms"][candidate])
    if exploit_run and candidate:
        direct = out["exploit"] = _exploit(exploit_run, plan["arms"][base], plan["arms"][candidate], check_files)
    if candidate:
        news = {o: _values(plan, rows, o, candidate) for o in plan["opponents"]}
        gains = {o: stats.paired(mine[o], news[o]) for o in plan["opponents"]}
        result = stats.development(gains, probe, direct) if test == "development" else getattr(stats, test)(gains)
        order = list(result["opponents"])
        out.update(rules=result["rules"], average=result["average"],
                   passed=None if out["not_judged"] else result["passed"])
        if out["not_judged"]:
            for rule in out["rules"]:
                rule["passed"] = None
    else:
        order = sorted(mine, key=lambda o: sum(mine[o].values()))
    out["opponents"] = [dict(opponent=o, base=stats.measure(mine[o]),
                             new=stats.measure(news[o]) if candidate else None,
                             gain=stats.measure(gains[o]) if candidate else None) for o in order]
    for row in out["opponents"]:
        warning = (row["gain"] or row["base"])["group_check"]["warning"]
        if warning:
            out["warnings"].append(f"{row['opponent']}: {warning}")
    if out["average"] and out["average"]["group_check"]["warning"]:
        out["warnings"].append(f"Average: {out['average']['group_check']['warning']}")
    text = _markdown(out)
    runner.write_json(Path(run)/"report.json", out)
    (Path(run)/"report.md").write_text(text, encoding="utf-8")
    print(text)
    return out


def _different(a: list, b: list) -> int:
    pick = lambda h: [h[k] for k in SHOWN if k != "leg"]+[h["leg"]]
    return sum(pick(x) != pick(y) for x, y in zip(a, b)) + abs(len(a)-len(b))


def compare(run_a, run_b) -> int:
    """The number of different hands in two complete runs: deal, seat, moves, chips and labels."""
    a, b = load(run_a, False)[1], load(run_b, False)[1]
    return sum(_different(a.get(k, []), b.get(k, [])) for k in a.keys() | b.keys())


def compare_arms(run, one: str, two: str) -> int:
    """The number of different hands between two arms of one run."""
    plan, rows = load(run, False)
    _need(one in plan["arms"] and two in plan["arms"], "Unknown arm")
    return sum(_different(rows[o, one, b], rows[o, two, b])
               for o in plan["opponents"] for b in range(plan["blocks"]))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m strength.report", description="Check a run and report it")
    p.add_argument("run")
    p.add_argument("--test", choices=tuple(NEEDED))
    p.add_argument("--base")
    p.add_argument("--candidate")
    p.add_argument("--probe", help="run of probe matches with the same two bots")
    p.add_argument("--exploit", help="run against the exploit players with the same two bots")
    p.add_argument("--no-file-check", action="store_true", help="do not hash the project files again")
    a = p.parse_args(argv)
    report(a.run, a.test, a.base, a.candidate, a.probe, a.exploit, check_files=not a.no_file_check)


if __name__ == "__main__":
    main()
