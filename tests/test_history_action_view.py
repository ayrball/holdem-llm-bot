"""Use tiny synthetic totals to verify the offline report's consistency checks."""
from copy import deepcopy
import json

import pytest

from eval.history_action_view import CHANGES, validate, panel
from eval.history_dashboard import display_change


def sample():
    def row(count, chips=0):
        return dict(hands=count, delta=chips, bb100=chips/2000,
                    interval95=[-0.2,0.4] if count else None)
    small = {k:row(0) for k in (*CHANGES, "total")}
    large = deepcopy(small)
    large["fold to raise"] = row(2, 350)
    large["total"] = row(2, 350)
    data = dict(match=row(2000,320), opponent=row(1,-30), same=row(1997),
                large=large, small=small, both=deepcopy(large))
    return data, dict(paired_hands=2000, bb100=0.16, interval95=[-0.2,0.4])


def test_optional_panel(tmp_path):
    assert panel(tmp_path, {}, {}, display_change) == ""
    data, ref = sample()
    report = tmp_path/"history_action_changes01"
    report.mkdir()
    (report/"report.json").write_text(json.dumps(dict(cfr=dict(all=data,retained=data))))
    result = panel(tmp_path,dict(cfr=dict(all=ref,retained=ref)),dict(cfr="<example>"),display_change)
    assert result.count("<table>") == 6
    assert "&lt;example&gt;" in result and "<example>" not in result
    assert "Fold &rarr; raise" in result
    assert "&mdash;" in result


@pytest.mark.parametrize("bad", ["negative count","interval","sample","price","action","missing","both","empty"])
def test_invalid_action_report(bad):
    data, ref = sample()
    if bad == "negative count":
        data["same"]["hands"] = -1
    elif bad == "interval":
        data["opponent"]["interval95"] = [0, float("inf")]
    elif bad == "sample":
        ref["interval95"] = [-0.1,0.1]
    elif bad == "price":
        data["large"]["total"]["bb100"] = 0
    elif bad == "action":
        data["large"]["fold to raise"]["hands"] = 3
    elif bad == "missing":
        del data["small"]["size"]
    elif bad == "both":
        data["both"]["total"]["hands"] = 3
        data["both"]["fold to raise"]["hands"] = 3
    else:
        data["small"]["size"]["interval95"] = [0,0]
    with pytest.raises(ValueError):
        validate(data,ref)


@pytest.mark.parametrize("error", ["hands","replayed","reply","chips","range","blocks"])
def test_raise_replies(error):
    from eval.history_action_view import raise_replies
    data, _ = sample()
    total = dict(hands=2, active_blocks=2, delta=350, bb100=350/2000, omit_one_range=[0.06,0.20])
    empty = dict(hands=0, active_blocks=0, delta=0, bb100=0, omit_one_range=None)
    replay = dict(paired_hands=2000, changed=3, replayed=6, raises=total,
                  replies=dict(fold=empty, call=deepcopy(total), **{"raise":empty}))
    html = raise_replies(data, replay, display_change)
    assert "After 2 raises" in html and "width:100.000%" in html
    assert "+0.06 to +0.20" in html
    if error == "hands":
        replay["paired_hands"] += 200
    elif error == "replayed":
        replay["replayed"] -= 1
    elif error == "reply":
        del replay["replies"]["call"]
    elif error == "chips":
        replay["replies"]["call"].update(delta=320,bb100=320/2000)
    elif error == "range":
        total["omit_one_range"] = [0.19,0.20]
    else:
        total["active_blocks"] = 3
    with pytest.raises(ValueError):
        raise_replies(data, replay, display_change)

