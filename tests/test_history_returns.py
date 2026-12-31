import pytest

from eval.history_returns import Returns, band, BANDS


@pytest.mark.parametrize("chips,group", [(0,0), (999,0), (1000,1), (4999,1),
                                          (5000,2), (19999,2), (20000,3)])
def test_signed_boundaries(chips,group):
    assert band(chips) == band(-chips) == BANDS[group]


@pytest.mark.parametrize("chips", [20001,-20001,0.5,True])
def test_bad_result(chips):
    with pytest.raises(ValueError):
        band(chips)


def test_each_cut_reconciles_and_ties_count_once():
    rows = [{"seat":1,"chips":-50,"actions":"fold"},
            {"seat":0,"chips":20000,"actions":"allin:20000/call"},
            {"seat":0,"chips":0,"actions":"allin:20000/call"}]
    table = Returns()
    table.update(rows[:1])
    table.update(rows[1:])
    result = table.summary(3,19950,1)
    assert result["ending"]["Fold"]["lost"] == 50
    assert result["amount"]["under 10"]["hands"] == 2
    assert result["amount"]["200"]["won"] == 20000
    assert result["seat"]["Big blind"]["contribution"] == pytest.approx(20000/3)
    for view in result.values():
        assert sum(r["hands"] for r in view.values()) == 3
        assert sum(r["contribution"] for r in view.values()) == pytest.approx(6650)
    for args in ((3,19950,0), (3,19949,1), (2,19950,1)):
        with pytest.raises(ValueError):
            table.summary(*args)

