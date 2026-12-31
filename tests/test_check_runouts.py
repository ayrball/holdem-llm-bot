"""Synthetic checks for the independent board and report verifier."""
import json
from types import SimpleNamespace

import pytest
from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK
from engine.deal import make_deal
from scripts import check_runouts as verify
from eval.history_runouts import boards


def rows(seed=0, n=8):
    return boards(make_deal(2912260606,seed).deck[:n])


def test_checks_every_board_against_pokerkit_and_tracks_reordered_rows():
    check=verify.Comparisons()
    for n in (7,8):
        batch=rows(n=n)
        signs=[]
        for row in batch:
            cards="".join(CANONICAL_DECK[i] for i in row)
            a,b=(StandardHighHand.from_game(cards[i:i+4],cards[8:]) for i in (0,4))
            signs.append(int(a>b)-int(a<b))
        assert check(batch)==signs
        assert check(batch[::-1])==signs[::-1]
    assert len(check.prefixes)==2 and check.samples==1034


def test_detects_missing_or_duplicate_cards_even_on_repeated_checks():
    check=verify.Comparisons()
    batch=rows()
    check(batch)
    for changed in (batch[:-1],batch[:-1]+batch[:1],batch[:-1]+rows(1)[:1],
                    [(r[1],)+r[1:] for r in batch]):
        with pytest.raises(ValueError):
            check(changed)


def test_detects_offsetting_gpu_errors_even_if_total_agrees():
    def swapped(batch):
        signs=list(map(verify.cpu_sign,batch))
        i=next(i for i,s in enumerate(signs) if s!=signs[0])
        signs[i],signs[0]=signs[0],signs[i]
        return signs
    with pytest.raises(ValueError,match="individual board"):
        verify.Comparisons(swapped)(rows(n=7))


def test_matching_reports_must_use_same_cards(tmp_path,monkeypatch):
    path=tmp_path/"report.json"
    path.write_text(json.dumps({"all":1}),encoding="utf8")
    def report(seed,value=1):
        def run(check):
            check(rows(seed))
            return {"all":value}
        return SimpleNamespace(OUT=tmp_path,audit=run)
    sample=report(0)
    different=report(1)
    mismatch=report(0,True)
    monkeypatch.setattr(verify,"history_runouts",sample)
    monkeypatch.setattr(verify,"runout_influence",sample)
    assert verify.verify(verify.Comparisons())==(1,44)
    for changed,message in ((different,"different exposed"),(mismatch,"totals differ")):
        monkeypatch.setattr(verify,"runout_influence",changed)
        with pytest.raises(ValueError,match=message):
            verify.verify(verify.Comparisons())
    assert path.read_text(encoding="utf8")==json.dumps({"all":1})

