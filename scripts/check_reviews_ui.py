"""Test the real practice UI with a private browser clock and a synthetic single-drill pool."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright
if __package__:
    from .riverlab_browser import launch_browser
else:
    from riverlab_browser import launch_browser

WEB = Path(__file__).resolve().parents[1] / "web"
ORIGIN = "http://127.0.0.1:8741/"
MINUTE = 60_000
DAY = 1440 * MINUTE
HISTORY = ["Flop seat 0 Check","Flop seat 1 Check","Turn seat 0 Check","Turn seat 1 Check",
           "River seat 0 Check","River seat 1 Bet 200 (40%)"]


def reply(route):
    path = route.request.url.removeprefix(ORIGIN)
    if path in ("", "app.js", "style.css", "pots.js", "pots.json", "checkbacks.json"):
        route.fulfill(path=WEB / (path or "index.html"))
    elif path == "api/status":
        route.fulfill(json={"drills": 1, "trained": False})
    elif path == "api/ranges":
        route.fulfill(json={})
    elif path == "api/drill":
        key=route.request.post_data_json.get("key")
        if key == "retired":
            route.fulfill(status=400, json={"error": "Unknown drill key"})
            return
        if key == "temporary":
            route.fulfill(status=503, json={"error": "Local engine busy"})
            return
        route.fulfill(json=dict(key="sample", pool=1, position=1, street=3, pot_type="srp200_lab",
                                seat=0, pot=700, stacks=[19750, 19550], history=HISTORY, hole=["As", "Js"],
                                board=["2d", "8c", "6c", "Jd", "9s"], actions=["Fold", "Call"]))
    elif path == "api/grade":
        body=route.request.post_data_json
        missed = body["index"] == 0
        route.fulfill(json=dict(key=body["key"],index=body["index"],mix=[0, 1], evs=[0, 100], gap_bb=int(missed),
                                best=1, revisit=missed, reason="Synthetic decision"))
    else:
        route.abort()


def stats(page):
    return page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")


def answer(page, good):
    page.click(f'[data-choice="{int(good)}"]')
    page.wait_for_selector("#feedback")


def again(page, good=True):
    page.click('[data-do="drill"]')
    answer(page, good)


def check_schedule(page):
    assert not page.locator(".river-lesson").count()
    assert page.inner_text('[data-choice="1"]') == "Call 200"
    assert "Your turn" in page.inner_text(".events")
    answer(page, False)
    assert "Your turn" not in page.inner_text(".events")
    assert "Your answer" in page.inner_text(".events")
    lesson = page.inner_text(".river-lesson")
    assert "22.22%" in lesson and "33.33%" in lesson
    assert "Calling earns 100 more chips" in lesson
    page.click(".river-lesson summary")
    assert "Divide 200 by 900" in page.inner_text(".river-lesson")
    original = stats(page)["queue"]
    saved_before=stats(page)
    baseline=saved_before["pairedPractice"]["items"]
    assert len(baseline)==1
    assert set(baseline[0])=={"id","key","street","band","first"}
    assert baseline[0]["first"]==dict(gap=1,accepted=False) and len(baseline[0]["id"])==64
    page.click(".practice-mix summary")
    values=page.locator(".mix-values")
    sliders=page.locator(".mix-unit input")
    assert sliders.first.get_attribute("aria-valuetext")=="100%"
    assert values.locator("b").all_inner_texts()==["0","100","100"]
    page.click('[data-plan="even"]')
    assert values.locator("b").all_inner_texts()==["50","100","50"] and "50% of decisions" in values.inner_text()
    sliders.first.press("Home")
    assert sliders.last.input_value()=="1000"
    assert values.locator("b").all_inner_texts()==["100","100","0"] and "0% of decisions" in values.inner_text()
    sliders.first.press("ArrowRight")
    assert sliders.first.get_attribute("aria-valuetext")=="0.1%"
    page.click('[data-plan="answer"]')
    assert values.locator("b").first.inner_text()=="0"
    page.click('[data-plan="solver"]')
    assert sliders.last.input_value()=="1000"
    assert stats(page)==saved_before
    assert len(original) == 1 and original[0]["stage"] == 0
    assert original[0]["due"] == page.evaluate("Date.now()") + 10 * MINUTE
    page.click('a[href="#progress"]')
    page.reload()
    assert "1 BB" in page.inner_text("#missed-decisions")
    with page.expect_download() as download:
        page.click('[data-do="practice-report"]')
    report=json.loads(download.value.path().read_text(encoding="utf8"))
    assert report["reviews"][0]["lastMistake"]["gapBB"] == 1
    assert report["reviews"][0]["lastMistake"]["action"] == "Fold"
    assert report["attempts"] == 1 and report["accepted"] == 0
    assert report["practicePots"]["under20"]==dict(n=1,correct=0,gap=1)
    assert report["practicePots"]["atLeast20"]==dict(n=0,correct=0,gap=0)
    page.click('[data-mistake="0"]')
    assert not page.locator(".previous-miss").count()
    answer(page, True)
    assert "Last missed choice" in page.inner_text(".previous-miss")
    assert "Fold" in page.inner_text(".previous-miss")
    assert "0 BB" in page.inner_text(".previous-miss")
    assert stats(page)["queue"] == original
    for _ in range(2):
        again(page)
        assert "Early practice counted" in page.inner_text(".review-note")
        assert stats(page)["queue"] == original, "An early answer advanced the review"
    assert stats(page)["attempts"] == 4 and stats(page)["correct"] == 3
    assert stats(page)["pairedPractice"]["items"]==[dict(baseline[0],last=dict(gap=0,accepted=True))]
    groups = stats(page)["attemptTypes"]
    assert groups["keys"] == ["sample"]
    assert groups["first"] == dict(n=1, correct=0, gap=1)
    assert groups["repeat"] == dict(n=3, correct=3, gap=0)
    assert groups["due"]["n"] == 0
    page.reload()
    assert stats(page)["queue"] == original
    for delay, next_delay, stage in ((10 * MINUTE, DAY, 1), (DAY, 3 * DAY, 2), (3 * DAY, None, None)):
        page.clock.fast_forward(delay)
        page.click('[data-do="repeat"]')
        answer(page, True)
        queue = stats(page)["queue"]
        if next_delay:
            assert len(queue) == 1 and queue[0]["stage"] == stage
            assert queue[0]["due"] == page.evaluate("Date.now()") + next_delay
            again(page)
            assert stats(page)["queue"] == queue
        else:
            assert not queue
            assert "All three reviews complete" in page.inner_text(".review-note")
            page.click('a[href="#progress"]')
            assert not page.locator("#missed-decisions").count()
            page.click(".attempts summary")
            comparison=page.locator(".practice-pairs")
            comparison.locator("summary").click()
            assert comparison.locator(".attempt-row span").all_inner_texts()==["0 of 1 accepted","1 of 1 accepted"]
            assert comparison.locator(".attempt-row b").all_inner_texts()==["1 BB","0 BB"]
            assert "Lower gap 1" in comparison.inner_text()
            assert stats(page)["pairedPractice"]["items"][0]["due"]==dict(gap=0,accepted=True)
            assert "0 of 1 accepted" in page.inner_text('[data-attempt="first"]')
            assert "3 of 3 accepted" in page.inner_text('[data-attempt="due"]')
            assert "5 of 5 accepted" in page.inner_text('[data-attempt="repeat"]')
            assert stats(page)["attemptTypes"]["first"] == groups["first"]
            page.click('a[href="#practice"]')
    again(page, False)
    page.clock.fast_forward(10 * MINUTE)
    page.click('[data-do="repeat"]')
    answer(page, True)
    page.clock.fast_forward(MINUTE)
    again(page, False)
    assert stats(page)["queue"] == [dict(key="sample", stage=0, due=page.evaluate("Date.now()") + 10 * MINUTE,
                                           miss=dict(street=3, seat=0, hole=["As", "Js"], action="Fold", gap=1))]


def check_paired_drills(page):
    before=stats(page)
    page.click('a[href="#progress"]')
    panel=page.locator(".practice-pairs")
    panel.locator("summary").click()
    rows=panel.locator(".attempt-row b")
    # A late correct answer and a subsequent early mistake differ.
    assert rows.all_inner_texts()==["1 BB","1 BB"]
    panel.locator(".pair-which").select_option("due")
    assert rows.all_inner_texts()==["1 BB","0 BB"]
    assert "Lower gap 1" in panel.inner_text()
    panel.locator(".pair-street").select_option("1")
    assert not rows.count() and "No matching due reviews" in panel.inner_text()
    panel.locator(".pair-street").select_option("3")
    panel.locator(".pair-band").select_option("atLeast20")
    assert not rows.count()
    panel.locator(".pair-which").select_option("last")
    assert "No matching repeats" in panel.inner_text()
    panel.locator(".pair-band").select_option("under20")
    assert rows.all_inner_texts()==["1 BB","1 BB"]
    assert "Same 1" in panel.inner_text()
    for width in (320,390,768,1024,1280):
        page.set_viewport_size({"width":width,"height":760})
        assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth")
        assert panel.locator(".pair-which").evaluate("e=>e.clientWidth>=150")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert stats(page)==before
    page.click('a[href="#practice"]')


def check_pair_retry(page):
    original=stats(page)
    page.evaluate("""()=>{
        const key='riverlab.stats.v1', data=JSON.parse(localStorage.getItem(key));
        const item=data.pairedPractice.items[0];
        item.first={gap:0,accepted:true};
        data.pairedPractice.items.push(
          {...item,key:'retired',id:'a'.repeat(64),last:{gap:3,accepted:false}},
          {...item,key:'large',id:'b'.repeat(64),last:{gap:2,accepted:false},band:'atLeast20'}
        );
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    def catalog(route):
        route.fulfill(json={"drills":2,"practiceKeys":["sample","large"],"trained":False})
    page.route("**/api/status",catalog)
    page.goto(ORIGIN+"#progress")
    page.reload()
    page.wait_for_selector("#practice-coverage p")
    before=stats(page)
    panel=page.locator(".practice-pairs")
    panel.locator("summary").click()
    button=panel.locator("[data-pair-retry]")
    assert button.get_attribute("data-pair-retry")=="b"*64
    panel.locator(".pair-which").select_option("due")
    assert not button.count()
    panel.locator(".pair-which").select_option("last")
    panel.locator(".pair-band").select_option("under20")
    assert "Gap rose by 1 BB" in panel.inner_text()
    with page.expect_request("**/api/drill") as request:
        button.press("Enter")
    page.wait_for_selector("[data-choice]:enabled")
    assert request.value.post_data_json=={"key":"sample"}
    assert stats(page)==before
    assert not page.locator("#feedback,.previous-miss").count()
    answer(page,True)
    page.click('a[href="#progress"]')
    panel.locator("summary").click()
    panel.locator(".pair-band").select_option("under20")
    assert not button.count()
    assert "No higher-gap drill" in panel.inner_text()
    page.unroute("**/api/status",catalog)
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.goto(ORIGIN+"#practice")
    page.reload()
    page.wait_for_selector("[data-choice]:enabled")
    assert stats(page)==original


def check_solution_revision(page):
    before=stats(page)
    def new_solution(route):
        # The values and gap stay identical, but the solver frequencies change.
        idx=route.request.post_data_json["index"]
        route.fulfill(json=dict(key="sample",index=idx,mix=[.01,.99],evs=[0,100],
            best=1,gap_bb=1-idx,revisit=idx==0,reason="Revised strategy"))
    page.route("**/api/grade",new_solution)
    answer(page,True)
    after=stats(page)
    assert after["queue"]==before["queue"]
    assert not page.locator(".previous-miss").count() and page.locator(".changed-miss").count()
    pair=after["pairedPractice"]["items"][0]
    assert "last" not in pair and pair["staleMiss"]
    assert pair["id"]!=before["pairedPractice"]["items"][0]["id"]
    again(page,False)
    assert "staleMiss" not in stats(page)["pairedPractice"]["items"][0]
    again(page,True)
    assert not page.locator(".changed-miss").count()
    assert "Last missed choice" in page.inner_text(".previous-miss")
    page.unroute("**/api/grade",new_solution)
    page.evaluate("d=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(d))",before)
    page.reload()
    page.wait_for_selector("[data-choice]:enabled")
    assert stats(page)==before


def check_failed_filter(page):
    previous = stats(page)
    original = []

    def interrupt(route):
        if not original:
            original.append(route.request.post_data_json)
            route.fulfill(status=503, json={"error":"Engine unavailable"})
        else:
            assert route.request.post_data_json == original[0]
            reply(route)

    page.route("**/api/drill", interrupt)
    page.select_option('[data-filter="situation"]', "facing")
    page.wait_for_selector('[data-do="retry"]')
    assert not page.locator("#feedback").count(), "Previous grade appeared under new filters"
    assert not page.locator(".arena .card").count(), "Previous cards appeared under new filters"
    assert not page.locator("[data-choice]").count()
    assert "3-bet" not in page.inner_text(".dock")
    assert page.input_value('[data-filter="situation"]') == "facing"
    page.click('[data-do="retry"]')
    page.wait_for_selector('[data-choice="1"]:enabled')
    assert stats(page) == previous
    page.unroute("**/api/drill", interrupt)


def check_comparison_recovery(page):
    page.goto(ORIGIN+"#progress")
    page.evaluate("""() => {
      const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
      data.hands=[{time:Date.now(),over:true,seat:1,street:3,hole:['2h','3h'],
        board:['As','Ks','Qs','Js','Ts'],profit:-300,pot:700,villain:['4s','5c'],
        history:[{token:'fold'}],review:[]}];
      localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    valid=dict(rank="Straight flush",best=["As","Ks","Qs","Js","Ts"],wins=0,ties=990,losses=0,stronger=[],
               groups=[dict(rank="Straight flush",wins=0,ties=990,losses=0)])
    # Internally consistent totals can still disagree with the public board.
    changes=[dict(wins=1,ties=989,groups=[dict(rank="Straight flush",wins=1,ties=989,losses=0)]),
             dict(wins=1),dict(groups=[]),dict(groups=[dict(rank="One pair",wins=0,ties=990,losses=0)]),dict(best=["4s","Ks","Qs","Js","Ts"]),
             dict(stronger=[dict(rank="Flush",count=2)]),
             dict(rank="Flush",groups=[dict(rank="Flush",wins=0,ties=990,losses=0)]),
             dict(best=["2h","Ks","Qs","Js","Ts"]),
             dict(wins=0,ties=0,losses=990,groups=[dict(rank="One pair",wins=0,ties=0,losses=990)],
                  stronger=[dict(rank="One pair",count=990)]),{}]
    requests=[]

    def count(route):
        requests.append(route.request.post_data_json)
        route.fulfill(json={**valid,**changes[len(requests)-1]})

    page.route("**/api/river-review",count)
    page.click('[data-review="0"]')
    assert not requests
    page.click("#review .river-counts summary")
    for _ in changes[:-1]:
        page.wait_for_selector(".river-counts button")
        assert not page.locator(".river-counts .card").count()
        page.click(".river-counts button")
    page.wait_for_selector(".river-legend")
    assert requests==[dict(hole=["2h","3h"],board=valid["best"])]*len(changes)
    assert "50.00%" in page.inner_text(".river-counts")
    assert "Every possible hand splits" in page.inner_text(".river-counts")
    page.click(".rank-filter summary")
    assert "50.00% share" in page.inner_text(".rank-output")
    assert "break even" not in page.inner_text(".rank-output")
    assert page.locator("#review .back").count()==2
    assert not page.locator('#review [aria-label="4s"]').count()
    count_before=len(requests)
    page.click(".river-example>summary")
    picks=page.locator(".example-picks select")
    page.wait_for_selector(".example-picks select")
    assert picks.evaluate_all("xs=>xs.every(x=>x.value==='')")
    assert not page.locator(".example-result .card").count()
    group=page.locator(".sample-group select")
    assert group.locator("optgroup option").count()==1
    assert "Straight flush (990)" in group.locator("optgroup option").inner_text()
    assert group.evaluate("s=>s.clientWidth>=s.parentElement.clientWidth-4")
    group.select_option("0")
    assert "1 of 990" in page.inner_text(".sample-steps")
    assert page.inner_text(".example-result strong")=="Split pot."
    page.click("[data-pair-step='1']")
    assert "2 of 990" in page.inner_text(".sample-steps")
    page.click("[data-list-add]")
    assert "50.00% share" in page.inner_text(".hand-list-value")
    assert "break even" not in page.inner_text(".hand-list-value")
    assert not page.locator(".list-sensitivity").is_visible()
    page.click("[data-pair-step='-1']")
    page.click("[data-list-add]")
    page.locator(".hand-list-item select").first.select_option("1")
    assert "50.00% share" in page.inner_text(".hand-list-value")
    assert "Ties 100.00%" in page.inner_text(".hand-list-value")
    page.click("[data-clear-example]")
    assert not group.input_value() and not page.locator(".sample-steps").is_visible()
    picks.first.select_option("6h")
    picks.last.select_option("7d")
    assert "Both players use all five board cards." in page.inner_text(".example-result")
    assert not page.locator('#review [aria-label="4s"]').count()
    assert len(requests)==count_before
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.keyboard.press("Escape")
    page.unroute("**/api/river-review",count)
    assert before==stats(page)


def check_fractional_question(page):
    def question(route):
        route.fulfill(json=dict(key="sample", street=1, seat=1, pot_type="srp200_lab",
                                stacks=[19337.5,19585], pot=1077.5, hole=["Js","6d"], board=["Ac","5c","2d"],
                                history=["Flop seat 0 Check", "Flop seat 1 Bet 165 (33%)", "Flop seat 0 Raise 412.50"],
                                actions=["Fold","Call"]))

    page.goto("about:blank")
    page.route("**/api/drill", question)
    page.goto(ORIGIN+"#practice")
    page.wait_for_selector('[data-choice="1"]')
    assert page.inner_text('[data-choice="1"]')=="Call 247.5"
    assert page.inner_text(".arena .hero .bet").strip()=="165"
    assert page.inner_text(".arena .opponent .bet").strip()=="412.5"
    assert page.locator(".arena .back").count()==2
    assert page.locator(".arena").evaluate("e=>e.scrollWidth<=e.clientWidth")
    assert page.locator(".events .row span").all_inner_texts()==["Opponent","You","Opponent"]
    assert "Raise to 412.50" in page.inner_text(".events")
    before=stats(page)
    page.click(".drill-chips summary")
    text=page.inner_text(".drill-chips")
    assert "Return 247.5 to opponent" in text and "Matched pot" in text and "830" in text
    assert "Add 247.5" in text and "1,325" in text and "19,337.5 left" in text
    assert not page.locator("#feedback").count() and stats(page)==before
    assert "seat 0" not in page.inner_text(".events")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.unroute("**/api/drill",question)


def check_invalid_questions(page):
    changes = [{"pot": 601}, {"seat": 1}, {"actions": ["Check", "Bet 100"]},
               {"actions": "Fold"}, {"history": [None]}, {"history": []},
               {"history": [*HISTORY[:-1], "River seat 1 Bet 200 (45%)"]},
               {"villain":["Ac","Ad"]}, {"bets":[100,300]}, {"lm_mix":[0,1]}, {"over":True},
               {"actions": ["Fold","Call","Raise 300"]},
               {"actions": ["Fold","Call","Raise 400","Raise 400.00"]},
               {"pot": 702, "stacks": [19749,19549]}, {"pot_type":"3bp200_lab"}, {"hole": ["As", "9s"]},
                    {"board": ["2d", "8c"]}, {"stacks": [-1, 500]}, {"actions": ["Call", "Call"]},
                    {"best": 1}, {"pool": 2, "cursor": {"seed": 2, "offset": 0, "index": 0}}]
    pending = iter(changes)

    def invalid(route):
        question = dict(key="sample", pool=1, position=1, street=3, pot_type="srp200_lab",
                        seat=0, pot=700, stacks=[19750, 19550], history=HISTORY, hole=["As", "Js"],
                        board=["2d", "8c", "6c", "Jd", "9s"], actions=["Fold", "Call"])
        question.update(next(pending))
        route.fulfill(json=question)

    previous = stats(page)
    page.goto("about:blank")
    page.route("**/api/drill", invalid)
    page.goto(ORIGIN+"#practice")
    for i in range(len(changes)):
        if i:
            page.click('[data-do="retry"]')
        page.wait_for_selector('[data-do="retry"]')
        assert "Incomplete drill data" in page.inner_text("#error")
        assert not page.locator("[data-choice]").count()
        assert stats(page) == previous
    page.unroute("**/api/drill", invalid)
    page.click('[data-do="retry"]')
    page.wait_for_selector('[data-choice="1"]')
    assert stats(page) == previous


def check_invalid_grades(page):
    before = stats(page)
    sample = dict(key="sample",index=0,mix=[0,1], evs=[0,100], best=1, gap_bb=1, revisit=True, reason="Correct reply",
                  lm_mix="10",folds={"acpc":10,"trace":True})
    changes = [
        {"key":"another"}, {"index":1}, {"index":None}, {"strength":"Straight"}, {"reason":" "},
        {"mix":[.2,.7]}, {"mix":[-.1,1.1]}, {"mix":[1]}, {"evs":[0]},
        {"evs":[0,"100"]}, {"best":0}, {"gap_bb":.2}, {"revisit":False}, {"best":2},
        {"evs":[1,101]}, {"evs":[0,701],"gap_bb":7.01},
        {"evs":[0,-201],"best":0,"gap_bb":0,"revisit":False},
    ]
    requests = []

    def respond(route):
        requests.append(route.request.post_data_json)
        reply_data = dict(sample, **changes[len(requests)-1]) if len(requests)<=len(changes) else sample
        route.fulfill(json=reply_data)

    page.route("**/api/grade", respond)
    page.click('[data-choice="0"]')
    for _ in changes:
        page.wait_for_selector('[data-do="retry"]')
        assert "solver result" in page.inner_text("#error").lower()
        assert not page.locator("#feedback").count()
        assert stats(page) == before
        page.click('[data-do="retry"]')
    page.wait_for_selector("#feedback")
    assert all(body==requests[0] for body in requests)
    page.click(".practice-mix summary")
    page.wait_for_selector('[data-plan="answer"]')
    assert not page.locator('[data-plan="qwen"]').count()
    assert "Qwen" not in page.inner_text("#feedback") and "Compare fold estimates" not in page.inner_text("#feedback")
    assert stats(page)["attempts"] == before["attempts"]+1
    page.unroute("**/api/grade", respond)


def check_due_panel(page):
    # The previous test leaves one review scheduled for ten minutes from now.
    page.click('a[href="#pots"]')
    page.click('[data-study="hint"]')
    slider = page.locator("#pot-equity")
    slider.press("Home")
    page.clock.fast_forward(10 * MINUTE)
    assert slider.evaluate("el => el === document.activeElement"), "A due review stole focus from the slider"
    assert slider.input_value() == "0"
    page.click('a[href="#progress"]')
    page.wait_for_selector('[data-do="repeat"]')
    page.click('[data-do="repeat"]')
    answer(page, False)
    page.click('a[href="#progress"]')
    page.wait_for_selector("h1")
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.queue.push({key:'another',stage:0,due:Date.now()+11*60000});
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    panel = page.locator("section").filter(has_text="Spaced review")
    assert "0 due" in panel.inner_text()
    assert not page.locator('[data-do="repeat"]').is_visible()
    page.clock.fast_forward(10 * MINUTE)
    assert "1 due" in panel.inner_text()
    repeat = page.locator('[data-do="repeat"]')
    repeat.focus()
    page.clock.fast_forward(MINUTE)
    assert "2 due" in panel.inner_text()
    assert repeat.evaluate("el => el === document.activeElement")


def check_missing_review(page):
    # The saved library may belong to a previous version of Riverlab.
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.queue=['retired','sample'].map((key,i)=>({key,stage:0,due:Date.now()-20+i}));
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    original=stats(page)["queue"]
    page.click('[data-do="repeat"]')
    page.wait_for_selector('[data-do="retry"]')
    assert stats(page)["queue"] == original
    assert "1 due" in page.inner_text("#spaced-review")
    page.click('[data-do="repeat"]')
    answer(page, True)
    queue=stats(page)["queue"]
    assert queue[0] == original[0] and queue[1]["stage"] == 1
    assert not page.locator('[data-do="repeat"]').is_visible()
    assert "Invalid Date" not in page.inner_text("#spaced-review")
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.queue=[{key:'temporary',stage:0,due:Date.now()}];
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.goto(ORIGIN+"#progress")
    page.reload()
    page.click('[data-do="repeat"]')
    page.wait_for_selector('[data-do="retry"]')
    assert page.locator('[data-do="repeat"]').is_visible()
    assert "1 due" in page.inner_text("#spaced-review")


def check_recent_hands(page):
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.hands=[[200,400],[-500,20500],[0,8000],[-3000,6000]].map(([profit,pot],i)=>({
            id:String(i),time:Date.now()-i*1000,over:true,seat:0,street:3,hole:['As','Js'],
            board:['2s','5s','7s','7c','7d'],villain:[],profit,pot,showdown:'Hand '+i,review:[]
        }));
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.goto(ORIGIN + "#progress")
    page.reload()
    before = stats(page)
    rows = page.locator("#recent-hands [data-review]")

    def indices():
        return rows.evaluate_all("rows => rows.map(el => +el.dataset.review)")

    def select(key, value):
        field = page.locator(f'[data-recent="{key}"]')
        field.select_option(value)
        assert field.evaluate("el => el === document.activeElement")

    assert indices() == [0, 1, 2, 3]
    assert "Pot 10 BB" in rows.nth(1).inner_text()
    select("order", "size")
    assert indices() == [2, 3, 1, 0]
    select("result", "lost")
    assert indices() == [3, 1]
    select("minimum", "50")
    assert indices() == [3]
    assert "-3,000 chips" in page.inner_text(".recent-total")
    rows.first.click()
    assert "Hand 3" in page.inner_text("#review")
    assert page.locator("#review .back").count() == 2
    page.keyboard.press("Escape")
    select("minimum", "100")
    assert indices() == []
    page.click('[data-do="all-hands"]')
    assert indices() == [0, 1, 2, 3]
    select("order", "loss")
    assert indices() == [3, 1, 2, 0]
    select("result", "split")
    assert indices() == [2]
    select("result", "won")
    assert indices() == [0]
    select("result", "all")
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 780})
        assert page.evaluate("document.documentElement.scrollWidth") <= width, width
    assert before == stats(page)


def check_progress_jumps(page,targets):
    before=stats(page)
    jumps=page.locator(".progress-jumps button")
    assert jumps.evaluate_all("buttons=>buttons.map(b=>b.dataset.progressJump)")==targets
    for target in targets:
        page.locator(f'[data-progress-jump="{target}"]').press("Enter")
        heading=page.locator(f"#{target} h2")
        assert heading.evaluate("""el=>el===document.activeElement && el.getBoundingClientRect().top>=0
            && el.getBoundingClientRect().bottom<=innerHeight""")
        assert page.evaluate("location.hash==='#progress'")
        page.locator('[data-progress-jump="progress-title"]').click()
        assert page.evaluate("scrollY===0 && document.activeElement.id==='progress-title'")
    assert stats(page)==before


def check_saved_pages(page):
    original=stats(page)
    page.evaluate("""()=>{
        const record=i=>{
            const history=[[0,1,'raise:250',200],[0,0,'call',150],
                [1,0,'bet:750',750],[1,1,'fold',0]]
                .map(([street,seat,token,add])=>({street,seat,token,add}));
            const seat=i%2;
            return {over:true, id:String(i),time:Date.now()-1000*i,seat,street:1,
                history,review:[],hole:['Ad','Kc'],villain:[],board:['2s','5h','Td'],
                profit:seat?-250:250,pot:500,showdown:'Example '+i};
        };
        const hands=Array.from({length:100},(_,i)=>record(i));
        localStorage.setItem('riverlab.stats.v1',JSON.stringify({hands,queue:[],count:100,net:0,wins:50}));
    }""")
    page.reload()
    page.wait_for_selector('#recent-hands [data-review]')
    before=stats(page)
    visible=page.locator("#recent-hands [data-review]:visible")
    top=page.locator('.hand-pager[data-place="top"]')
    bottom=page.locator('.hand-pager[data-place="bottom"]')
    def indices():
        return visible.evaluate_all("nodes=>nodes.map(n=>+n.dataset.review)")

    assert indices()==list(range(10))
    assert top.locator('button').first.is_disabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert page.locator("#recent-hands").bounding_box()["height"]<1800
    top.locator("button").last.press("Enter")
    assert indices()==list(range(10,20))
    toggle=page.locator('[data-do="hand-list"]')
    assert toggle.get_attribute("aria-expanded")=="true"
    tools=page.locator("#hand-tools")
    page.click(".pot-results > summary")
    toggle.press("Enter")
    assert toggle.get_attribute("aria-expanded")=="false"
    assert not tools.is_visible() and not page.locator("#hand-filters").is_visible()
    assert indices()==list(range(10,20))
    assert visible.first.bounding_box()["y"]-page.locator("#recent-hands").bounding_box()["y"] < 200
    visible.first.click()
    page.keyboard.press("Escape")
    assert indices()==list(range(10,20))
    toggle.press("Enter")
    assert tools.is_visible() and page.locator(".pot-results[open]").count()==1
    page.click(".pot-results > summary")
    check_progress_jumps(page,["recent-hands","practice-stats","spaced-review"])
    assert indices()==list(range(10,20))
    assert bottom.locator("select").input_value()=="10"
    bottom.locator("button").last.click()
    assert indices()==list(range(20,30))
    assert top.locator("button").last.evaluate("e=>e===document.activeElement")
    assert 0<=top.bounding_box()["y"]<=50
    bottom.locator("select").select_option("90")
    assert indices()==list(range(90,100))
    assert top.locator("button").last.is_disabled()
    assert top.locator("select").evaluate("e=>e===document.activeElement")
    visible.last.click()
    assert "-250 chips" in page.inner_text("dialog")
    assert page.locator("#review article").count()==0
    page.keyboard.press("Escape")
    assert indices()==list(range(90,100))
    assert "100 of 100" in page.inner_text(".recent-total")
    page.click('[data-do="replay"]')
    assert "1 of 100" in page.inner_text("#review").lower()
    page.keyboard.press("Escape")
    page.click('[data-do="prices"]')
    assert "1 of 100" in page.inner_text("#review").lower()
    page.keyboard.press("Escape")
    top.locator("select").select_option("all")
    assert visible.count()==100 and bottom.locator("button:disabled").count()==2
    page.select_option('[data-recent="seat"]',"0")
    page.select_option('[data-recent="preRaises"]',"1")
    assert indices()==list(range(0,20,2))
    assert "+12,500 chips" in page.inner_text(".recent-total")
    assert "Call 50" in page.inner_text(".reply-counts")
    page.select_option('[data-recent="preRaises"]',"0")
    assert not visible.count() and not page.locator('[data-do="prices"]').count()
    page.click('[data-do="all-hands"]')
    assert page.input_value('[data-recent="seat"]')==page.input_value('[data-recent="preRaises"]')=="any"
    page.select_option('[data-recent="result"]',"lost")
    assert indices()==list(range(1,20,2))
    assert "50 of 100" in page.inner_text(".recent-total") and "-12,500 chips" in page.inner_text(".recent-total")
    assert top.locator("select").input_value()=="0"
    page.select_option('[data-recent="minimum"]',"20")
    assert visible.count()==0 and not top.count()
    toggle.click()
    chips=page.locator(".list-filters button")
    assert chips.all_inner_texts()==["Losses \u00d7","20+ BB \u00d7"]
    page.get_by_role("button",name="Remove 20+ BB",exact=True).click()
    assert indices()==list(range(1,20,2))
    assert chips.count()==1 and chips.first.evaluate("b=>b===document.activeElement")
    chips.first.press("Enter")
    assert toggle.evaluate("b=>b===document.activeElement")
    assert indices()==list(range(10))
    toggle.click()
    assert not chips.count()
    page.select_option('[data-recent="order"]',"loss")
    assert indices()==list(range(1,20,2))
    top.locator("select").select_option("50")
    assert indices()==list(range(0,20,2))
    assert stats(page)==before
    page.evaluate("""()=>{const key='riverlab.stats.v1';const s=JSON.parse(localStorage.getItem(key));
        s.hands=s.hands.slice(0,13);localStorage.setItem(key,JSON.stringify(s))}""")
    page.reload()
    top.locator("button").last.click()
    assert indices()==[10,11,12] and top.locator("button").last.is_disabled()
    assert top.locator("select").evaluate("e=>e===document.activeElement")
    bottom.locator("button").first.click()
    assert indices()==list(range(10)) and top.locator("button").first.is_disabled()
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.reload()


def check_endings(page):
    original=stats(page)
    page.evaluate("""() => {
        const key='riverlab.stats.v1';
        const data=JSON.parse(localStorage.getItem(key));
        const history=[{street:0,seat:1,token:'allin:20000',add:19950},
                       {street:0,seat:0,token:'call',add:19900}];
        const hand={...data.hands[0],history,pot:40000,profit:-20000,seat:0,street:3,
            board:['Ac','As','8h','7c','2d'],hole:['Kc','Jh'],villain:['Kh','Qc']};
        const fold={...hand,seat:0,street:0,history:[history[0],{seat:0,street:0,token:'fold',add:0}],
            pot:200,profit:-100,board:[],villain:[]};
        data.hands=[hand,{...hand,villain:['Ad','4d']},{...hand,villain:['Kd','Jd'],profit:0},
            fold,{...fold,seat:1,profit:100},{...hand,profit:20000},{...hand,villain:[]},
            {...hand,board:['2c','4h','8h','7c','2d'],hole:['3d','3s'],villain:['5d','5s']},
            {...hand,pot:39999},{...hand,villain:['Kd','Jd'],profit:0,pot:200},
            {...fold,seat:1,profit:100,pot:202},{...fold,hole:['Kd','Kd']}];
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    def ending(value,expected):
        page.select_option('[data-recent="ending"]',value)
        actual=page.locator("#recent-hands [data-review]").evaluate_all("rows=>rows.map(r=>+r.dataset.review)")
        assert actual==expected,(value,actual)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option('.hand-pager[data-place="top"] select','all')
    page.click('[data-review="11"]')
    assert "saved cards are inconsistent" in page.inner_text("#review")
    assert not page.locator("#review [data-replay-move]").count()
    page.keyboard.press("Escape")
    for index in (3,4,5,6):
        page.click(f'[data-review="{index}"]')
        assert not page.locator(".closing-call").count()
        page.keyboard.press("Escape")
    for index,delta in ((0,"-19,900"),(2,"+100")):
        page.click(f'[data-review="{index}"]')
        page.click(".closing-call summary")
        assert delta+" chips" in page.inner_text(".closing-call summary")
        assert "49.75%" in page.inner_text(".closing-call")
        assert page.locator(".closing-call .row b").all_text_contents()==[
            "-100", "-20,000" if not index else "0", delta]
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.keyboard.press("Escape")
    ending("early",[0,1,2,7])
    ending("showdown",[0,1,2,7])
    page.click(".final-calls>summary")
    assert "(4)" in page.inner_text(".final-calls>summary")
    assert page.locator(".final-calls .row b").all_text_contents()==["-600 BB","-4 BB","-596 BB"]
    page.click('[data-call-band="high"] summary')
    assert page.locator("[data-call-review]").count()==4
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click('[data-call-review="2"]')
    assert page.locator(".closing-call[open]").count()==1
    assert "+100 chips" in page.inner_text(".closing-call summary")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="result"]',"split")
    assert "(1)" in page.inner_text(".final-calls>summary")
    assert "+1 BB" in page.inner_text(".final-calls>summary")
    page.select_option('[data-recent="result"]',"all")
    page.click('[data-do="showdowns"]')
    for i in range(4):
        assert f"{i+1} of 4" in page.inner_text(".board-quiz small").lower()
        assert page.locator(".board-quiz .card").count()==9
        assert not page.locator(".best-five").count()
        assert "chips" not in page.inner_text(".board-quiz")
        assert not page.locator(".quiz-buttons button:disabled").count()
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        cards=page.locator('.quiz-pairs .card').evaluate_all("xs=>xs.map(x=>x.getAttribute('aria-label'))")
        hero_first=cards[0] in ("Kc","3d")
        # Miss just the kicker question, regardless of hand order or seat.
        kicker="Kh" in cards
        choose=0 if "Kd" in cards else (1 if hero_first==kicker else -1)
        page.click(f'[data-win="{choose}"]')
        assert not page.locator(".quiz-buttons").count()
        assert page.locator(".board-quiz .best-five[open] .card").count()==10
        assert page.locator("dialog").evaluate("d=>d.scrollTop===0")
        assert not page.locator(".quiz-board").is_visible()
        page.click(".board-quiz>details>summary")
        assert page.locator(".quiz-board .card:visible").count()==5
        page.click(".board-quiz>details>summary")
        assert ("Correct." in page.inner_text(".board-quiz"))==(not kicker)
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if i<3:
            page.click("#quiz-next")
    assert "3 of 4 correct" in page.inner_text(".price-summary")
    page.click("#quiz-retry")
    assert "1 of 1" in page.inner_text(".board-quiz small").lower()
    first=page.locator('.quiz-pairs .card').first.get_attribute("aria-label")
    assert first in ("Kc","Kh")
    page.click('[data-win="-1"]' if first=="Kc" else '[data-win="1"]')
    assert "Round 2" in page.inner_text(".price-summary")
    assert "1 of 1 correct" in page.inner_text(".price-summary")
    assert not page.locator("#quiz-retry").count()
    page.click("#quiz-next")
    assert not page.locator("dialog").is_visible()
    assert stats(page)==before
    ending("same",[0,2,7])
    ending("kicker",[0])
    assert "-20,000 chips" in page.inner_text(".recent-total")
    page.select_option('[data-recent="response"]',"call")
    page.click('[data-review="0"]')
    page.click(".best-five summary")
    assert "second kicker" in page.inner_text(".best-five")
    assert page.locator(".deciding").count()==2
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.keyboard.press("Escape")
    page.click('[data-do="prices"]')
    assert "1 of 1" in page.inner_text("#review").lower(),page.inner_text("#review")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="response"]',"any")
    ending("mine",[3])
    assert not page.locator(".final-calls").count()
    assert not page.locator('[data-do="showdowns"]').count()
    ending("opponent",[4])
    page.select_option('[data-recent="result"]',"lost")
    assert not page.locator("#recent-hands [data-review]").count()
    page.click('[data-do="all-hands"]')
    assert page.input_value('[data-recent="ending"]')=="any"
    assert stats(page)==before
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.reload()


def check_two_part_prices(page):
    before=stats(page)
    page.click('[data-do="price-both"]')
    form=page.locator("#price-form")
    amount=form.locator('[name="chips"]')
    equity=form.locator('[name="percent"]')
    def answer(chips,percent):
        amount.fill(chips)
        equity.fill(percent)
        equity.press("Enter")

    def question(count,totals):
        assert page.locator(".price-practice .row b").all_inner_texts()==totals
        assert page.locator("#review .card").count()==count
        assert "original move" not in page.inner_text("#review")
        assert "Never show this" not in page.inner_text("#review")
        assert amount.input_value()==equity.input_value()==""
        assert amount.evaluate("el=>el===document.activeElement")
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")

    question(2,["250","900"])
    assert "650" not in page.inner_text("#review")
    for chips,percent in (("650.1","36"),("","36"),("-1","36"),("650","101")):
        answer(chips,percent)
        assert form.is_visible() and "650 chips" not in page.inner_text("#review")
    answer("900","36")
    assert "900 \u2212 250 = 650 chips" in page.inner_text("#review")
    assert "36.11%" in page.inner_text("#review")
    page.click("#price-next")
    question(5,["0","600"])
    answer("600","19")
    page.click("#price-next")
    question(6,["1,000","3,000"])
    answer("2000","22.2")
    summary=page.inner_text(".price-summary")
    assert "1 of 3 correct on both" in summary
    assert "2 correct chip amounts" in summary and "2 correct percentages" in summary
    page.click("#price-retry")
    question(2,["250","900"])
    answer("650","36")
    page.click("#price-next")
    question(5,["0","600"])
    answer("600","20.5")
    assert "Round 2" in page.inner_text(".price-summary")
    assert "2 of 2 correct on both" in page.inner_text(".price-summary")
    assert not page.locator("#price-retry").count()
    page.click("#price-next")
    assert stats(page)==before


def check_call_prices(page):
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        const history=[
            [0,1,'raise:250',200],[0,0,'raise:900',800],[0,1,'call',650],
            [1,0,'bet:600',600],[1,1,'call',600],[2,0,'check',0],
            [2,1,'bet:1000',1000],[2,0,'raise:3000',3000],[2,1,'fold',0]
        ].map(([street,seat,token,add])=>({street,seat,token,add}));
        data.hands.unshift({...data.hands[0],seat:1,history,profit:-2500,pot:5000,
                            board:['2s','5s','7s','7c'],showdown:'Never show this'});
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before = stats(page)
    start = page.locator('[data-do="prices"]')
    page.select_option('[data-recent="result"]', "won")
    assert not start.count()
    page.select_option('[data-recent="result"]', "lost")
    page.select_option('[data-recent="seat"]',"0")
    page.select_option('[data-recent="preRaises"]',"2")
    assert not page.locator(".first-wagers").count()
    page.select_option('[data-recent="seat"]',"1")
    assert "1 of 5 saved hands" in page.inner_text(".recent-total")
    assert "3 decisions" in page.text_content(".reply-counts")
    check_two_part_prices(page)
    assert "Fold 1" in page.text_content(".reply-counts") and "Call 2" in page.text_content(".reply-counts")
    first=page.locator(".first-wagers")
    first.locator(":scope > summary").click()
    assert first.locator(".row b").all_text_contents()==["-25 BB","-9 BB","-16 BB"]
    first.locator('[data-do="first-prices"]').click()
    assert "1 of 1" in page.inner_text("#review").lower()
    assert "Call 600 into 2,400" in page.inner_text("#review")
    assert page.locator("#review .card").count()==5
    assert "original move" not in page.inner_text("#review")
    page.fill("#price-form input","20")
    page.click("#price-form button")
    assert "1 of 1 within" in page.inner_text(".price-summary")
    assert "original move was Call" in page.inner_text("#review")
    page.click("#price-next")
    second=first.locator(".second-wagers")
    second.locator("summary").click()
    assert "Fold 1" in second.inner_text()
    assert second.locator('.wager-timing option[value="same"]:disabled').count()==1,second.inner_html()
    assert second.locator(".row strong").all_text_contents()==["16 BB","-25 BB","-25 BB","0 BB"]
    second.locator("[data-second-replay]").click()
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert "Fold" not in page.inner_text("#review")
    assert page.locator(".replay-board .card").count()==4
    page.keyboard.press("Escape")
    second.locator('[data-do="second-prices"]').click()
    assert page.locator(".price-practice .row b").all_inner_texts()==["1,000","3,000"]
    assert "Fold" not in page.inner_text("#review")
    assert "2,000" not in page.inner_text("#review")
    page.fill("#price-form [name=chips]","2000")
    page.fill("#price-form [name=percent]","22")
    page.click("#price-form button")
    assert "1 of 1 correct on both" in page.inner_text(".price-summary")
    assert "original move was Fold" in page.inner_text("#review")
    page.click("#price-next")
    loss=first.locator(".loss-payments")
    loss.locator(":scope > summary").click()
    assert loss.locator(".loss-line strong").all_text_contents()==["6 BB","0 BB","10 BB","16 BB"]
    loss.locator("details summary").click()
    assert "Already paid 9 BB. Final loss 25 BB" in loss.inner_text()
    paid=loss.locator("[data-payment]")
    assert paid.count()==2
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    paid.last.press("Enter")
    assert "Can check" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count()==4
    assert "Fold" not in page.inner_text("#review")
    assert "Bet 1,000" not in page.inner_text(".replay-status")
    page.keyboard.press("Escape")
    assert paid.last.evaluate("el=>document.activeElement===el")
    paid.first.click()
    assert "Call 600" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count()==3
    page.keyboard.press("Escape")
    first.locator('[data-first-street="1"] summary').click()
    assert "30 BB if called" in first.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    first.locator('[data-first-replay="0"]').click()
    assert "Call 600" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count()==3
    assert page.locator(".replay-seat .back").count()==2
    assert "Fold" not in page.inner_text("#review")
    plan=page.locator(".replay-plan")
    plan.locator("summary").click()
    values=plan.locator(".plan-values .row b")
    assert not plan.locator(".plan-recorded").text_content()
    assert values.all_text_contents()==["600","18,500","3,000"]
    plan.locator("select").select_option("fold")
    assert values.all_text_contents()==["0","19,100","600","1,800"]
    plan.locator("select").select_option("19100")
    assert values.all_text_contents()==["19,100","0","21,500","18,500","40,000","21,500"]
    plan.locator("select").select_option("custom")
    field=plan.locator("input")
    assert field.get_attribute("min")=="1200" and field.get_attribute("max")=="19100"
    for invalid in ("1199","19101","1200.5",""):
        field.fill(invalid)
        assert field.get_attribute("aria-invalid")=="true" and not values.count()
    field.fill("1501")
    field.press("ArrowLeft")
    assert field.evaluate("e=>e===document.activeElement")
    assert values.all_text_contents()==["1,501","17,599","3,901","901","4,802","21,500"]
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    plan.locator(".plan-reveal").click()
    assert "Recorded move" in plan.inner_text() and "Call 600" in plan.inner_text()
    assert page.locator(".replay-seat .back").count()==2
    page.click('[data-step="next"]')
    assert not plan.count()
    assert "Call 600" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count()==4
    page.keyboard.press("Escape")
    page.select_option('[data-recent="response"]',"fold")
    assert not first.count() and start.count()
    page.select_option('[data-recent="response"]',"any")
    share=page.locator('[data-recent="share"]')
    share.select_option("low")
    assert not start.count() and not page.locator("[data-review]").count()
    share.select_option("middle")
    assert "2 decisions" in page.text_content(".reply-counts")
    assert "Break-even share" in page.text_content("#recent-hands")
    potential=page.locator('[data-recent="afterCall"]')
    potential.select_option("50")
    first.locator(":scope > summary").click()
    assert first.locator(".row b").all_text_contents()==["-25 BB","-25 BB","0 BB"]
    assert not first.locator(".loss-payments,.continuations").count()
    assert not second.count()
    first.locator('[data-do="first-prices"]').click()
    assert "Call 2,000 into 7,000" in page.inner_text("#review")
    assert "Fold" not in page.inner_text("#review")
    page.fill("#price-form input","10")
    page.click("#price-form button")
    assert "original move was Fold" in page.inner_text("#review")
    page.click("#price-retry")
    assert "Call 2,000 into 7,000" in page.inner_text("#review")
    assert "Fold" not in page.inner_text("#review")
    page.keyboard.press("Escape")
    first.locator('[data-first-replay="all"]').click()
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count()==4
    assert "Fold" not in page.inner_text("#review")
    page.keyboard.press("Escape")
    assert "1 decision" in page.text_content(".reply-counts")
    assert "90 BB if called" in page.inner_text("[data-review]")
    assert "Pot 50 BB" in page.inner_text("[data-review]")
    assert "Fold 1" in page.text_content(".reply-counts")
    page.select_option('[data-recent="minimum"]',"100")
    assert not start.count()
    page.select_option('[data-recent="minimum"]',"0")
    start.click()
    assert "Call 2,000 into 7,000" in page.inner_text("#review")
    assert "1 of 1" in page.inner_text("#review").lower()
    page.keyboard.press("Escape")
    potential.select_option("100")
    assert not start.count()
    potential.select_option("0")
    page.click('[data-do="replay"]')
    assert "Call 600" in page.inner_text(".replay-status")
    page.click('[data-step="match"]')
    assert "Call 2,000" in page.inner_text(".replay-status")
    page.keyboard.press("Escape")
    share.select_option("high")
    assert "1 decision" in page.text_content(".reply-counts")
    start.click()
    assert "1 of 1" in page.inner_text("#review").lower()
    assert "Call 650 into 1,150" in page.inner_text("#review")
    page.keyboard.press("Escape")
    page.click('[data-do="all-hands"]')
    assert share.input_value()=="any"
    assert page.input_value('[data-recent="result"]')=="all"
    assert not page.locator('[data-do="all-hands"]').count()
    page.select_option('[data-recent="result"]', "lost")
    page.select_option('[data-recent="wager"]', "raise")
    assert "2 decisions" in page.text_content(".reply-counts")
    page.select_option('[data-recent="response"]', "call")
    assert "2 decisions" in page.text_content(".reply-counts")
    assert "1 of 5 saved hands" in page.inner_text(".recent-total")
    start.click()
    assert "1 of 1" in page.inner_text("#review").lower()
    assert "Call 650 into 1,150" in page.inner_text("#review")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="response"]', "fold")
    page.click('[data-do="replay"]')
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert "match 1 of 1" in page.inner_text("#review").lower()
    page.keyboard.press("Escape")
    page.select_option('[data-recent="response"]', "raise")
    assert not start.count() and not page.locator("[data-review]").count()
    assert "2 decisions" in page.text_content(".reply-counts")
    page.select_option('[data-recent="response"]', "any")
    page.click('[data-do="replay"]')
    assert "match 1 of 2" in page.inner_text("#review").lower()
    assert "Call 650" in page.inner_text(".replay-status")
    page.click('[data-step="match"]')
    assert "match 2 of 2" in page.inner_text("#review").lower()
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert not page.locator('[data-step="match"]').count()
    assert page.locator("#review .back").count() == 2
    page.keyboard.press("Escape")
    page.select_option('[data-recent="street"]', "1")
    assert not start.count()
    page.select_option('[data-recent="wager"]', "bet")
    start.click()
    assert "1 of 1" in page.inner_text("#review").lower()
    assert "Call 600 into 2,400" in page.inner_text("#review")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="wager"]', "any")
    page.select_option('[data-recent="cost"]', "20")
    assert not page.locator("[data-review]").count()  # 20 BB only on the turn
    page.select_option('[data-recent="street"]', "2")
    assert page.locator("[data-review]").count() == 1
    assert "20 BB to call" in page.inner_text("[data-review]")
    page.click('[data-do="replay"]')
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert page.locator(".replay-board .card").count() == 4
    assert "Fold" not in page.inner_text(".replay-status")
    page.click('[data-step="restart"]')
    assert not page.locator(".replay-board .card").count()
    page.keyboard.press("Escape")
    start.click()
    assert "1 of 1" in page.inner_text("#review").lower()
    assert "Call 2,000 into 7,000" in page.inner_text("#review")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="cost"]', "50")
    page.click('[data-do="all-hands"]')
    assert page.input_value('[data-recent="cost"]') == "0"
    assert page.input_value('[data-recent="street"]') == "any"
    page.select_option('[data-recent="result"]', "lost")
    start.click()
    for i, (prompt, guess, price, move, count) in enumerate((
        ("Call 650 into 1,150", "36", "36.11%", "Call", 2),
        ("Call 600 into 2,400", "12", "20.00%", "Call", 5),
        ("Call 2,000 into 7,000", "49", "22.22%", "Fold", 6),
    )):
        body = page.inner_text("#review")
        assert prompt in body and price not in body
        assert "Never show this" not in body and "original move" not in body
        assert page.locator("#review .card").count() == count
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        assert page.locator("#price-form label").evaluate("e=>parseFloat(getComputedStyle(e).fontSize)>=12")
        field = page.locator("#price-form input")
        if i == 0:
            field.fill("101")
            field.press("Enter")
            assert field.is_visible() and price not in page.inner_text("#review")
        field.fill(guess)
        field.press("Enter")
        answer = page.inner_text("#review")
        assert not field.is_visible()
        assert price in answer and "original move was "+move in answer
        assert ["Within half", "estimate was low", "estimate was high"][i] in answer
        trial=page.locator(".price-trials")
        assert not trial.evaluate("e=>e.open")
        if i==1:
            trial.locator("summary").click()
            assert trial.locator(".trial-pair .row b").all_inner_texts()==["-3,000 chips","Break even"]
            trial.locator("select").select_option("10")
            assert trial.locator("input").input_value()=="2"
            trial.locator("input").press("ArrowRight")
            assert "3 wins out of 10" in trial.locator("output").inner_text() and "+3,000 chips" in trial.locator("output").inner_text()
        if i < 2:
            assert not page.locator(".price-summary").count()
            page.click("#price-next")
    summary = page.inner_text(".price-summary")
    assert "1 of 3" in summary and "1 too low" in summary and "1 too high" in summary
    page.click("#price-retry")
    for i,(prompt,guess) in enumerate((("Call 600 into 2,400","19.5"),("Call 2,000 into 7,000","22.22"))):
        assert prompt in page.inner_text("#review")
        assert "original move" not in page.inner_text("#review")
        assert not page.locator(".price-summary").count()
        field = page.locator("#price-form input")
        assert field.input_value() == "" and field.evaluate("el=>el===document.activeElement")
        field.fill(guess)
        field.press("Enter")
        if i == 1:
            assert "Round 2" in page.inner_text(".price-summary")
            assert "2 of 2" in page.inner_text(".price-summary")
            assert not page.locator("#price-retry").count()
        page.click("#price-next")
    assert not page.locator("dialog").is_visible()
    page.click('[data-review="0"]')
    assert page.inner_text("#review-title") == "Hand review"
    page.keyboard.press("Escape")
    assert stats(page) == before


def check_after_raise(page):
    original=stats(page)
    page.set_viewport_size({"width":320,"height":720})
    page.evaluate("""()=>{
        const key="riverlab.stats.v1",data=JSON.parse(localStorage.getItem(key));
        const hand=(id,profit,tail)=>{
            const line=[[0,1,'raise:250',200],[0,0,'call',150],[1,0,'bet:750',750],...tail];
            const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
            return {id,profit,seat:1,over:true,time:Date.now(),hole:['Ad','Kc'],
                board:['2s','5s','7s','7c','8s'].slice(0,history.at(-1).street+2),
                history,street:history.at(-1).street,pot:2*Math.abs(profit),review:[]};
        };
        data.hands=[
            hand("fold",1000,[[1,1,"allin:19750",19750],[1,0,"fold",0]]),
            hand("call",-1750,[[1,1,"raise:1500",1500],[1,0,"call",750],[2,0,"bet:1000",1000],[2,1,"fold",0]]),
            hand("raise",-1750,[[1,1,"raise:1500",1500],[1,0,"raise:4500",3750],[1,1,"fold",0]]),
            hand("fold2",1000,[[1,1,"raise:2750",2750],[1,0,"fold",0]]),
            hand("bad",995,[[1,1,"raise:1500",1500],[1,0,"fold",0]])
        ];
        data.hands[4].returned=19000;
        data.hands[4].returned_to=0;
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    record=page.locator('[data-recent="record"]')
    assert "Checked 4" in page.inner_text(".record-checks")
    assert "Mismatch 1" in page.inner_text(".record-checks")
    assert "Chip mismatch" in page.inner_text('[data-review="4"]')
    bands=page.locator(".pot-results")
    bands.locator(":scope > summary").click()
    assert "You won 2 of 4 (50%)" in bands.inner_text()
    assert bands.locator("td b").all_text_contents()==["+20","-35","-15"]
    assert not bands.locator('[data-pot-group="small"]').count()
    assert bands.evaluate("el=>el.scrollWidth<=el.clientWidth")
    pick=bands.locator('[data-outcome="losses"]')
    pick.click()
    assert "hand 1 of 2" in page.inner_text(".hand-replay").lower()
    page.click('[data-step="skip"]')
    assert "hand 2 of 2" in page.inner_text(".hand-replay").lower()
    page.keyboard.press("Escape")
    assert pick.evaluate("el=>document.activeElement===el")
    influence=bands.locator(".pot-impact")
    influence.locator("summary").click()
    assert "reverse the result" in influence.inner_text()
    assert influence.locator("b").all_inner_texts()==["-25 BB","+2.5 BB"]
    assert influence.evaluate("el=>el.scrollWidth<=el.clientWidth")
    influence.locator('[data-pot-extreme="losses"]').click()
    assert "hand 1 of 2" in page.inner_text(".hand-replay").lower()
    page.keyboard.press("Escape")
    assert stats(page)==before
    record.select_option("checked")
    assert "4 of 5" in page.inner_text(".recent-total")
    assert "-1,500 chips" in page.inner_text(".recent-total")
    assert not page.locator('[data-review="4"]').count()
    record.select_option("incomplete")
    assert "0 of 5" in page.inner_text(".recent-total")
    record.select_option("mismatch")
    assert "1 of 5" in page.inner_text(".recent-total")
    assert "+995 chips" in page.inner_text(".recent-total")
    assert not bands.count()
    assert record.evaluate("el=>document.activeElement===el")
    page.click('[data-review="4"]')
    assert "Saved result" in page.inner_text("#review") and "+995 chips" in page.inner_text("#review")
    assert "returned to you" in page.inner_text(".returned") and "750" in page.inner_text(".returned")
    assert "matched pot was 2,000 chips" in page.inner_text(".settlement-note")
    assert "replay gives +1,000 chips" in page.inner_text(".settlement-note")
    page.keyboard.press("Escape")
    page.click('[data-do="all-hands"]')
    assert record.input_value()=="any"
    page.click('[data-do="replay"]')
    for _ in range(4):
        page.click('[data-step="skip"]')
    for _ in range(5):
        assert not page.locator(".settlement-note").count()
        page.click('[data-step="next"]')
    assert "2,000" in page.inner_text(".replay-board")
    assert "19,000" not in page.inner_text(".returned")
    assert "750" in page.inner_text(".returned")
    assert "replay gives +1,000 chips" in page.inner_text(".settlement-note")
    page.keyboard.press("Escape")
    first=page.locator(".first-wagers")
    first.locator(":scope > summary").click()
    panel=first.locator(".after-raise")
    panel.locator("summary").click()
    assert "After you raised (4)" in panel.inner_text()
    assert panel.locator("strong").all_text_contents()==["-5 BB","+25 BB","-15 BB","-15 BB"]
    assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth")
    for reply,count,due in (("fold",2,"19,000"),("call",1,"750"),("raise",1,"750")):
        trigger=panel.locator(f'[data-after-raise="{reply}"]')
        trigger.click()
        assert f"hand 1 of {count}" in page.inner_text("#review").lower()
        assert "Your turn" in page.inner_text(".replay-status")
        assert "Call 750" in page.inner_text(".replay-status")
        assert page.locator(".replay-seat .back").count()==2
        page.click('[data-step="match"]')
        assert "Opponent to act" in page.inner_text(".replay-status")
        assert "Call "+due in page.inner_text(".replay-status")
        assert page.locator(".replay-board .card").count()==3
        page.click('[data-step="previous-match"]')
        assert "Your turn" in page.inner_text(".replay-status")
        page.click('[data-step="match"]')
        assert not page.locator(".raise-result").count()
        for _ in range({"fold":1,"call":3,"raise":2}[reply]):
            assert not page.locator(".raise-result").count()
            page.click('[data-step="next"]')
        result=page.locator(".raise-result")
        assert result.locator("td").all_text_contents()==(
            ["1,250","19,750","19,000","0","750","2,000"] if reply=="fold" else
            ["1,250","1,500","0","0","1,500","0"])
        assert ("+1,250 chips" if reply=="fold" else "-1,500 chips") in result.inner_text()
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        assert page.locator(".replay-seat .back").count()==2
        page.click('[data-step="previous-match"]')
        assert "Opponent to act" in page.inner_text(".replay-status")
        assert not result.count()
        if count==2:
            page.click('[data-step="skip"]')
            assert "hand 2 of 2" in page.inner_text("#review").lower()
            assert "Your turn" in page.inner_text(".replay-status")
            page.click('[data-step="next"]')
            assert "Call 2,000" in page.inner_text(".replay-status")
        page.keyboard.press("Escape")
        assert trigger.evaluate("el=>document.activeElement===el")
    page.select_option('[data-recent="result"]',"won")
    assert first.locator("[data-after-raise]").count()==1
    assert "After you raised (2)" in panel.text_content()
    page.select_option('[data-recent="result"]',"all")
    assert stats(page)==before
    page.evaluate("value=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(value))",original)
    page.reload()


def check_followup_prices(page):
    original=stats(page)
    page.set_viewport_size({"width":320,"height":720})
    page.evaluate("""()=>{
        const key="riverlab.stats.v1",data=JSON.parse(localStorage.getItem(key));
        function hand(id,profit,board,tail) {
            const line=[[0,1,'raise:250',200],[0,0,'call',150],[1,0,'bet:750',750],...tail];
            const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
            return {id,profit,seat:1,over:true,time:Date.now(),hole:['Ad','Kc'],board:board.split(' '),
                history,street:history.at(-1).street,pot:2*Math.abs(profit),review:[]};
        }
        data.hands=[
            hand("same",-1750,"2s 5s 7s",[[1,1,"raise:1500",1500],[1,0,"raise:4500",3750],[1,1,"fold",0]]),
            hand("win",2000,"2s 5s 7s 7c",[[1,1,"call",750],[2,0,"bet:1000",1000],
                [2,1,"raise:3500",3500],[2,0,"fold",0]]),
            hand("third",-2000,"2s 5s 7s 7c 8s",[[1,1,"call",750],[2,0,"bet:1000",1000],
                [2,1,"call",1000],[3,0,"bet:2000",2000],[3,1,"fold",0]])
        ];
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    study=page.locator(".response-study")
    study.locator(":scope > summary").click()
    study.locator(".reply-table > table").wait_for()
    assert "2 replies in 2 hands" in study.inner_text()
    def counts(size):
        return study.locator(f'[data-reply-size="{size}"] td').evaluate_all(
            "cells=>cells.map(td=>Number((td.querySelector('button')||td).firstChild.textContent))")
    assert counts("small")==[0,0,1] and counts("medium")==[1,0,0]
    assert counts("all")==[1,0,1]
    assert not study.locator('[data-reply-action="call"]').count()
    assert study.evaluate("p=>p.scrollWidth<=p.clientWidth")
    study.locator('[data-reply-size="small"] [data-reply-action="raise"] span').click()
    assert "Opponent to act" in page.inner_text(".replay-status")
    assert "21.43% without future bets" in page.inner_text(".reply-price")
    assert "4,500" not in page.inner_text("#review") and page.locator(".replay-seat .back").count()==2
    page.keyboard.press("Escape")
    audit=study.locator(".reply-check")
    audit.locator("summary").click()
    cells=audit.locator("td button")
    assert cells.locator("span").all_text_contents()==["0 of 1","1 of 1","0 of 1","0 of 1","0 of 1","1 of 1"]
    assert not study.locator('[data-reply-size="large"]').count()
    study.locator('[data-reply-replay="small"]').click()
    assert "Opponent to act" in page.inner_text(".replay-status")
    assert "750 / 2,000 = 37.5%" in page.inner_text(".reply-price")
    assert "3,500 chips" in page.inner_text(".reply-price")
    assert page.locator(".replay-seat .back").count()==2
    assert not page.locator(".replay-plan").count()
    assert "4,500" not in page.inner_text("#review")
    page.click('[data-step="next"]')
    assert "Raise to 4,500" in page.inner_text(".replay-status")
    assert not page.locator(".reply-price").count()
    page.keyboard.press("Escape")
    study.locator(".reply-side").select_option("you")
    assert "7 replies in 3 hands" in study.inner_text()
    button=study.locator('tfoot [data-reply-action="fold"]')
    button.press("Enter")
    assert "hand 1 of 2" in page.inner_text("#review").lower()
    assert "match 1 of 1" in page.inner_text("#review").lower()
    assert "3,000 / 3,500" in page.inner_text(".reply-price")
    page.click('[data-step="skip"]')
    assert "2,000 / 4,000" in page.inner_text(".reply-price")
    assert "25.00%" in page.inner_text(".reply-price") and "future bets" not in page.inner_text(".reply-price")
    page.keyboard.press("Escape")
    assert button.evaluate("b=>b===document.activeElement")
    study.locator('[data-reply-size="small"] [data-reply-action="call"]').click()
    assert "hand 1 of 1" in page.inner_text("#review").lower()
    assert "1,000 / 2,000" in page.inner_text(".reply-price")
    page.keyboard.press("Escape")
    assert cells.first.is_visible()
    assert cells.locator("span").all_text_contents()==["1 of 5","2 of 5","1 of 4","3 of 5","1 of 5","2 of 4"]
    assert cells.evaluate_all("btns=>btns.map(e=>e.firstChild.textContent.trim())")==[
        "20%","40%","25%","60%","20%","50%"]
    cells.nth(2).click()
    assert "hand 1 of 1" in page.inner_text("#review").lower()
    assert "match 1 of 3" in page.inner_text("#review").lower()
    page.click('[data-step="match"]')
    assert "match 2 of 3" in page.inner_text("#review").lower()
    page.keyboard.press("Escape")
    assert cells.nth(2).evaluate("b=>document.activeElement===b")
    assert audit.evaluate("e=>e.scrollWidth<=e.clientWidth")
    assert counts("small")==[1,1,1] and counts("medium")==[1,0,0]
    assert counts("large")==[0,2,1] and counts("all")==[2,3,2]
    street,kind,limit=[study.locator(".reply-"+key) for key in ("street","kind","limit")]
    street.select_option("1")
    assert counts("all")==[1,2,1]
    kind.select_option("raise")
    assert counts("all")==[1,0,0]
    assert not audit.count()
    limit.select_option("50")
    assert counts("all")==[1,0,0]  # The fold ended at 35 BB but a call would make 95 BB.
    limit.select_option("100")
    assert not study.locator("table").count()
    assert "No matching" in study.inner_text()
    limit.select_option("20")
    kind.select_option("bet")
    assert counts("all")==[0,2,1]
    street.select_option("2")
    assert counts("all")==[0,1,1]
    street.select_option("3")
    assert counts("all")==[1,0,0]
    street.select_option("any")
    kind.select_option("allin")
    assert not study.locator("table").count()
    kind.select_option("open")
    assert counts("all")==[2,3,2]
    assert study.locator("tfoot td span").all_text_contents()==["28.6%","42.9%","28.6%"]
    study.locator('[data-reply-replay="all"]').click()
    assert "hand 1 of 3" in page.inner_text("#review").lower()
    assert "750 / 500 = 150%" in page.inner_text(".reply-price")
    page.click('[data-step="match"]')
    assert "3,000 / 3,500 = 85.714%" in page.inner_text(".reply-price")
    assert "9,500 chips" in page.inner_text(".reply-price")
    page.click('[data-step="previous-match"]')
    assert "750 / 500 = 150%" in page.inner_text(".reply-price")
    page.keyboard.press("Escape")
    study.locator('[data-reply-replay="small"]').press("Enter")
    assert "hand 1 of 2" in page.inner_text("#review").lower()
    assert page.locator(".replay-board .card").count()==4
    page.click('[data-step="skip"]')
    assert "match 1 of 2" in page.inner_text("#review").lower()
    page.click('[data-step="match"]')
    assert page.locator(".replay-board .card").count()==5
    assert "2,000 / 4,000 = 50%" in page.inner_text(".reply-price")
    page.keyboard.press("Escape")
    assert study.locator('[data-reply-replay="small"]').evaluate("e=>document.activeElement===e")
    page.select_option('[data-recent="result"]',"won")
    assert counts("all")==[2,3,2]
    page.select_option('[data-recent="result"]',"all")
    assert study.evaluate("el=>el.scrollWidth<=el.clientWidth")
    first=page.locator(".first-wagers")
    first.locator(":scope > summary").click()
    ledger=first.locator(".continuations")
    ledger.locator("summary").click()
    assert ledger.locator("td").all_text_contents()==["2","1","+22.5","0","-17.5","-15","+5","-15"]
    for reply,n in [("Call",2),("Raise",1)]:
        ledger.locator(f'[data-continuation="{reply}"]').click()
        assert f"hand 1 of {n}" in page.inner_text("#review").lower()
        assert "Call 750" in page.inner_text(".replay-status")
        assert not page.locator(".wager-comparison").count()
        assert page.locator(".replay-board .card").count()==3
        page.click('[data-step="next"]')
        assert "You" in page.inner_text(".replay-status") and reply in page.inner_text(".replay-status")
        page.keyboard.press("Escape")
    panel=first.locator(".second-wagers")
    panel.locator(":scope > summary").click()
    timing=panel.locator(".wager-timing")
    assert timing.locator("option").all_inner_texts()==["Any street (3)","Same street (1)","Later street (2)"]
    values=panel.locator(".row strong")
    assert values.all_text_contents()==["30 BB","-37.5 BB","-17.5 BB","+20 BB"]
    for mode,n,totals,cost in [
        ("same",1,["15 BB","-17.5 BB","-17.5 BB","0 BB"],"3,000"),
        ("later",2,["15 BB","-20 BB","0 BB","+20 BB"],"1,000"),
    ]:
        timing.select_option(mode)
        assert values.all_text_contents()==totals
        buttons=panel.locator("[data-second-replay]")
        assert buttons.count()==n
        buttons.last.click()
        status=page.locator(".replay-status")
        marker=page.locator(".hand-replay > small")
        assert "Call "+cost in status.inner_text()
        assert ("1,500" if mode=="same" else "750")+" chips" in status.inner_text()
        assert page.locator(".replay-board .card").count()==(3 if mode=="same" else 4)
        assert "second wager" in marker.inner_text().lower()
        assert not page.locator('[data-step="match"]').count()
        page.click('[data-step="previous-match"]')
        assert "Call 750" in status.inner_text()
        assert "Paid since" not in status.inner_text()
        assert "first large wager" in marker.inner_text().lower()
        assert page.locator(".replay-board .card").count()==3
        assert not page.locator('[data-step="previous-match"]').count()
        page.click('[data-step="match"]')
        assert "Call "+cost in status.inner_text()
        assert page.locator(".replay-seat .back").count()==2
        page.keyboard.press("Escape")
        panel.locator('[data-do="wager-pairs"]').click()
        assert f"hand 1 of {n}" in marker.inner_text().lower()
        assert "Call 750" in status.inner_text()
        page.click('[data-step="next"]')
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.click('[data-step="match"]')
        assert "Call "+cost in status.inner_text()
        table=page.locator(".wager-comparison")
        assert not table.count()
        def finish_and_check(expected):
            for _ in range(6):
                if table.count():
                    break
                page.click('[data-step="next"]')
            assert table.locator("td").all_text_contents()==expected
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            assert page.locator(".replay-seat .back").count()==2
            page.click('[data-step="previous-match"]')
            assert not table.count()
        if n==1:
            finish_and_check(["Flop","Flop","750","3,000","2,000","9,500","37.50%","31.58%",
                              "Raise","Fold","-250","-1,750","-1,500","0"])
        if n==2:
            finish_and_check(["Flop","Turn","750","1,000","2,000","4,000","37.50%","25.00%",
                              "Call","Raise","-250","-1,000","+2,250","+3,000"])
            page.click('[data-step="skip"]')
            assert "hand 2 of 2" in marker.inner_text().lower()
            assert "Call 750" in status.inner_text()
            page.click('[data-step="match"]')
            page.click('[data-step="next"]')
            assert "Opponent to act" in status.inner_text()
            page.click('[data-step="next"]')
            assert "Call 2,000" in status.inner_text()
            assert not page.locator('[data-step="match"]').count()
            finish_and_check(["Flop","Turn","750","1,000","2,000","4,000","37.50%","25.00%",
                              "Call","Call","-250","-1,000","-1,750","-1,000"])
            assert "Call 1,000" in status.inner_text()
        page.click('[data-step="restart"]')
        assert not page.locator(".replay-board .card").count()
        page.click('[data-step="match"]')
        assert "Call 750" in status.inner_text()
        page.keyboard.press("Escape")
        panel.locator('[data-do="second-prices"]').click()
        assert f"question 1 of {n}" in page.inner_text("#review").lower()
        assert page.locator(".price-practice .row b").all_inner_texts()==(
            ["1,500","4,500"] if mode=="same" else ["0","1,000"])
        page.keyboard.press("Escape")
        assert timing.input_value()==mode
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    timing.select_option("all")
    assert panel.locator("[data-second-replay]").count()==3
    assert stats(page)==before
    # On a split, the final result is zero. Folding before either call would lose chips.
    page.evaluate("""()=>{
        const key="riverlab.stats.v1",data=JSON.parse(localStorage.getItem(key));
        const h=data.hands[0];
        h.history.splice(-2,2,{street:1,seat:0,token:"allin:19750",add:19000},
                              {street:1,seat:1,token:"call",add:18250});
        Object.assign(h,{street:3,board:["As","Ks","Qs","Js","Ts"],villain:["2h","3h"],profit:0,pot:40000});
        data.hands=[h];
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    split=stats(page)
    study.locator(":scope > summary").click()
    study.locator(".reply-table > table").wait_for()
    study.locator(".reply-side").select_option("you")
    assert counts("all")==[0,1,1]
    assert study.locator("tfoot td span").last.inner_text()=="50%"
    assert "1 of 1 reply (100%)" in study.locator(".raise-chances").inner_text()
    study.locator('[data-reply-replay="live"]').click()
    assert "match 1 of 1" in page.inner_text("#review").lower()
    assert "Call 750" in page.inner_text(".replay-status")
    assert not page.locator('[data-step="match"]').count()
    page.keyboard.press("Escape")
    kind.select_option("allin")
    limit.select_option("400")
    assert counts("all")==[0,1,0]
    assert study.locator("tfoot td span").last.inner_text()=="N/A"
    assert not study.locator('[data-reply-action="raise"]').count()
    study.locator('tfoot [data-reply-action="call"]').click()
    assert "future bets" not in page.inner_text(".reply-price")
    page.keyboard.press("Escape")
    assert "only fold or call" in study.locator(".raise-chances").inner_text()
    assert not study.locator('[data-reply-replay="live"]').count()
    kind.select_option("raise")
    assert counts("all")==[0,1,0]
    kind.select_option("open")
    assert not study.locator("table").count()
    first.locator(":scope > summary").click()
    ledger.locator("summary").click()
    assert ledger.locator("td").all_text_contents()==["0","1","\u2014","+2.5","\u2014","0","\u2014","+2.5"]
    assert not ledger.locator('[data-continuation="Call"]').count()
    raised=first.locator(".after-raise")
    raised.locator("summary").click()
    raised.locator('[data-after-raise="raise"]').click()
    for _ in range(5):
        assert page.locator(".replay-seat .back").count()==2
        assert not page.locator(".raise-result").count()
        page.click('[data-step="next"]')
    assert not page.locator(".replay-seat .back").count()
    assert page.locator(".raise-result td").all_text_contents()==[
        "1,250","1,500","0","18,250","19,750","20,000"]
    assert "+250 chips" in page.inner_text(".raise-result")
    page.keyboard.press("Escape")
    panel.locator(":scope > summary").click()
    panel.locator("[data-second-replay]").click()
    for expected_cards in (3,4,5):
        assert page.locator(".replay-board .card").count()==expected_cards
        assert page.locator(".replay-seat .back").count()==2
        assert not table.count()
        page.click('[data-step="next"]')
    assert not page.locator(".replay-seat .back").count()
    assert table.locator("td").all_text_contents()==[
        "Flop","Flop","750","18,250","2,000","40,000","37.50%","45.63%",
        "Raise","Call","-250","-1,750","+250","+1,750"]
    assert "+1,750 \u2212 1,500 = +250 chips" in table.inner_text()
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.keyboard.press("Escape")
    assert stats(page)==split
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.reload()


def check_next_card_replay(page):
    # Two different future boards and opponent hands share the same public flop.
    original=stats(page)
    page.evaluate("""()=>{
        const key='riverlab.stats.v1',data=JSON.parse(localStorage.getItem(key))
        const history=[{street:0,seat:1,token:'allin:20000',add:19950},
                       {street:0,seat:0,token:'call',add:19900}];
        const h={over:true,id:'a',time:Date.now(),seat:0,history,review:[],street:3,
            profit:20000,pot:40000,hole:['As','Qs'],board:['2s','5s','7s','7c','7d'],villain:['Kc','Ks']};
        data.hands=[h,{...h,id:'b',board:['2s','5s','7s','3s','4c'],villain:['Ac','Ad']}];
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    page.click('[data-do="replay"]')
    panel=page.locator(".hand-replay .next-card-study")
    advance=page.locator('[data-step="next"]')
    snapshots=[]
    for i in range(2):
        assert not panel.count()
        advance.click()
        advance.click()
        panel.locator("summary").click()
        panel.locator("select").wait_for()
        assert "47 unseen" in panel.inner_text()
        compare=panel.locator(".next-match")
        compare.locator("summary").click()
        compare.get_by_text("Comparing hands...").wait_for()
        page.clock.run_for(100)
        compare.locator(".match-counts").wait_for()
        def counts():
            totals=compare.locator(".match-counts b").all_inner_texts()[2:]
            return [sum(int(n.replace(",","")) for n in totals[j::2]) for j in (0,1)]
        assert counts()==[1035,1035]
        snapshots.append(panel.inner_html())
        pairs=compare.locator(".match-hole .cards")
        outcome=compare.locator(".match-example")
        original_pair=pairs.inner_text()
        assert outcome.locator(".card").count()==10
        for k in range(compare.locator(".match-group option").count()):
            compare.locator(".match-group").select_option(index=k)
            group=int(compare.locator(".match-group").input_value())
            for phase,label in (("before",group//3),("after",group%3)):
                button=compare.locator(f'[data-phase="{phase}"]')
                button.click()
                assert button.get_attribute("aria-pressed")=="true"
                assert outcome.locator("strong").inner_text()==["You lead.","You tie.","Your opponent leads."][label]
                assert outcome.locator(".card").count()==10
        compare.locator(".match-group").select_option(index=0)
        assert pairs.inner_text()==original_pair
        earlier=pairs.inner_text()
        equity=compare.locator(".match-equity")
        equity.locator("summary").click()
        equity.get_by_text("Counting final boards...").wait_for()
        compare.locator('[data-shift="1"]').click()
        assert pairs.inner_text()!=earlier

        def verify_equity():
            page.clock.run_for(200)
            equity.locator(".finish-line").first.wait_for()
            pair=pairs.locator(".card").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label')).join('')")
            assert equity.locator("[role=status]").get_attribute("data-pair")==pair
            return equity.inner_text()
        verify_equity()
        compare.locator('[data-shift="-1"]').click()
        assert pairs.inner_text()==earlier
        snapshots[-1]=(snapshots[-1],verify_equity())
        rivers=equity.locator(".match-rivers")
        rivers.locator(".possible-rivers summary").click()
        assert rivers.locator("[data-river]").count()==44
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        rivers.locator("[data-river]").first.click()
        assert rivers.locator(".river-pick .card").count()==15
        snapshots[-1]+=(rivers.inner_html(),)
        turns=equity.locator(".possible-turns")
        turns.locator("summary").click()
        assert turns.locator("[data-turn]").count()==45
        alt=turns.locator('[data-turn][aria-pressed=false]').first
        other_turn=alt.get_attribute("data-turn")
        alt.click()
        compare.get_by_text("Comparing hands...").wait_for()
        page.clock.run_for(150)
        compare.locator(".match-counts").wait_for()
        assert pairs.inner_text()==earlier
        snapshots[-1]+=(verify_equity(),)
        assert turns.locator("[aria-pressed=true]").get_attribute("data-turn")==other_turn
        assert panel.locator("[data-next-card][aria-pressed=true]").get_attribute("data-next-card")==other_turn
        assert page.locator(".replay-board .card").count()==3
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        buttons=panel.locator("[data-next-card]")
        buttons.first.press("End")
        assert buttons.last.get_attribute("aria-pressed")=="true"
        buttons.last.press("ArrowLeft")
        assert page.locator(".replay-board .card").count()==3
        assert page.locator(".replay-seat .back").count()==2
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        advance.click()
        assert not panel.locator("select").count()
        panel.locator("summary").click()
        panel.locator("select").wait_for()
        assert "46 unseen" in panel.inner_text()
        compare.locator("summary").click()
        compare.get_by_text("Comparing hands...").wait_for()
        page.clock.run_for(100)
        compare.locator(".match-counts").wait_for()
        assert counts()==[990,990]
        compare.locator(".match-group").select_option(index=compare.locator(".match-group option").count()-1)
        assert compare.locator(".match-example .card").count()==10
        advance.click()
        assert not panel.count()
        assert page.locator(".replay-board .card").count()==5
        assert page.locator(".replay-seat .back").count()==2
        if i==0:
            page.click('[data-step="skip"]')
    page.keyboard.press("Escape")
    assert snapshots[0]==snapshots[1]
    assert stats(page)==before
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.reload()


def check_replay(page):
    # One preflop all-in, one folded hand, and older records without a usable timeline.
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        const history=[{street:0,seat:1,token:'allin:20000',add:19950},
                       {street:0,seat:0,token:'call',add:19900}];
        data.hands[0].returned=2000;
        data.hands[0].returned_to=0;
        // A stale save contains private fields even though the user folded.
        data.hands[0].villain=['Kh','Kd'];
        data.hands[0].review=[{seat:0,street:2,action:'raise:3000',source:'Private read',
           reason:'Private answer',mix:{check:0.5,'raise:3000':0.5}},
           {seat:1,street:2,action:'fold',source:'Strategy model',reason:'Public choice'}];
        data.hands.unshift({...data.hands[0],seat:0,history,review:[],profit:20000,pot:40000,
            returned:0,board:['2s','5s','7s','7c','7d'],villain:['Kc','Ks'],showdown:'Final description'});
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before = stats(page)
    page.click('[data-do="replay"]')
    assert "hand 1 of 2" in page.inner_text(".hand-replay").lower()
    assert "150" in page.inner_text(".replay-board")
    assert page.locator('[data-step="prev"]').is_disabled()
    assert page.locator('[data-step="next"]').evaluate("el => el === document.activeElement")
    for count in (0, 0, 3, 4, 5):
        assert page.locator(".replay-board .card").count() == count
        assert page.locator("#review .back").count() == 2
        assert not page.locator('#review [aria-label="Kc"]').count()
        assert "Final description" not in page.inner_text("#review")
        assert "Your result" not in page.inner_text("#review")
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.keyboard.press("ArrowRight")
    assert page.locator("#review .back").count() == 0
    assert "+20,000 chips" in page.inner_text("#review")
    assert page.locator('#review [aria-label="Kc"]').count() == 1
    page.keyboard.press("ArrowLeft")
    assert page.locator("#review .back").count() == 2
    page.click('[data-step="restart"]')
    assert not page.locator(".replay-board .card").count()
    page.click('[data-step="skip"]')
    for _ in range(8):
        page.click('[data-step="next"]')
    assert page.inner_text('[data-step="next"]') == "Next move"
    assert page.locator(".replay-board .card b").first.evaluate("el=>getComputedStyle(el).color===getComputedStyle(el.parentElement).color")
    assert "Call 2,000" in page.inner_text(".replay-status")
    assert "7,000" in page.inner_text(".replay-board")
    assert "Never show this" not in page.inner_text("#review")
    page.click('[data-step="next"]')
    assert "5,000" in page.inner_text(".replay-board")
    assert "-2,500 chips" in page.inner_text("#review")
    assert "2,000" in page.inner_text(".returned")
    assert page.locator("#review .back").count() == 2
    page.click('[data-step="review"]')
    assert page.inner_text("#review-title") == "Hand review"
    assert page.locator("#review .back").count() == 2
    assert "Never show this" not in page.inner_text("#review")
    assert "Private" not in page.inner_text("#review")
    assert "Public choice" in page.inner_text("#review")
    assert "Opponent" in page.inner_text("#review")
    assert "Hidden hand" in page.text_content("#review")
    assert not page.locator(".best-five").count()
    page.keyboard.press("Escape")
    page.click('[data-review="1"]')
    assert "Private" not in page.inner_text("#review")
    assert page.locator("#review .back").count() == 2
    page.keyboard.press("Escape")
    page.click('[data-review="0"]')
    assert "Final description" in page.inner_text("#review")
    assert page.locator("#review .back").count() == 0
    page.keyboard.press("Escape")
    page.select_option('[data-recent="result"]', "won")
    page.click('[data-do="replay"]')
    assert not page.locator('[data-step="skip"]').count()
    for _ in range(6):
        page.click('[data-step="next"]')
    assert not page.locator("dialog").is_visible()
    assert before == stats(page)


def check_river_opening(page):
    page.evaluate("""() => {
      const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
      function hand(villain,profit,end,board=['2c','3s','7h','9c','Jd']) {
        const history=[
          [0,1,'raise:300',250],[0,0,'call',200],[1,0,'check',0],[1,1,'check',0],
          [2,0,'check',0],[2,1,'check',0],[3,0,'check',0],[3,1,'bet:300',300],
          ...end
        ].map(([street,seat,token,add])=>({street,seat,token,add}));
        const review=history.map(({seat,street,token})=>({seat,street,action:token,source:'Test',reason:'Complete'}));
        const pot=end.length===2?2400:end[0][2]==='call'?1200:600;
        return {time:Date.now(),seat:1,hole:['Ac','Ad'],board,over:true,street:3,profit,pot,villain,history,review};
      }
      const called=[[3,0,'call',300]], folded=[[3,0,'fold',0]];
      data.hands=[hand(['Ah','Kh'],600,called),hand(['Jh','Js'],-1200,[[3,0,'raise:900',900],[3,1,'call',600]]),
                  hand(['Jh','Js'],300,folded),hand([],300,folded,['Ts','Js','Qs','Ks','As']),
                  hand(['2s','4s'],0,called,['Th','Jh','Qh','Kh','Ah']),hand([],1000,called)];
      const checked=hand(['Ah','Kh'],300,called);
      checked.pot=600;
      checked.history.splice(-2,2,{street:3,seat:1,token:'check',add:0});
      checked.review=[];
      const short=hand(['Ah','Kh'],19999,called);
      short.pot=39998;
      short.history=checked.history.map(item=>({...item}));
      short.history[0]={street:0,seat:1,token:'raise:19999',add:19949};
      short.history[1].add=19899;
      short.review=[];
      data.hands.push(checked,short);
      localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    page.click('a[href="#pots"]')
    page.click('[data-study="bets"]')
    page.click('.value-example summary')
    page.click('[data-case="bluff"]')
    page.locator('[data-rate="fold"]').fill("63")
    page.click('a[href="#progress"]')
    summary=page.locator(".river-bets")
    summary.locator(":scope > summary").click()
    assert "(5)" in summary.locator(":scope > summary").inner_text()
    assert summary.locator(".row b").all_text_contents()==["-6 BB","0 BB","-6 BB"]
    for group,indices in (("called",[0,4]),("raised",[1]),("folded",[2,3])):
        section=summary.locator(f'[data-opening-band="{group}"]')
        section.locator("summary").click()
        assert section.locator("button").evaluate_all("bs=>bs.map(b=>+b.dataset.openingReview)")==indices
    folded=summary.locator('[data-opening-review="2"]')
    assert "Net +3 BB" in folded.inner_text()
    assert "Hand 3" in folded.inner_text() and "Ac Ad" in folded.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    summary.locator('[data-opening-review="1"]').click()
    assert page.locator(".river-opening[open]").count()==1
    assert not page.locator(".closing-call[open]").count()
    assert "-900 chips" in page.inner_text(".river-opening summary")
    page.keyboard.press("Escape")
    page.select_option('[data-recent="response"]',"call")
    summary.locator(":scope > summary").click()
    assert "Wager filters apply" in summary.inner_text()
    assert summary.locator(".row b").all_text_contents()==["-12 BB","-3 BB","-9 BB"]
    page.select_option('[data-recent="response"]',"any")
    page.select_option('[data-recent="ending"]',"opponent")
    summary.locator(":scope > summary").click()
    assert "No showdowns" in summary.inner_text() and not summary.locator(".row").count()
    page.select_option('[data-recent="ending"]',"any")
    values=[["+300","+600","+300"],["-300","-1,200","-900"],
            ["+300","+300","0","-300"],["+300","0"],["0","0","0"]]
    for i,expected in enumerate(values):
        page.click(f'[data-review="{i}"]')
        panel=page.locator(".river-opening")
        panel.locator("summary").click()
        if i in (2,3):
            panel.locator(".opening-outcomes b").first.wait_for()
            assert "No showdown" in panel.inner_text()
            assert page.locator(".showdown .back").count()==2
        if i==1:
            assert "includes the raise" in panel.inner_text()
            assert page.locator(".closing-call").count()==1
        actual=panel.locator(".row b").all_text_contents()
        assert actual==expected,(i,actual)
        example=page.locator("dialog .value-example")
        example.locator("summary").click()
        assert "uses your opening bet" in example.inner_text()
        assert "3 BB into 6 BB" in example.inner_text()
        assert "Betting earns 0.195 BB" in example.inner_text()
        example.locator('[data-case="risk"]').click()
        assert "Checking earns 0.48 BB" in example.inner_text()
        example.locator('[data-rate="fold"]').fill("100")
        assert "Same average return" in example.inner_text()
        assert panel.locator(".row b").all_text_contents()==expected
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.keyboard.press("Escape")
    page.click('[data-review="5"]')
    assert not page.locator(".river-opening, dialog .value-example").count()
    page.keyboard.press("Escape")
    for index in (6,7):
        page.click(f'[data-review="{index}"]')
        assert not page.locator(".river-opening").count()
        example=page.locator("dialog .value-example")
        example.locator("summary").click()
        assert "You checked" in example.inner_text()
        if index==7:
            assert "0.01 BB into 399.98 BB" in example.inner_text()
            assert "cannot raise" in example.inner_text()
            assert not example.locator("[data-case=risk]").count()
            example.locator("[data-case=bluff]").click()
            assert example.locator("[data-rate=raise]").is_disabled()
            assert example.locator("[data-rate=vsRaise]").is_disabled()
            example.locator(".value-result").scroll_into_view_if_needed()
            assert page.locator("dialog").evaluate("""d=>{
              const headline=d.querySelector('.value-headline').getBoundingClientRect();
              const toolbar=d.querySelector('form').getBoundingClientRect();
              return toolbar.bottom<=headline.top && headline.bottom<d.getBoundingClientRect().bottom;
            }""")
        else:
            assert "3 BB into 6 BB" in example.inner_text()
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.keyboard.press("Escape")
    page.click('a[href="#pots"]')
    page.wait_for_selector('.value-example[open]')
    assert page.locator('[data-rate="fold"]').input_value()=="63"
    assert page.locator('[data-rate="vsFold"]').input_value()=="0"
    page.click('a[href="#progress"]')
    assert stats(page)==before


def check_bot_filters(page):
    original=stats(page)
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.hands=[.05,.04999,.5,.125,.9,1,0].map((p,i)=>{
            const h=structuredClone(data.hands[0]);
            h.review[2].mix={check:1-p,'allin:1':p};
            if (i===3) h.review[1].mix={fold:.99,call:.01};
            return h;
        });
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    def selected(key,value):
        page.select_option(f'[data-recent="{key}"]',value)
        return page.locator('#recent-hands [data-review]').evaluate_all(
            "buttons=>buttons.map(b=>[+b.dataset.review,+b.dataset.botMove])")
    assert selected("botMove","mixed")==[[0,2],[1,2],[2,2],[3,1],[4,2]]
    assert selected("botMove","lower")==[[0,2],[1,2],[3,1]]
    assert selected("botMove","rare")==[[1,2],[3,1]]
    assert "<5%" in page.inner_text('[data-review="1"] .bot-marker')
    page.click('[data-review="1"]')
    assert "uses this action <5% of the time." in page.inner_text("#review")
    page.keyboard.press("Escape")
    assert "Preflop" in page.inner_text('[data-review="3"] .bot-marker')
    page.click('[data-review="3"] .bot-marker')
    assert page.locator('.bot-choice[open]').get_attribute('data-choice')=='1'
    assert page.locator('.bot-choice[open] summary').evaluate("e=>e===document.activeElement")
    page.keyboard.press("Escape")
    # A rare preflop call must never qualify the more common flop all-in.
    assert selected("wager","allin")==[[1,2]]
    assert selected("botMove","lower")==[[0,2],[1,2],[3,2]]
    assert selected("response","fold")==[]
    assert selected("response","call")==[[0,2],[1,2],[3,2]]
    assert selected("cost","5")==[]
    assert selected("cost","0")==[[0,2],[1,2],[3,2]]
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click('[data-review="3"]')
    assert page.locator('.bot-choice[open]').get_attribute('data-choice')=='2'
    page.keyboard.press("Escape")
    page.click('[data-do="all-hands"]')
    assert not page.locator('.bot-marker').count() and stats(page)==before
    page.evaluate("data=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(data))",original)
    page.reload()


def check_bot_choice(page):
    old_size=page.viewport_size
    page.set_viewport_size({"width":320,"height":680})
    page.goto(ORIGIN+"#progress")
    previous=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1')) || {};
        const history=[
            [0,1,'raise:19999',19949],[0,0,'call',19899],[1,0,'allin:1',1],[1,1,'call',1]
        ].map(([street,seat,token,add])=>({street,seat,token,add}));
        const review=history.map(({seat,street,token})=>({seat,street,action:token,source:'Strategy model',reason:'Decision'}));
        review[1].mix={fold:0,call:1,'allin:20000':0};
        review[2].mix={check:.875,'allin:1':.125};
        review[2].reason="One pair. The reference uses this action 0.0% of the time.";
        review[3].mix={fold:.5,call:.5};
        review[3].reason='Calling costs 1 into 39999. Break-even equity without future bets is 0.0%.';
        data.hands=[{time:Date.now(),over:true,seat:1,street:3,hole:['As','Js'],villain:['Kc','Ks'],
            board:['2s','5s','7c','Kh','Kd'],profit:-20000,pot:40000,history,review}];
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    page.click('[data-review="0"]')
    assert "0.0025%" in page.inner_text("#review")
    assert page.locator("#review .mix.played").count()==2
    assert "uses this action 12.5% of the time." in page.inner_text("#review")
    panels=page.locator(".bot-choice")
    assert panels.count()==2
    panels.first.locator("summary").click()
    assert "Only Call" in panels.first.inner_text()
    assert not panels.first.locator("input").count()
    choice=panels.last
    choice.locator("summary").click()
    assert "One pair" in choice.inner_text() and "Four of a kind" not in choice.inner_text()
    assert "12.5%" in choice.inner_text() and "87.5%" in choice.inner_text()
    assert choice.locator(".card").count()==7
    assert not choice.locator('[aria-label="Kh"],[aria-label="Kd"],[aria-label="As"]').count()
    assert choice.evaluate("e=>e.scrollWidth<=e.clientWidth")
    assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
    field=choice.locator("input")
    answer=choice.locator('[role="status"]')
    for value in ("", "-1","1"):
        field.fill(value)
        assert field.get_attribute("aria-invalid")=="true" and "Example" not in answer.inner_text()
    for value,move in (("0","Check"),(".87499","Check"),(".875","All-in 1"),(".99999","All-in 1")):
        field.fill(value)
        assert answer.locator("strong").inner_text()==move
        assert ("Same move" in answer.inner_text())==(move=="All-in 1")
    choice.locator("button").click()
    assert 0<=float(field.input_value())<1
    example=field.input_value()
    page.click('[data-replay-move="2"]')
    assert not panels.count() and page.locator("#review .back").count()==2
    page.click('[data-step="return"]')
    assert field.input_value()==example
    assert stats(page)==before
    page.keyboard.press("Escape")
    check_bot_filters(page)
    # Suppress explanations for damaged notes, hidden cards and inconsistent results.
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        const h=data.hands[0];
        const damaged=structuredClone(h);
        damaged.review[1].mix={fold:.2,call:.3};
        damaged.review[2].mix={'allin:1':.8,'bet:1':.2};
        damaged.review[3].mix={call:1.5,fold:-.5};
        const folded=structuredClone(h);
        folded.history[3]={street:1,seat:1,token:'fold',add:0};
        folded.review[3].action='fold';
        folded.street=1; folded.board=folded.board.slice(0,3); folded.profit=-19999; folded.pot=39999;
        data.hands=[damaged,{...h,profit:20000},folded];
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    for index in range(3):
        page.click(f'[data-review="{index}"]')
        assert not panels.count() and not page.locator(".mix.played").count()
        if index==0:
            assert page.inner_text("#review").count("Frequencies are unavailable.")==3
            assert not page.locator("#review .mix").count()
            assert "0.0% of the time" not in page.inner_text("#review")
            assert page.locator("#review .move-chips").count()==4
        if index==2:
            assert "hidden hand" in page.inner_text("#review").lower(), page.inner_text("#review")
            assert not page.locator('#review [aria-label="Kc"]').count()
        page.keyboard.press("Escape")
    page.select_option('[data-recent="botMove"]','mixed')
    assert not page.locator('#recent-hands [data-review]').count()
    page.evaluate("""value=>value===null ? localStorage.removeItem('riverlab.stats.v1') :
                  localStorage.setItem('riverlab.stats.v1',value)""",previous)
    page.set_viewport_size(old_size)
    page.reload()


def submit_bluff(page,risk,rate,expected):
    assert page.locator("#review-title").inner_text()=="River bluff prices"
    assert not page.locator("#review .card").count()
    assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
    form=page.locator("#price-form")
    form.locator("[name=chips]").fill(str(risk))
    form.locator("[name=percent]").fill(str(rate))
    form.locator("button").click()
    assert expected in page.inner_text(".price-practice [role=status]")
    assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")


def check_bluff_examples(page):
    old=page.viewport_size
    page.set_viewport_size({"width":320,"height":650})
    before=stats(page)
    page.click('[data-do="bluff-prices"]')
    for n,(risk,rate,answer) in enumerate([
        (300,33.33,"300 / 900 = 33.33%"),
        (1000,49.5,"1,000 / 2,000 = 50.00%"),
        (3600,60,"3,600 / 6,000 = 60.00%"),
        (1800,50,"1,800 / 3,600 = 50.00%"),
        (1800,50,"1,500 / 3,300 = 45.45%"),
        (15000,53.57,"15,000 / 28,000 = 53.57%"),
    ],1):
        assert f"question {n} of 6" in page.inner_text(".price-practice").lower()
        submit_bluff(page,risk,rate,answer)
        if n==1:
            trial=page.locator(".price-trials")
            trial.locator("summary").click()
            assert trial.locator(".trial-pair .row b").all_inner_texts()==["-300 chips","+600 chips"]
            trial.locator("select").select_option("1000")
            slider=trial.locator("input")
            assert slider.input_value()=="334"
            slider.press("Home")
            assert "-300,000 chips" in trial.locator("output").inner_text()
            slider.press("End")
            assert "+600,000 chips" in trial.locator("output").inner_text()
            assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
        if n<6:
            page.click("#price-next")
    assert "5 of 6 correct on both" in page.inner_text(".price-summary")
    page.click("#price-retry")
    assert "1,800" in page.inner_text(".price-practice h3")
    submit_bluff(page,1500,45.45,"1 of 1 correct on both")
    page.click("#price-next")
    assert stats(page)==before
    page.set_viewport_size(old)


def check_saved_bluffs(page):
    study=page.locator(".response-study")
    start=study.locator("[data-reply-bluffs]")
    study.locator(":scope > summary").click()
    study.locator('.reply-table p').first.wait_for()
    assert "Skipped 1" in study.inner_text(),study.inner_text()
    assert not start.count()
    initial=stats(page)
    # Remove the unreturned excess from the saved pot. Keep a stale sizing note.
    page.evaluate("""() => {
        const key="riverlab.stats.v1",data=JSON.parse(localStorage.getItem(key));
        data.hands[0].pot=2400;
        localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    study.locator(":scope > summary").click()
    assert "(2)" in start.inner_text()
    study.locator(".reply-kind").select_option("raise")
    assert "(1)" in start.inner_text()
    start.click()
    assert "Your wager" in page.inner_text(".price-practice")
    assert page.locator(".price-practice .row b").all_text_contents()==["1,800","300"]
    submit_bluff(page,1500,45.45,"1,500 / 3,300 = 45.45%")
    page.click("#price-next")
    study.locator(".reply-side").select_option("you")
    start.click()
    assert "Opponent wager" in page.inner_text(".price-practice")
    submit_bluff(page,900,50,"900 / 1,800 = 50.00%")
    page.keyboard.press("Escape")
    study.locator(".reply-limit").select_option("50")
    assert not start.count()
    assert stats(page)==before
    page.evaluate("d=>localStorage.setItem('riverlab.stats.v1',JSON.stringify(d))",initial)
    page.reload()


def check_bluff_sizes(page):
    # The player bets 300, faces a raise to 900 and raises again to 1,800.
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        const history=[
            [0,1,'raise:300',250],[0,0,'call',200],[1,0,'check',0],[1,1,'check',0],
            [2,0,'check',0],[2,1,'check',0],[3,0,'bet:300',300],[3,1,'raise:900',900],
            [3,0,'raise:1800',1500],[3,1,'fold',0]
        ].map(([street,seat,token,add])=>({street,seat,token,add}));
        const review=history.map(({seat,street,token})=>({seat,street,action:token,source:'Test',reason:'Decision'}));
        review[6].sizing={total:300,call:300,pot:900,low:100,high:19700,menu:[300,600,19700]};
        review[8].sizing={total:1800,call:900,pot:3300,low:1500,high:19700,menu:[2100,19700]};
        review[8].custom={total:1800,call:900,pot:3300,equity:0.01};
        review[9].source="Equity fallback";
        data.hands=[{time:Date.now(),over:true,seat:0,street:3,hole:['As','Js'],
            board:['2s','5s','7c','8h','9d'],profit:1200,pot:3300,history,review}];
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    before=stats(page)
    page.click('[data-review="0"]')
    sizes=page.locator(".size-comparison")
    assert sizes.count()==2
    assert "21.43%" in page.inner_text(".call-price")
    assert "hidden after a fold" in page.inner_text(".call-price")
    assert "random hand" not in page.inner_text(".call-price")
    sizes.first.locator("summary").click()
    assert "300 chips at risk, 33.33% folds" in sizes.first.inner_text()
    assert "600 chips at risk, 50.00% folds" in sizes.first.inner_text()
    sizes.last.locator("summary").click()
    risk=sizes.last.locator(".bluff-price")
    assert "pot of 1,800" in risk.inner_text()
    assert "1,500 chips at risk, 45.45% folds" in risk.inner_text()
    assert "1,800 chips at risk, 50.00% folds" in risk.inner_text()
    field=sizes.last.locator("input")
    field.fill("1499")
    assert not risk.locator(".alternative-risk").inner_text()
    assert "50.00%" not in risk.inner_text()
    sizes.last.locator('[data-compare="19700"]').click()
    assert "19,400 chips at risk, 91.51% folds" in risk.inner_text()
    field.fill("1500")
    assert "1,200 chips at risk, 40.00% folds" in risk.inner_text()
    moves=page.locator('[data-replay-move]')
    assert moves.count()==10
    lines=page.locator(".move-chips")
    assert lines.count()==10
    assert "Pot before 1,800" in lines.nth(8).inner_text()
    assert "Added 1,500" in lines.nth(8).inner_text() and "Pot after 3,300" in lines.nth(8).inner_text()
    assert "600 chips to call, then 900 more (37.5%" in lines.nth(8).inner_text()
    assert "Returned 900" in lines.nth(9).inner_text() and "Matched pot 2,400" in lines.nth(9).inner_text()
    moves.nth(8).click()
    assert page.inner_text("#review-title")=="Hand replay"
    assert page.locator("#review .back").count()==2
    assert not page.locator("#review article, #review .size-comparison").count()
    assert "Call 600" in page.inner_text(".replay-status")
    assert "1,800" in page.inner_text(".replay-board")
    assert "Raise to 900" in page.inner_text(".replay-status")
    assert "Raise to 1,800" not in page.inner_text("#review")
    page.keyboard.press("ArrowLeft")
    page.click('[data-step="return"]')
    assert page.inner_text("#review-title")=="Hand review"
    assert moves.nth(8).evaluate("b=>document.activeElement===b")
    assert field.input_value()=="1500" and risk.is_visible()
    moves.first.click()
    assert not page.locator(".replay-board .card").count()
    assert page.locator('[data-step="prev"]').is_disabled()
    page.click('[data-step="return"]')
    moves.last.click()
    page.click('[data-step="next"]')
    assert page.locator("#review .back").count()==2
    assert page.inner_text('[data-step="next"]')=="Return to review"
    page.click('[data-step="next"]')
    assert moves.last.evaluate("b=>document.activeElement===b")
    assert field.input_value()=="1500" and risk.is_visible()
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.keyboard.press("Escape")
    assert stats(page)==before
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.hands[0].review[8].sizing.pot=3200;
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.reload()
    page.click('[data-review="0"]')
    assert sizes.count()==1
    page.keyboard.press("Escape")


def check_range_recovery(page):
    page.click('a[href="#ranges"]')
    retry = page.locator('[data-do="reload-ranges"]')
    retry.wait_for()
    assert "incomplete preflop ranges" in page.inner_text("main")
    ranks = "AKQJT98765432"
    matrix = {}
    for i, a in enumerate(ranks):
        for j, b in enumerate(ranks):
            label = a+b if i==j else a+b+"s" if i<j else b+a+"o"
            matrix[label] = [.4, .6]
    matrix["AA"] = [.00003, .99997]
    matrix["KK"] = [.04999, .95001]
    charts=[]
    path=[]
    for price in (250,875,1925,4235):
        position="BB" if len(path)%2 else "SB"
        moves=["fold"]+(["call"] if path else [])+[f"raise:{price}", "allin:20000"]
        def extend(row):
            return row+[0]*(len(moves)-2)
        charts.append(dict(position=position, actions=moves, history=path,
                           matrix={k:extend(v) for k,v in matrix.items()}, aggregate=extend([.4,.6])))
        charts.append(dict(position="SB" if position=="BB" else "BB",
                           history=path+["allin:20000"], actions=["fold","call"],
                           matrix=matrix, aggregate=[.4,.6]))
        path=path+[f"raise:{price}"]
    charts.append(dict(position="SB", history=path, actions=["fold","call"],
                       matrix=matrix, aggregate=[.4,.6]))
    bad = dict(charts[-1], matrix={**matrix, "AKs": [.6, .6]})
    answers = iter([charts[:-1], [*charts[:-1],bad], charts[::-1]])
    def respond(r):
        r.fulfill(json=next(answers))

    page.route("**/api/ranges", respond)
    for _ in range(2):
        retry.click()
        retry.wait_for()
        assert not page.locator("[data-combo]").count()
    retry.click()
    page.wait_for_selector("[data-combo]")
    assert page.locator("[data-combo]").count() == 169
    page.click('[data-combo="AA"]')
    assert "Pair" in page.inner_text("aside")
    assert "40%" in page.inner_text("aside")
    assert "<0.1%" in page.inner_text("aside") and ">99.9%" in page.inner_text("aside")
    page.click('[data-combo="KK"]')
    assert "<5%" in page.inner_text("aside")
    page.unroute("**/api/ranges", respond)
    assert page.evaluate("[0,.0002,.05,.050001,.082].map(gapBB)") == [
        "0", "&lt;0.001", "0.05", "&gt;0.05", "0.082"
    ]


def check_mistake_order(page):
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.queue=[.06,3,2,4.25,5,32.193,.09].map((gap,i)=>({
            key:i===5?'sample':'old'+i, stage:0,due:Date.now()+60000,
            miss:{seat:0,street:3,hole:['As','Js'],gap,action:'Fold'}
        }));
        data.queue.push({key:'legacy',stage:1,due:Date.now()});
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.goto(ORIGIN+"#progress")
    page.reload()
    queue=stats(page)["queue"]
    check_progress_jumps(page,["recent-hands","practice-stats","spaced-review","missed-decisions","practice-export"])
    buttons = page.locator("[data-mistake]")
    assert buttons.evaluate_all("rows=>rows.map(b=>+b.dataset.mistake)") == [5,4,3,1,2,6,0]
    assert page.locator("[data-mistake]:visible").count() == 5
    page.click("#missed-decisions summary")
    assert page.locator("[data-mistake]:visible").count() == 7
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    with page.expect_request("**/api/drill") as request:
        buttons.first.click()
    assert request.value.post_data_json == {"key":"sample"}
    answer(page, True)
    # The saved gap conflicts with the current 1 BB answer for folding.
    assert not page.locator(".previous-miss").count()
    assert "does not match" in page.inner_text(".changed-miss")
    assert stats(page)["queue"] == queue
    page.click('a[href="#progress"]')
    page.reload()
    assert not page.locator('[data-mistake="5"]').count()
    with page.expect_download() as exported:
        page.click('[data-do="practice-report"]')
    report=json.loads(exported.value.path().read_text(encoding="utf8"))
    assert report["reviews"][5]["key"]=="sample"
    assert "lastMistake" not in report["reviews"][5]
    assert stats(page)["queue"] == queue


def check_unanswered(page):
    def catalog(route):
        route.fulfill(json=dict(trained=False, drills=4, practiceKeys=["sample","legacy","second","third"]))

    seen = []

    def fresh_question(route):
        key = route.request.post_data_json["key"]
        assert key not in ("sample","legacy")
        seen.append(key)
        if len(seen)==1:
            route.fulfill(status=503,json={"error":"Busy"})
            return
        route.fulfill(json=dict(key=key, pool=4, street=3, pot_type="srp200_lab", seat=0,
                                pot=700, stacks=[19750,19550], history=HISTORY, hole=["As","Js"],
                                board=["2d","8c","6c","Jd","9s"], actions=["Fold","Call"]))

    page.route("**/api/status", catalog)
    page.route("**/api/drill", fresh_question)
    page.goto(ORIGIN+"#progress")
    page.reload()
    page.wait_for_selector('[data-do="unanswered"]')
    assert "2 of 4" in page.inner_text("#practice-coverage")
    page.click('[data-do="unanswered"]')
    page.click('[data-do="retry"]')
    answer(page, True)
    assert seen[0] == seen[1]
    assert "1 unanswered" in page.inner_text(".heading")
    page.click('[data-do="unanswered"]')
    answer(page, False)
    assert set(seen) == {"second","third"}
    page.click('[data-do="finish-unanswered"]')
    page.wait_for_selector("#practice-coverage")
    page.reload()
    page.wait_for_selector("#practice-coverage strong")
    assert "Library complete" in page.inner_text("#practice-coverage")
    assert not page.locator('[data-do="unanswered"]').count()
    assert stats(page)["attemptTypes"]["first"]["n"] == 3
    page.unroute("**/api/drill",fresh_question)
    page.unroute("**/api/status",catalog)


def check_export_isolation(page):
    """Extra fields from another version stay in the save and out of the report."""
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        const hidden={privateHistory:'saved-hand-marker',cards:['Ks','Kd']};
        data.streets['1']={n:1,total:0.3,notes:hidden};
        data.strengths['Two pair']={n:1,total:0.3,hand:hidden};
        data.attemptTypes.first.lastHand=hidden;
        data.attemptTypes.newField=hidden;
        data.practicePots.newField=hidden;
        data.practicePots.under20.hand=hidden;
        data.pairedPractice.items[0].first.hand=hidden;
        data.pairedPractice.items[0].extra=hidden;
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.goto(ORIGIN+"#progress")
    page.reload()
    original=stats(page)
    with page.expect_download() as exported:
        page.click('[data-do="practice-report"]')
    report=json.loads(exported.value.path().read_text(encoding="utf8"))
    assert "saved-hand-marker" not in str(report)
    assert report["streets"]["1"] == report["strengths"]["Two pair"] == {"n":1,"total":0.3}
    assert report["attemptTypes"]["keys"]==original["attemptTypes"]["keys"]
    assert set(report["attemptTypes"]["first"]) == {"n","correct","gap"}
    assert set(report["practicePots"]["under20"])=={"n","correct","gap"}
    paired=report["pairedPractice"]
    assert "items" not in paired and paired["tracked"]==len(original["pairedPractice"]["items"])
    assert all(item["id"] not in str(paired) for item in original["pairedPractice"]["items"])
    for mode in ("latest","due"):
        totals=paired["all"][mode]
        assert totals["first"]["n"]==sum(totals[k] for k in ("lower","same","higher"))
        for group in ("byStreet","byPot"):
            for period in ("first","latest"):
                for metric in ("n","correct","gap"):
                    combined=sum(r[mode][period][metric] for r in paired[group].values())
                    assert abs(combined-totals[period][metric])<1e-8
    assert stats(page)==original


def check_damaged_progress(page):
    page.evaluate("""() => {
        const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
        data.hands.push(null, {profit:1, hole:[{}]}, {...data.hands[0],review:false});
        data.queue=[null,{key:"sample",stage:0,due:Date.now()}, {key:"junk",stage:7,due:"bad"}];
        data.strengths=null;
        data.practicePots.under20.correct=999999;
        data.pairedPractice.items[0].first.gap=-1;
        data.streets={"1":{n:"unknown",total:0}};
        localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    original = stats(page)
    page.goto(ORIGIN+"#progress")
    page.reload()
    assert "in memory" in page.inner_text("#error")
    assert "1 due" in page.inner_text("#spaced-review")
    assert "New results in memory only" in page.inner_text(".heading")
    with page.expect_download() as exported:
        page.click('[data-do="practice-report"]')
    report = json.loads(exported.value.path().read_text(encoding="utf8"))
    assert report["format"] == "riverlab-practice-v1"
    assert "hands" not in report and "villain" not in str(report)
    assert report["attempts"] == original["attempts"]
    assert "practicePots" not in report and "pairedPractice" not in report
    assert len(report["reviews"]) == 1 and report["reviews"][0]["key"] == "sample"
    assert page.locator("[data-review]").count() == len(original["hands"])-3
    page.click('[data-do="repeat"]')
    answer(page, True)
    assert stats(page) == original, "Partial recovery changed the original browser save"
    page.click('a[href="#progress"]')
    assert "0 due" in page.inner_text("#spaced-review")
    assert "Invalid Date" not in page.inner_text("main")
    with page.expect_download() as latest:
        page.click('[data-do="practice-report"]')
    in_memory = json.loads(latest.value.path().read_text(encoding="utf8"))
    assert in_memory["attempts"] == original["attempts"]+1
    assert in_memory["reviews"][0]["stage"] == 1
    assert stats(page) == original
    page.evaluate("""localStorage.setItem('riverlab.stats.v1','{broken')""")
    page.reload()
    assert "in memory" in page.inner_text("#error")
    assert not page.locator("[data-review]").count()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')") == "{broken"


def main():
    with sync_playwright() as pw:
        browser = launch_browser(pw)
        page = browser.new_page()
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", reply)
        start = datetime(2026, 1, 10, tzinfo=timezone.utc)
        page.clock.install(time=start)
        page.clock.pause_at(start + timedelta(minutes=1))
        page.goto(ORIGIN + "#practice")
        check_bluff_examples(page)
        check_schedule(page)
        check_paired_drills(page)
        check_pair_retry(page)
        check_solution_revision(page)
        check_failed_filter(page)
        check_invalid_grades(page)
        check_due_panel(page)
        check_missing_review(page)
        check_recent_hands(page)
        check_saved_pages(page)
        check_endings(page)
        check_call_prices(page)
        check_after_raise(page)
        check_followup_prices(page)
        check_next_card_replay(page)
        check_replay(page)
        check_bot_choice(page)
        check_bluff_sizes(page)
        check_saved_bluffs(page)
        check_river_opening(page)
        check_range_recovery(page)
        check_mistake_order(page)
        check_unanswered(page)
        check_export_isolation(page)
        check_comparison_recovery(page)
        check_fractional_question(page)
        check_invalid_questions(page)
        check_damaged_progress(page)
        assert not errors, errors
        browser.close()
        print("Practice review checks passed")


if __name__ == "__main__":
    main()
