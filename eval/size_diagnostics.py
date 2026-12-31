"""Decompose saved size-transfer errors. This reuses validation data only.

Grouped action errors can be compared across menus. Never score an all-in
with a smaller raise's EV. The reverse direction supplies the same-size model
prediction for each target, so no candidate needs to be retrained or changed.
"""
import argparse
from collections import Counter, defaultdict
import json
from math import isclose
from pathlib import Path
from statistics import mean

from pokerkit import StandardHighHand

from eval.calibration import checked_path
from eval.hidden_size import score, solved_sizes
from eval.raise_cap import cap_raise
from eval.size_holdout import ROOT, fingerprints, pair_keys
from learning import drills
from oracle.clean_data import flop_class


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decompose(row, reverse, hand):
    require((row["file"], row["combo"], row["hide"], row["keep"], row["strength"]) ==
            (reverse["file"], reverse["combo"], reverse["keep"], reverse["hide"], reverse["strength"]),
            "Wrong paired decision")
    require(row["target_raise"] == reverse["source_raise"] and row["source_raise"] == reverse["target_raise"],
            "Different raise menu")
    require(row["solver"] == hand["strategy"], "Solver label mismatch")
    require(row["adjusted"] == cap_raise(row["transfer"], row["source_raise"], row["target_raise"]),
            "Cap mismatch")
    pot = row["solver_pot"]
    def tv(p):
        require(all(0 <= v <= 1 for v in p) and isclose(sum(p), 1., abs_tol=1e-6), "Bad distribution")
        return sum(abs(x-y) for x,y in zip(p,hand["strategy"],strict=True))/2
    control, direct, capped = row["control"], row["transfer"], row["adjusted"]
    exact = reverse["transfer"]
    for p,key in ((control,"baseline"),(direct,"candidate"),(capped,"capped")):
        require(score(p,hand,pot) == row[key], "Recorded score mismatch")
    a,b,c,d = (score(p,hand,pot)[0] for p in (control,exact,direct,capped))
    shifted = direct[2]-capped[2]
    edge = (hand["evs"][2]-hand["evs"][1])/pot
    require(isclose(d-c,shifted*edge,abs_tol=1e-10), "Unexplained cap effect")
    require(isclose(row["live"][0],control[0],abs_tol=1e-10), "Menu changed fold probability")
    return dict(live_group_tv=tv(row["live"]), control_tv=tv(control), model_tv=tv(exact),
                direct_tv=tv(direct), capped_tv=tv(capped),
                live_menu_tv_delta=tv(row["live"])-tv(control),
                live_menu_raise_delta=row["live"][2]-control[2],
                model_tv_delta=tv(exact)-tv(control),
                size_tv_delta=tv(direct)-tv(exact), cap_tv_delta=tv(capped)-tv(direct),
                control_gap=a, model_gap=b, direct_gap=c, capped_gap=d,
                model_gap_delta=b-a, size_gap_delta=c-b, cap_gap_delta=d-c,
                raise_over_call=edge, raise_better=float(edge>0), moved_to_call=shifted,
                solver_raise=hand["strategy"][2], control_raise=control[2],
                same_size_raise=exact[2], direct_raise=direct[2], capped_raise=capped[2],
                live_allin=row["live"][2])


def diagnostic(rows, records):
    pair_keys(rows)
    indexed = {(r["file"],r["combo"],r["hide"]):r for r in rows}
    buckets = defaultdict(list)
    by_file = defaultdict(list)
    for row in rows:
        by_file[row["file"]].append(row)
    require(set(by_file) == set(records), "Unexpected files")
    for filename, items in by_file.items():
        record = records[filename]
        nodes = solved_sizes(ROOT,record)
        for row in items:
            hidden = row["hide"]
            game, labels, pot = nodes[hidden]
            category = StandardHighHand.from_game(row["combo"], record["run"]["board"]).entry.label.value
            require(category == row["strength"] and row["group"] == record["flop_class"]
                    and row["starting_pot"] == record["run"]["pot"] and pot == row["solver_pot"]
                    and row["target_raise"] == game.legal()[-1] and row["call"] == game.bounds().call_add
                    and row["live_raise"] == f"allin:{game.bounds().agg_max_to}", "Incorrect context")
            other = indexed[filename,row["combo"],row["keep"]]
            values = decompose(row, other, labels[row["combo"]])
            for key in ("all", f"hide_{hidden}", category, f"{category}/hide_{hidden}",
                        f"{category}/hide_{hidden}/{row['starting_pot']}"):
                buckets[key].append(values)
    return {k:dict(rows=len(items), **{field:mean(item[field] for item in items) for field in items[0]})
            for k,items in sorted(buckets.items())}


def coverage(bank):
    groups = defaultdict(list)
    for r in bank.values():
        label = drills.made_hand("".join(r["hole"]), "".join(r["board"]))
        groups[label].append(r)
    result = {}
    for label, group in groups.items():
        result[label] = dict(drills=len(group),flop_classes=len({flop_class("".join(r["board"][:3])) for r in group}),
                             streets=Counter(r["street"] for r in group),seats=Counter(r["seat"] for r in group),
                             pots=Counter(r["pot_type"] for r in group))
    return result


def run(source, out):
    summary = json.loads((source/"summary.json").read_text())
    require(summary["split"] == "validation" and summary["freeze"] == fingerprints(), "Incompatible holdout")
    records = list(map(json.loads, (ROOT/"validation/manifest.jsonl").read_text().splitlines()))
    files = [checked_path(ROOT,r) for r in records]
    require(len(set(files)) == len(files), "Duplicate file")
    with (source/"pairs.jsonl").open() as f:
        rows = list(map(json.loads,f))
    require(len(rows)==2*summary["remaining_pairs"], "Incomplete holdout")
    metrics = diagnostic(rows,{r["file"]:r for r in records})
    for category, group in summary["slices"]["strength"].items():
        result = metrics[category]
        require(result["rows"] == group["rows"], "Missing category")
        for key,arm in (("control","baseline"),("direct","candidate"),("capped","capped")):
            for short, full in (("gap","gap_pot"),("tv","tv")):
                require(isclose(result[key+"_"+short],group[arm][full],abs_tol=1e-10), "Changed aggregate")
    output = dict(split="validation", source=source.name, metrics=metrics, practice=coverage(drills._bank()))
    out.parent.mkdir(exist_ok=True,parents=True)
    with out.open("x") as f:
        json.dump(output,f,indent=2,allow_nan=False)
    for key,values in metrics.items():
        if key.count("/")<=1:
            print(key, values["rows"], *(round(100*values[field],3) for field in (
                "live_menu_tv_delta","model_tv_delta","size_tv_delta","cap_tv_delta",
                "size_gap_delta","cap_gap_delta","raise_over_call","moved_to_call")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    run(**vars(parser.parse_args()))
