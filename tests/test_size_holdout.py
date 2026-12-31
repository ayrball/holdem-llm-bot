from collections import Counter

import pytest
from pokerkit import StandardHighHand

from eval.size_holdout import check_partition, pair_keys, slice_results
from learning import drills
from serve import api


def test_pair_exclusion_keeps_both_directions_for_each_file():
    old = [dict(file="x",combo="2d2c",hide="33",keep="75"),
           dict(file="x",combo="2d2c",hide="75",keep="33")]
    prior = pair_keys(old)
    assert prior == {("x","2d2c")}
    for bad in (old[:1],old+old,[old[0],dict(old[1],file="y")],[],[dict(old[0],keep="33")]):
        with pytest.raises(ValueError):
            pair_keys(bad)
    new = {("y","2d2c")}
    check_partition(prior | new,prior,new)
    for available,current in [(prior | new,prior | new),(prior | new,set()),(prior,new),
                              (prior | new | {("z","2d2c")},new)]:
        with pytest.raises(ValueError):
            check_partition(available,prior,current)


def test_slice_report_keeps_arms_separate():
    common = dict(starting_pot=500, hide="33", group="a", strength="One pair",
                  baseline=[.5]*5, candidate=[.3]*5, capped=[.4]*5)
    slices = slice_results([common,dict(common, group="b", capped=[.1]*5)])
    hand = slices["strength"]["One pair"]
    assert hand["groups"] == hand["rows"] == 2
    assert hand["baseline"]["tv"] == .5 and hand["candidate"]["tv"] == .3
    assert hand["capped"]["tv"] == .25
    assert slices["group"]["a"]["capped"]["tv"] == .4


def test_filter_counts_match_every_practice_combination():
    reference = {}
    for key,row in drills._bank().items():
        label=StandardHighHand.from_game("".join(row["hole"]), "".join(row["board"])).entry.label.value
        reference[key]=dict(street=str(row["street"]), seat=str(row["seat"]),
                            pot_type=row["pot_type"],strength=label)
    for selection in {tuple(r.items()) for r in reference.values()}:
        filters=dict(selection)
        keys,choices=drills.practice_pool(filters)
        assert set(keys)=={k for k,v in reference.items() if v==filters}
        for field,counts in choices.items():
            assert counts==Counter(v[field] for v in reference.values()
                if all(v[k]==x for k,x in filters.items() if k!=field))
        question=api("/api/drill",dict(filters=filters,previous=keys[0]))
        assert question["key"] in keys and question["pool"]==len(keys)
        assert not {"best","evs","mix","strength"} & question.keys()
        if len(keys)>1:
            assert question["key"]!=keys[0]
        assert api("/api/grade",dict(key=question["key"],index=0))["strength"]==filters["strength"]


def test_review_and_invalid_filters():
    question=api("/api/drill",dict(key=next(iter(drills._bank()))))
    assert sum(question["choices"]["strength"].values())==drills.count()
    for filters in ({"strength":"invented"},{"strength":17},{"best":"0"},{"strength":[]}):
        with pytest.raises(ValueError):
            api("/api/drill",dict(filters=filters,previous=""))

def test_secondary_review_exposes_small_group_regression():
    from eval.size_holdout import review_slices
    good = dict(starting_pot=500, hide="33", group="a", strength="High card",
                baseline=[.5]*5, candidate=[.3]*5, capped=[.2]*5)
    bad = dict(good,strength="Two pair",capped=[.1,.6,.1,.1,.1])
    report = dict(direct=dict(passes_screen=False),capped=dict(passes_screen=True),
                  slices=slice_results([good]*10+[bad]))
    review=review_slices(report)
    assert not review["direct"]["passes_slice_checks"]
    assert not review["capped"]["passes_slice_checks"]
    assert len(review["capped"]["regressions"])==1
    assert review["capped"]["regressions"][0]["label"]=="Two pair"
