"""The web table over real HTTP, with fast scripted opponents in place of the solver."""
import json
import random
import threading
import time

import pytest
import requests

from eval.bots import ScriptedBot
from ui.server import Table, make_server


@pytest.fixture
def site(tmp_path):
    made = []

    def start(bot, reviewer=None):
        table = Table(bot, tmp_path, seed=918273645546372, reviewer=reviewer)
        server = make_server(table, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return table, f"http://127.0.0.1:{server.server_port}"
    yield start
    for s in made:
        s.shutdown()
        s.server_close()


def settled(url) -> dict:
    for _ in range(400):
        s = requests.get(url + "/api/state", timeout=5).json()
        if s["over"] or s["error"] or "turn" in s:
            return s
        time.sleep(0.01)
    raise AssertionError("the bot never answered")


def act(url, s, kind, to=None):
    return requests.post(url + "/api/act", json={"seq": s["seq"], "kind": kind, "to": to}, timeout=5)


def test_plays_hands_without_leaking_the_bots_cards(site, tmp_path):
    table, url = site(ScriptedBot("offmenu_prober"))
    rng, hands, showdowns = random.Random(4), 0, 0
    while hands < 40:
        s = settled(url)
        theirs = set(table.hand.snapshot(1 - table.human).hole_own)
        if s["over"]:
            hands += 1
            showdowns += not s["folded"]
            assert (s["bot_hole"] is None) == s["folded"]
            assert s["folded"] or set(s["bot_hole"]) == theirs
            assert s["net"] == sum(r["won"] for r in table.results)
            assert requests.post(url + "/api/next", json={"seq": s["seq"]}, timeout=5).ok
            continue
        text = json.dumps(s)
        assert "bot_hole" not in s and str(table.seed) not in text and not any(f'"{c}"' in text for c in theirs)
        t = s["turn"]
        assert sum(s["stacks"]) + s["pot"] == 40_000
        for z in t["sizes"]:
            assert t["min"] <= z["to"] < t["max"]
        if t["min"] and rng.random() < 0.4:
            r = act(url, s, "raise", rng.choice(t["sizes"])["to"] if t["sizes"] else t["min"])
        else:
            r = act(url, s, "call" if t["call"] else "check")
        assert r.ok, r.text
    assert showdowns > 5
    rows = [json.loads(x) for x in next(tmp_path.glob("*.jsonl")).read_text().splitlines()]
    assert len(rows) == 40 and sum(r["won"] for r in rows) == table.net


def test_rejects_bad_requests(site):
    _, url = site(ScriptedBot("check_call"))
    s = settled(url)
    assert s["button"] and s["turn"]["call"] == 50 and s["pot"] == 150
    assert s["turn"]["sizes"][1]["to"] == 250                            # the preselected size is the solution's
    assert act(url, s, "raise", 150).status_code == 422                 # below the minimum raise
    assert act(url, s, "raise", "300").status_code == 422
    assert act(url, s, "check").status_code == 422
    assert act(url, {"seq": 7}, "call").status_code == 409              # stale page
    assert requests.post(url + "/api/next", json={"seq": s["seq"]}, timeout=5).status_code == 409
    assert requests.post(url + "/api/act", data="seq=0&kind=fold", timeout=5).status_code == 415
    assert requests.post(url + "/api/act", data="[1]", headers={"Content-Type": "application/json"}, timeout=5).status_code == 400
    assert requests.get(url + "/api/state", headers={"Host": "evil.example"}, timeout=5).status_code == 403
    assert settled(url)["seq"] == s["seq"]                               # nothing got through
    first = act(url, s, "call")
    assert first.ok and act(url, s, "call").status_code == 409           # a double click counts once


def test_a_bot_crash_voids_the_hand_and_play_goes_on(site):
    class Crashes(ScriptedBot):
        def act(self, snap):
            raise RuntimeError("injected")
    table, url = site(Crashes("check_call"))
    s = settled(url)
    act(url, s, "call")
    s = settled(url)
    assert "void" in s["error"] and s["net"] == 0
    assert requests.post(url + "/api/next", json={"seq": s["seq"]}, timeout=5).ok
    assert table.hand_no == 1


def test_reviews_reach_the_page_and_a_failed_one_is_reported(site, tmp_path):
    from agent.review import Grade

    class Fake:
        calls = 0

        def review(self, hand, seat):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("injected")
            return [Grade(0, "preflop", hand.history[0].token, "mistake", "solved", 120, "call", "Because."),
                    Grade(1, "flop", "check", "possible", "estimate", 900)]
    _, url = site(ScriptedBot("check_call"), Fake())
    for hand in (1, 2):
        s = settled(url)
        while not s["over"]:
            act(url, s, "fold" if s["turn"]["fold"] else "check")
            s = settled(url)
        for _ in range(200):
            r = requests.get(f"{url}/api/review/{hand}", timeout=5).json()
            if r["review"] != "working":
                break
            time.sleep(0.01)
        if hand == 1:
            assert (r["review"], r["mistakes"], r["cost"], r["graded"]) == ("done", 1, 120, 1)       # the estimate is not added up
            assert [g["verdict"] for g in r["grades"]] == ["mistake", "possible"]
        else:
            assert r["review"] == "failed" and r["grades"] == []
        requests.post(url + "/api/next", json={"seq": s["seq"]}, timeout=5)
    assert requests.get(f"{url}/api/review/99", timeout=5).status_code == 404
    assert len(next(tmp_path.glob("*-review.jsonl")).read_text().splitlines()) == 1
