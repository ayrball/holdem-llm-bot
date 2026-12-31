"""Keep the Windows app's asset set aligned with the local server."""
import sys

import pytest

from scripts import package
import serve


def test_web_files_match_only_served_assets():
    assets = {"web/"+filename for filename,_ in serve.ASSETS.values()}
    assert "web" not in package.DATA
    assert {p for p in package.DATA if p.startswith("web/")} == assets
    assert all((package.ROOT/path).is_file() for path in assets)
    assert all(not p.startswith(("data/candidates", "data/validation", "data/clean")) for p in package.DATA)


@pytest.mark.parametrize("args", [
    ["--test-session"], ["--port", "0", "--test-session"],
    ["--test-session", "--no-browser"], ["--test-session", "--port", "8741", "--no-browser"],
])
def test_test_mode_needs_a_private_port_and_no_browser(monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["serve.py", *args])
    monkeypatch.setattr(serve, "ThreadingHTTPServer", lambda *_: pytest.fail("Unexpected server"))
    with pytest.raises(SystemExit) as problem:
        serve.main()
    assert problem.value.code == 2



def test_chip_audit_accepts_split_and_detects_bad_totals():
    from scripts.check_local_tables import audit

    moves = [dict(seat=1,street=0,token="allin:20000",add=19950),
             dict(seat=0,street=0,token="call",add=19900)]
    notes = [dict(seat=m["seat"],street=0,action=m["token"],mix={m["token"]:1}) for m in moves]
    notes[0]["sizing"]=dict(low=200,high=20000,total=20000,pot=20100,call=19900,menu=[250,20000])
    split = dict(seat=1,history=moves,review=notes,over=True,pot=40000,returned=0,returned_to=None,
                 legal=[],min_to=None,max_to=None,bets=[0,0],call_add=0,street=3,
                 villain=["3s","6s"],hole=["4s","7c"],board=["Tc","Jc","Qc","Kc","Ac"],
                 profit=0,stacks=[20000,20000])
    audit(split)
    for change in (dict(profit=1),dict(returned=100),dict(stacks=[20001,19999]),
                   dict(villain=["4s","6s"]),dict(pot=39999)):
        with pytest.raises(AssertionError):
            audit({**split,**change})


def test_chip_audit_rejects_folded_opponent_leaks():
    from scripts.check_local_tables import audit

    row = dict(seat=0,history=[dict(seat=1,street=0,token="fold",add=0)],
               review=[dict(seat=1,street=0,action="fold",source="Hidden hand",mix={})],
               legal=[],min_to=None,max_to=None,bets=[0,0],call_add=0,street=0,hole=["As","Kc"],board=[],
               over=True,pot=100,returned=50,returned_to=0,stacks=[20050,19950],profit=50,villain=[],showdown="")
    audit(row)
    for change in [dict(villain=["4s","6s"]),dict(hole=["Ac","Ac"]),dict(hole=["Ah","Xc"]),
                   dict(board=["Ac","Kh","7c"]),dict(street=1,board=["Ac","Kh","7c"])]:
        with pytest.raises(AssertionError):
            audit(dict(row,**change))
    with pytest.raises(AssertionError):
        audit(dict(row,review=[dict(row["review"][0],mix={"fold":1})]))



def test_isolated_source_only_has_the_app(tmp_path):
    from scripts.local_test_server import SOURCE_FILES, stage_source, WEB_FILES
    stage_source(tmp_path)
    staged={path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert len(SOURCE_FILES)==len(staged)
    assert {p for p in staged if p.startswith("web/")}=={"web/"+p for p in WEB_FILES}
    assert set(WEB_FILES)=={name for name,_ in serve.ASSETS.values()}
    assert not (tmp_path/"data").exists()
    assert not any(name.startswith(("third_party/","tests/","dist/")) for name in staged)



def test_table_audit_rejects_wrong_public_state_at_equal_total():
    from scripts.check_local_tables import audit

    actions=[dict(seat=1,street=0,token="raise:250",add=200),
             dict(seat=0,street=0,token="call",add=150),
             dict(seat=0,street=1,token="bet:300",add=300)]
    row=dict(seat=1,street=1,history=actions,over=False,stacks=[19450,19750],
             min_to=600,max_to=19750,legal=["fold","call","raise:750","allin:19750"],
             pot=800,call_add=300,bets=[300,0],hole=["Th","9s"],board=["Ad","Kd","8h"],
             review=[],villain=[],showdown="")
    audit(row)
    for field,value in (("seat",0),("street",2),("board",["Ad","Kd","9s"]),("bets",[400,100])):
        with pytest.raises(AssertionError):
            audit({**row,field:value})
    for field,value in (("token","raise:300"),("token","bet:301"),("street",0),("seat",1)):
        with pytest.raises(AssertionError):
            audit(dict(row,history=[*actions[:-1],{**actions[-1],field:value}]))

