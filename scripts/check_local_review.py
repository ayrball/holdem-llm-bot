"""Exercise the real local Riverlab server in a private browser on a random port."""
import argparse
from decimal import Decimal
import re
from functools import lru_cache
import json

from local_test_server import test_server

from playwright.sync_api import sync_playwright
from riverlab_browser import launch_browser


def choose_button(route):
    # Choose the opening seat. All hand data and decisions come from the server.
    body=route.request.post_data_json
    if not body or set(body)=={"deal"}:
        route.continue_(post_data=json.dumps({**body,"seat":1}))
    else:
        route.continue_()



def check_pending_navigation(browser,url):
    """Opening another tab in the app must not skip a pending hand recovery."""
    page=browser.new_page(viewport={"width":320,"height":750})
    page.set_default_timeout(5000)
    pending,plays,errors=[],[],[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def play(route):
        plays.append(route.request.post_data_json)
        if len(plays)==1:
            pending.append(route)
        else:
            route.continue_()
    page.route("**/api/play",play)
    try:
        with page.expect_request("**/api/play"):
            page.goto(url+"#play")
        page.click('a[href="#practice"]')
        page.wait_for_selector('#view[aria-busy="true"] .filters')
        with page.expect_response("**/api/play") as event:
            choose_button(pending.pop())
        hand=event.value.json()
        page.wait_for_selector('#view[aria-busy="false"]')
        assert page.locator("[data-choice]").count(), "Practice lost the request during the hand load"
        assert len(plays)==1 and not hand["over"]

        # Reload on Practice, then switch to Play before the first question arrives.
        page.route("**/api/drill",lambda route:pending.append(route))
        with page.expect_request("**/api/drill"):
            page.reload()
        page.click('a[href="#play"]')
        page.wait_for_selector('#view[aria-busy="true"] .dock')
        pending.pop().continue_()
        page.wait_for_selector('#view[aria-busy="false"]')
        assert plays[1:]==[{"resume":hand["id"]}],plays
        assert page.locator('[data-action="fold"]').is_enabled()
        assert not page.locator('[data-do="deal"]').count()
        # Leaving the destination again must cancel the deferred page load.
        page.click('a[href="#practice"]')
        with page.expect_request("**/api/drill"):
            page.reload()
        page.click('a[href="#play"]')
        page.click('a[href="#progress"]')
        page.wait_for_selector('a[href="#progress"][aria-current="page"]')
        pending.pop().fulfill(status=503,json={"error":"Temporary practice failure"})
        page.wait_for_selector('#view[aria-busy="false"]')
        assert len(plays)==2
        page.click('a[href="#practice"]')
        page.wait_for_selector('[data-do="retry"]')
        assert not pending and "Temporary practice failure" in page.inner_text("#error")
        page.click('a[href="#play"]')
        page.wait_for_selector('[data-action="fold"]:enabled')
        assert plays[2:]==[{"resume":hand["id"]}]
        assert not errors,errors
    finally:
        page.close()


def check_invalid_size_navigation(browser,url):
    """Never revive a previous legal wager while an invalid replacement is pending."""
    page=browser.new_page(viewport={"width":320,"height":750})
    page.set_default_timeout(5000)
    requests=[]
    def record(route):
        requests.append(route.request.post_data_json)
        choose_button(route)
    page.route("**/api/play",record)
    try:
        page.goto(url+"#play")
        field=page.locator('input[aria-label="Exact chip total"]')
        submit=page.locator('[data-do="size"]')
        for text in ("20001","","99.5","199"):
            field.fill("20000")
            field.fill(text)
            assert submit.is_disabled()
            page.click('a[href="#progress"]')
            page.wait_for_selector("#recent-hands",state="attached")
            page.click('a[href="#play"]')
            field.wait_for()
            assert field.input_value()==text,("Invalid wager changed",text,field.input_value())
            assert submit.is_disabled() and field.get_attribute("aria-invalid")=="true"
            assert not page.locator('.sizer [aria-pressed="true"]').count()
        page.locator(".pot-fraction").select_option("300")
        assert field.input_value()=="300" and submit.is_enabled()
        assert len(requests)==1
        page.click('[data-action="fold"]')
        page.wait_for_selector(".finish")
        page.select_option('select[aria-label="Next seat"]',"1")
        page.click('[data-do="deal"]')
        field.wait_for()
        assert submit.is_enabled() and field.input_value()!="300"
    finally:
        page.close()


def check_play_sequence(browser,url):
    """Play fresh, private hands through the actual buttons and numeric controls."""
    page=browser.new_page(viewport={"width":320,"height":780})
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.set_default_timeout(8000)
    page.route("**/api/play",choose_button)
    try:
        seen=set()
        backups=set()
        net=0
        def reply(submit):
            with page.expect_response("**/api/play") as event:
                submit()
            view=event.value.json()
            page.wait_for_selector('#view[aria-busy="false"]')
            assert not page.inner_text("#error"), (page.inner_text("#error"),view)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator(".arena .back").count()==(0 if view["villain"] else 2)
            assert page.locator(".board .card").count()==len(view["board"])
            return view

        for i,(seat,opening) in enumerate(((1,317),(1,200),(1,19999),(1,20000),(1,250),(0,None),(0,None),(1,None))):
            if not i:
                view=reply(lambda:page.goto(url+"#play"))
            else:
                page.select_option('select[aria-label="Next seat"]',str(seat))
                view=reply(lambda:page.click('[data-do="deal"]'))
            assert view["seat"]==seat and view["id"] not in seen
            seen.add(view["id"])
            while not view["over"]:
                assert not page.locator(".river-counts").count()
                if opening is not None:
                    field=page.locator('input[aria-label="Exact chip total"]')
                    button=page.locator('[data-do="size"]')
                    if not i:
                        picker=page.locator(".pot-fraction")
                        for total in (200,233,250,300,400,500):
                            picker.select_option(str(total))
                            assert field.input_value()==str(total) and not picker.input_value()
                            assert button.inner_text()==f"Raise to {total}"
                            assert page.locator(".sizer input[type=range]").input_value()==str(total)
                            assert f"Pot if called {2*total:,}" in page.inner_text("#size-preview")
                            assert page.locator(".events .row").count()==2
                    field.fill("199")
                    assert button.is_disabled()
                    assert "Pot if called" not in page.inner_text("#size-preview")
                    field.fill(str(opening))
                    assert button.is_enabled()
                    preview=page.inner_text("#size-preview")
                    assert f"Add {opening-50:,}" in preview
                    assert f"Opponent call {opening-100:,}" in preview and f"Pot if called {opening*2:,}" in preview
                    expected_label="All-in" if opening==20000 else "Raise to"
                    assert button.inner_text()==f"{expected_label} {opening:,}"
                    result=reply(button.click)
                    assert result["history"][0]["token"]==("allin" if opening==20000 else "raise")+":"+str(opening)
                    opening=None
                else:
                    action="call" if view["call_add"] else "check"
                    result=reply(lambda:page.click(f'[data-action="{action}"]'))
                assert result["id"]==view["id"] and result["seq"]==view["seq"]+1
                view=result
            net+=view["profit"]
            page.click('[data-do="review"]')
            assert page.locator("#review article").count()==len(view["history"])
            for pos,move in enumerate(view["history"]):
                article=page.locator("#review article").nth(pos)
                backup=view["review"][pos]["source"]=="Equity fallback"
                explain=bool(view["villain"]) and move["seat"]!=seat and not backup
                if backup:
                    # The backup rule is not a strategy. Only the price of a call may be a percentage.
                    shown=article.inner_text()
                    wanted="Not graded." if move["seat"]==seat else "The bot used its backup rule here."
                    assert wanted in shown and not article.locator(".mix").count(),shown
                    assert not any(s in shown for s in ("of the time","random hand","showdown equity")),shown
                    backups.add(move["seat"]==seat)
                assert article.locator(".bot-choice").count()==int(explain)
                assert article.locator(".mix.played").count()==int(explain)
                if explain:
                    note=view["review"][pos]
                    assert note["mix"][move["token"]]>0
                    assert article.locator(".mix").nth(list(note["mix"]).index(move["token"])).locator("small").inner_text().lower()=="played"
                    assert article.locator(".bot-choice input").count()==int(sum(p>0 for p in note["mix"].values())>1)
                panel=article.locator(".preflop-compare")
                if move["seat"]!=seat or move["street"]!=0:
                    assert not panel.count()
                elif pos==0:
                    panel.locator("summary").click()
                    assert panel.locator("tbody tr").count()==3
                    outside=move["token"] not in ("fold","raise:250","allin:20000")
                    assert ("outside this chart" in panel.inner_text())==outside
                    assert panel.locator("th span").count()==int(not outside)
                    assert panel.evaluate("p=>p.scrollWidth<=p.clientWidth")
            page.evaluate("""([line,seat])=>{
              const node=q=>document.querySelector("#review "+q);
              const many=q=>Array.from(document.querySelectorAll("#review "+q));
              for(const [i,move] of line.entries()){
                const before=many('[data-replay-move]')[i];
                before.click();
                if (many('.back').length!==2 || many('.replay-board .card').length!==[0,3,4,5][move.street] ||
                    node('article') || node('.showdown') || node('.best-five') || node('.river-counts'))
                  throw Error("Replay revealed future information");
                if (!node('.replay-status').textContent.includes(move.token==='call'?
                     'Call '+move.add.toLocaleString('en-US'):''))
                  throw Error("Replay call price differs");
                const plan=node('.replay-plan');
                if (!!plan!==(move.seat===seat)) throw Error("Replay plan for wrong player");
                if (plan) {
                  if (plan.querySelector('.plan-recorded').textContent) throw Error("Move leaked");
                  plan.open=true;
                  const menu=plan.querySelector('select'), custom=plan.querySelector('input');
                  const raw=move.token.split(':')[1] || move.token;
                  menu.value=Array.from(menu.options).some(o=>o.value===raw)?raw:'custom';
                  menu.dispatchEvent(new Event('change'));
                  if (menu.value==='custom') {
                    custom.value=raw;
                    custom.dispatchEvent(new Event('input'));
                  }
                  if (plan.querySelector('.plan-values b')?.textContent!==move.add.toLocaleString('en-US'))
                    throw Error("Replay plan did not reproduce the recorded chip amount");
                  plan.querySelector('.plan-reveal').click();
                  if (!plan.querySelector('.plan-recorded b') || many('.back').length!==2)
                    throw Error("Replay reveal changed card visibility");
                }
                node('[data-step="return"]').click();
                if (document.activeElement!==before) throw Error("Review lost focus");
              }
            }""",[view["history"],seat])
            if view["villain"]:
                page.click(".best-five summary")
                assert page.locator(".best-five .card").count()==10
                expected="You win." if view["profit"]>0 else "Your opponent wins." if view["profit"]<0 else "Split pot."
                assert page.inner_text(".best-five strong")==expected
            else:
                assert not page.locator(".best-five").count()
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            page.keyboard.press("Escape")
            page.wait_for_selector("#review article",state="detached")
            saved=page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
            assert saved["net"]==net and saved["count"]==len(seen)
            assert {h["id"] for h in saved["hands"]}==seen
        # The last hand starts with a button call. No table covers that line, so
        # the player always makes at least one backup-rule decision in it.
        assert True in backups, "No backup-rule decision was reviewed"
        assert not errors,errors
    finally:
        page.close()


def check_missing_deal(browser,url):
    page=browser.new_page()
    page.set_default_timeout(6000)
    lost=[]
    def lose_request(route):
        body=route.request.post_data_json
        assert set(body)=={"deal"} and len(body["deal"])==32
        lost.append((body,route.fetch(post_data=json.dumps(dict(body,seat=1))).json()))
        route.abort()
    page.route("**/api/play", choose_button)
    page.route("**/api/play",lose_request,times=1)
    page.goto(url+"#play")
    page.wait_for_selector('[data-do="retry"]')
    assert page.evaluate("sessionStorage.getItem('riverlab.active.v1')")=="deal/"+lost[0][0]["deal"]+"/"
    with page.expect_response("**/api/play") as recovered:
        page.reload()
    assert recovered.value.json()==lost[0][1]
    page.click('[data-action="fold"]')
    page.wait_for_selector(".finish")
    page.select_option('select[aria-label="Next seat"]',"1")
    def lose_next(route):
        body=route.request.post_data_json
        assert body["seat"]==1 and body["deal"]!=lost[0][0]["deal"]
        lost.append((body,route.fetch().json()))
        route.abort()
    page.route("**/api/play",lose_next,times=1)
    page.click('[data-do="deal"]')
    page.wait_for_selector('[data-do="retry"]')
    assert page.locator('[data-do="deal"]').is_disabled()
    with page.expect_response("**/api/play") as repeated:
        page.click('[data-do="retry"]')
    page.wait_for_selector('[data-action="fold"]')
    assert repeated.value.request.post_data_json==lost[1][0]
    assert repeated.value.json()==lost[1][1]
    assert page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1')).count")==1
    page.close()


def check_resume(browser,url):
    page = browser.new_page(viewport={"width":320,"height":780})
    page.set_default_timeout(6000)
    failures=[]
    page.on("pageerror",lambda error:failures.append(str(error)))
    page.route("**/api/play", choose_button)
    with page.expect_response("**/api/play") as start:
        page.goto(url+"#play")
    initial = start.value.json()
    active = "sessionStorage.getItem('riverlab.active.v1')"
    stats = "JSON.parse(localStorage.getItem('riverlab.stats.v1'))"
    page.wait_for_selector('[data-action="fold"]')
    assert page.evaluate(active)==initial["id"]
    page.click('a[href="#progress"]')
    page.reload()
    with page.expect_response("**/api/play") as resumed:
        page.click('a[href="#play"]')
    assert resumed.value.request.post_data_json==dict(resume=initial["id"])
    assert resumed.value.json()==initial

    # An explicit rejection leaves the original hand available.
    page.route("**/api/play",lambda route:route.fulfill(status=400,json={"error":"Invalid move"}),times=1)
    page.click('[data-action="call"]')
    page.wait_for_selector('[data-do="retry"]')
    assert "Invalid move" in page.inner_text("#error")
    assert page.locator('[data-action="fold"]').is_enabled()
    # The engine sees the fold. The tab never receives the reply.
    def lose_reply(route):
        assert route.fetch().json()["profit"]==-50
        route.abort()
    page.route("**/api/play", lose_reply, times=1)
    page.click('[data-action="fold"]')
    page.wait_for_selector('[data-do="retry"]')
    assert page.evaluate(active)==initial["id"] and page.evaluate(stats) is None
    assert page.locator('[data-action="fold"]').is_disabled()
    page.click('a[href="#practice"]')
    page.wait_for_selector('[data-choice="0"]:enabled')
    assert not page.locator('[data-do="retry"]').count()
    page.click('a[href="#play"]')
    page.wait_for_selector('[data-do="retry"]')
    assert page.locator('[data-action="fold"]').is_disabled()
    page.reload()
    page.wait_for_selector(".finish")
    assert page.evaluate(active) is None
    assert page.evaluate(stats)["net"]==-50
    assert page.evaluate(stats)["count"]==1

    # Replay the lookup, as if another tab inherited a copy of the identifier.
    page.evaluate("id=>sessionStorage.setItem('riverlab.active.v1',id)",initial["id"])
    page.reload()
    page.wait_for_selector(".finish")
    assert page.evaluate(stats)["count"]==1
    assert page.evaluate(active) is None
    page.evaluate("sessionStorage.setItem('riverlab.active.v1','f'.repeat(32))")
    page.reload()
    page.wait_for_selector('[data-do="deal"]:enabled')
    assert "Hand expired" in page.inner_text("#error")
    assert not page.locator('[data-do="retry"]').count()
    assert page.evaluate(active) is None
    page.click('[data-do="deal"]')
    page.wait_for_selector('[data-action="fold"]')
    assert page.evaluate(active) not in (None,initial["id"])
    assert page.evaluate(stats)["count"]==1
    assert not failures,failures
    page.close()


def check_inconsistent_table(browser,url):
    page=browser.new_page()
    page.set_default_timeout(6000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.route("**/api/play",choose_button)
    page.goto(url+"#play")
    page.wait_for_selector('[data-action="fold"]')
    original=page.evaluate("sessionStorage.getItem('riverlab.active.v1')")
    replies=[]

    def damage(route):
        payload=route.fetch().json()
        replies.append(payload)
        if len(replies)==1:
            payload["villain"]=["Ac","Ad"]
        elif len(replies)==2:
            payload["profit"]=20000
        elif len(replies)==3:
            payload["review"][0]["mix"]={"check":1}
        elif len(replies)==4:
            payload["hole"].reverse()
        else:
            payload["id"]="0"*32
        route.fulfill(json=payload)

    page.route("**/api/play",damage,times=5)
    page.click('[data-action="fold"]')
    for i in range(5):
        page.wait_for_selector('[data-do="retry"]')
        assert not page.locator(".finish").count()
        assert page.locator(".arena .back").count()==2
        assert page.evaluate("sessionStorage.getItem('riverlab.active.v1')")==original
        assert not page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        assert "score has not changed" in page.inner_text("#error") if i<3 else "another hand" in page.inner_text("#error")
        page.click('[data-do="retry"]')
    page.wait_for_selector(".finish")
    data=page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
    assert data["count"]==1 and data["net"]==-50 and data["hands"][0]["id"]==original
    assert not errors,errors
    page.close()


def check_conflicting_tabs(browser,url):
    """Two tabs inherit one deal. Only the first legal action can count."""
    context=browser.new_context()
    context.route("**/api/play",choose_button)
    context.set_default_timeout(6000)
    try:
        first,second=context.new_page(),context.new_page()
        first.goto(url+"#play")
        first.wait_for_selector('[data-action="fold"]')
        hand_id=first.evaluate("sessionStorage.getItem('riverlab.active.v1')")
        second.goto(url+"#progress")
        second.evaluate("id=>sessionStorage.setItem('riverlab.active.v1',id)",hand_id)
        second.click('a[href="#play"]')
        second.wait_for_selector('[data-action="call"]')
        first.click('[data-action="fold"]')
        first.wait_for_selector(".finish")
        second.click('[data-action="call"]')
        second.wait_for_selector('[data-do="retry"]')
        assert "different move" in second.inner_text("#error")
        assert second.locator('[data-action="call"]').is_disabled()
        with second.expect_response("**/api/play") as restored:
            second.click('[data-do="retry"]')
        assert restored.value.request.post_data_json==dict(resume=hand_id)
        second.wait_for_selector(".finish")
        stats=second.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
        assert stats["count"]==1 and stats["net"]==-50
        assert stats["hands"][0]["history"][-1]["token"]=="fold"
    finally:
        context.close()


def simultaneous_hands(browser, url):
    """Hold the progress lock until both real hand replies have arrived."""
    context = browser.new_context()
    context.route("**/api/play", choose_button)
    pages = [context.new_page(),context.new_page()]
    errors = []
    try:
        for page in pages:
            page.on("pageerror", lambda error:errors.append(str(error)))
            page.set_default_timeout(6000)
            page.goto(url+"#play")
            page.wait_for_selector('[data-action="fold"]')
        a,b = pages
        a.evaluate("""() => {
          navigator.locks.request('riverlab.stats.v1', () =>
              new Promise(resolve=>{window.releaseResults=resolve;}));
        }""")
        a.wait_for_function("typeof releaseResults==='function'")
        for page in pages:
            with page.expect_response("**/api/play") as result:
                page.evaluate("""document.querySelector('[data-action="fold"]').click()""")
            assert result.value.json()["profit"] == -50
            assert not page.locator(".finish").count()
        a.evaluate("releaseResults()")
        for page in pages:
            page.wait_for_selector(".finish")
            assert "-50 chips" in page.inner_text(".finish")
        for page in pages:
            page.click('a[href="#progress"]')
            page.wait_for_selector("[data-review]")
            data = page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
            assert data["count"] == 2 and data["net"] == -100
            assert len({h["id"] for h in data["hands"]}) == 2
            assert all(not h["villain"] for h in data["hands"])
            assert page.locator("[data-review]").count() == 2
        assert not errors, errors
    finally:
        context.close()


def play_and_review(page, url):
    page.route("**/api/play", choose_button)
    page.goto(url + "#play")
    page.click('[data-action="fold"]')
    page.wait_for_selector('[data-do="review"]')
    assert "-50 chips" in page.inner_text(".finish")
    assert "opponent" in page.inner_text(".returned")
    sample=page.inner_text("main .tip")
    assert sample.startswith("Human play sample")
    if "No human comparison available" not in sample:
        assert "You (preflop, fold)" in sample and "across human players" in sample
        percentages=re.findall(r"(?:fold|call|raise) ([0-9.]+)%",sample)
        assert len(percentages)==3 and sum(map(Decimal,percentages))==100
    page.click('a[href="#progress"]')
    page.select_option('[data-recent="result"]', "lost")
    assert "1 of 1" in page.inner_text(".recent-total")
    assert "Pot 1 BB" in page.inner_text("[data-review]")
    assert not page.locator('[data-do="prices"]').count()
    page.reload()
    page.click("[data-review]")
    assert page.locator("#review .back").count() == 2
    assert not page.locator(".river-counts").count()
    assert "Calling costs 50 into 150" in page.inner_text("#review")
    assert page.inner_text("#review .tip")==sample
    assert "You" in page.inner_text("#review article")
    page.keyboard.press("Escape")


def check_paired_progress(browser,url):
    """Grade a public drill twice against the packaged solver bank, then retry it."""
    key="3bp200_lab-Jc3d2c-16-8d6d"
    page=browser.new_page(viewport={"width":320,"height":740})
    page.set_default_timeout(6000)
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    def fixed(route):
        route.continue_(post_data=json.dumps({"key":key}))
    try:
        page.route("**/api/drill",fixed)
        page.goto(url+"#practice")
        page.click('[data-choice="0"]')
        page.wait_for_selector("#feedback")
        # A new visit can draw the same question. A single round cannot.
        page.reload()
        with page.expect_response("**/api/grade") as result:
            page.click('[data-choice="2"]')
        page.wait_for_selector("#feedback")
        gap=result.value.json()["gap_bb"]
        assert gap>5 and result.value.json()["revisit"]
        page.unroute("**/api/drill",fixed)
        page.click('a[href="#progress"]')
        page.reload()
        panel=page.locator(".practice-pairs")
        panel.locator("summary").click()
        panel.locator(".pair-band").select_option("atLeast20")
        panel.locator(".pair-street").select_option("2")
        assert panel.locator(".attempt-row span").all_inner_texts()==["1 of 1 accepted","0 of 1 accepted"]
        assert "Higher gap 1" in panel.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        with page.expect_download() as exported:
            page.click('[data-do="practice-report"]')
        report=json.loads(exported.value.path().read_text(encoding="utf8"))["pairedPractice"]
        both=report["all"]
        assert report["byPot"]["atLeast20"]==report["byStreet"]["2"]==both
        assert both["due"]["first"]["n"]==0
        assert both["latest"]["first"]==dict(n=1,correct=1,gap=0)
        assert both["latest"]["latest"]==dict(n=1,correct=0,gap=gap)
        assert key not in str(report)
        with page.expect_response("**/api/drill") as event:
            panel.locator("[data-pair-retry]").click()
        assert event.value.request.post_data_json=={"key":key}
        page.wait_for_selector("[data-choice]:enabled")
        assert not page.locator("#feedback,.previous-miss").count()
        page.click('[data-choice="0"]')
        page.wait_for_selector("#feedback")
        page.click('a[href="#progress"]')
        panel.locator("summary").click()
        assert "Same 1" in panel.inner_text()
        assert not panel.locator("[data-pair-retry]").count()
        assert not errors,errors
    finally:
        page.close()


def check_paired_wagers(browser,url):
    # Exercise the same fixed hand cases against the actual server assets.
    from check_reviews_ui import check_followup_prices, check_bluff_examples
    page=browser.new_page(viewport={"width":320,"height":720})
    page.set_default_timeout(6000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    try:
        page.goto(url+"#practice")
        page.click('[data-choice="0"]:enabled')
        page.wait_for_selector("#feedback")
        check_bluff_examples(page)
        page.goto(url+"#progress")
        page.wait_for_selector("#app-copy")
        original=page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
        check_followup_prices(page)
        assert page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")==original
        assert not errors,errors
    finally:
        page.close()


def check_next_cards(browser,url):
    from pokerkit import StandardHighHand
    page=browser.new_page(viewport={"width":320,"height":765})
    page.set_default_timeout(5000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(url+"#practice")
    page.wait_for_selector("[data-choice]:enabled")
    panel=page.locator(".next-card-study")
    for street in (1,2,3):
        if page.locator(f'[data-filter=street] option[value="{street}"]').is_disabled():
            continue
        with page.expect_response("**/api/drill") as request:
            page.select_option("[data-filter=street]",str(street))
        q=request.value.json()
        assert not panel.count()
        page.click('[data-choice="0"]')
        page.wait_for_selector("#feedback")
        if street==3:
            assert not panel.count()
            continue
        before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        panel.locator("summary").click()
        menu=panel.locator("select")
        menu.wait_for()
        totals=[int(x) for x in panel.locator(".row b").all_text_contents()]
        assert sum(totals)==48-street
        seen=set(q["hole"]+q["board"])
        for idx in range(menu.locator("option").count()):
            menu.select_option(index=idx)
            buttons=panel.locator("[data-next-card]")
            codes=buttons.evaluate_all("els=>els.map(e=>e.dataset.nextCard)")
            assert not seen.intersection(codes) and len(set(codes))==len(codes)
            seen.update(codes)
            assert panel.locator("[data-next-card][tabindex='0']").count()==1
            buttons.first.press("End")
            assert buttons.last.evaluate("e=>e===document.activeElement && e.getAttribute('aria-pressed')==='true'")
            shown=panel.locator(".next-outcome .card").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")
            expected=StandardHighHand.from_game("".join(q["hole"]),"".join(q["board"]+[codes[-1]]))
            assert StandardHighHand.from_game("".join(shown))==expected
            assert panel.locator(".next-outcome strong").inner_text()==expected.entry.label.value
            buttons.last.press("Home")
            assert buttons.first.evaluate("e=>e===document.activeElement")
            if len(codes)>1:
                buttons.first.press("ArrowRight")
                assert buttons.nth(1).get_attribute("aria-pressed")=="true"
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert len(seen)==52
        compare=panel.locator(".next-match")
        compare.locator("summary").click()
        compare.locator(".match-counts").wait_for()
        assert ("1,035" if street==1 else "990") in compare.inner_text()
        custom=compare.locator(".match-custom")
        custom.locator("summary").click()
        first,second=custom.locator("select").all()
        code=panel.locator('[data-next-card][aria-pressed=true]').get_attribute("data-next-card")
        possible=seen-set(q["hole"]+q["board"]+[code])
        for field,other in ((first,second),(second,first)):
            assert set(field.locator("option").evaluate_all("opts=>opts.map(o=>o.value)"))==possible
            assert field.locator("option:disabled").count()==1
            assert field.locator("option:disabled").get_attribute("value")==other.input_value()
        # Select the lower card first to check that the menu retains the user's order.
        choices=[r+s for r in "23456789TJQKA" for s in "cdhs"
                 if r+s in possible-{first.input_value(),second.input_value()}]
        target=[choices[0],choices[-1]]
        first.select_option(target[0])
        second.select_option(target[1])
        assert [first.input_value(),second.input_value()]==target
        for field,c in ((first,target[1]),(second,target[0])):
            assert field.locator("option:disabled").get_attribute("value")==c
        equity=compare.locator(".match-equity")
        assert not equity.locator(".finish-line").count()
        equity.locator("summary").click()
        equity.locator(".finish-line").first.wait_for()
        from itertools import combinations
        rival=compare.locator(".match-hole .card").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")
        assert rival==target
        def group_digit(board):
            a,b=[StandardHighHand.from_game("".join(pair),"".join(board)) for pair in (q["hole"],rival)]
            return 0 if a>b else 1 if a==b else 2
        assert int(compare.locator(".match-group").input_value())==3*group_digit(q["board"])+group_digit(q["board"]+[code])
        remaining=seen-set(q["hole"]+q["board"]+rival)
        assert code in remaining
        shares=dict.fromkeys(remaining,0)
        for j,extra in enumerate(([],[code])):
            totals=[0,0,0]
            for runout in combinations(remaining-set(extra),5-len(q["board"])-len(extra)):
                shared="".join(q["board"]+extra+list(runout))
                a,b=[StandardHighHand.from_game("".join(pair),shared) for pair in (q["hole"],rival)]
                totals[0 if a>b else 1 if a==b else 2]+=1
                if not j:
                    for c in runout:
                        shares[c]+=1 if a>b else 0.5 if a==b else 0
            assert sum(totals)==((990,44) if street==1 else (44,1))[j]
            line=equity.locator(".finish-line").nth(j)
            assert [int(x) for x in line.locator(".river-legend b").all_text_contents()]==totals
            pct=100*(totals[0]+totals[1]/2)/sum(totals)
            assert line.locator(".row b").inner_text()==f"{pct:.2f}% share"
        rivers=equity.locator(".match-rivers")
        rivers.locator(".possible-rivers summary").click()
        turn=q["board"]+([code] if street==1 else [])
        by_card=rivers.locator("[data-river]").evaluate_all(
            "els=>els.map(b=>[b.dataset.river,b.closest('[data-finish]').dataset.finish])")
        assert len(by_card)==44 and {c for c,_ in by_card}==remaining-set(turn)
        for c,kind in by_card:
            assert kind==("wins","ties","losses")[group_digit(turn+[c])]
        assert equity.evaluate("e=>e.scrollWidth<=e.clientWidth")
        rivers.locator("[data-river]").last.click()
        shown=rivers.locator(".river-pick>.cards .card").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")
        assert shown==turn+[by_card[-1][0]]
        assert rivers.locator(".best-five[open] .card").count()==10
        assert equity.evaluate("e=>e.scrollWidth<=e.clientWidth")
        turns=equity.locator(".possible-turns")
        if street==1:
            turns.locator("summary").click()
            rows=turns.locator("[data-turn]").evaluate_all(
                "els=>els.map(b=>[b.dataset.turn,b.closest('.turn-band').querySelector('.row span').innerText])")
            assert len(rows)==45 and {c for c,_ in rows}==remaining
            assert [shares[c] for c,_ in rows]==sorted(shares.values(),reverse=True)
            for c,label in rows:
                assert label==f"{shares[c]*100/44:.2f}% share"
            assert turns.locator('[aria-pressed="true"]').get_attribute("data-turn")==code
            next_card=next(c for c,_ in rows if c not in (code,choices[1]))
            turns.locator(f'[data-turn="{next_card}"]').click()
            turns.locator(f'[data-turn="{next_card}"][aria-pressed=true]').wait_for(state="attached")
            assert panel.locator('[data-next-card][aria-pressed=true]').get_attribute("data-next-card")==next_card
            assert compare.locator('[data-phase=after]').inner_text()=="With "+next_card
            assert [first.input_value(),second.input_value()]==target
            assert int(compare.locator(".match-group").input_value())==3*group_digit(q["board"])+group_digit(q["board"]+[next_card])
            assert equity.locator(".finish-line .row b").last.inner_text()==f"{shares[next_card]*100/44:.2f}% share"
            assert not rivers.locator(".river-pick .card").count()
            assert rivers.locator(f'[data-river="{code}"]').count()==1
        else:
            assert not turns.count()
        first.select_option(choices[1])
        assert not rivers.locator(".river-pick .card").count()
        rivers.locator(".possible-rivers").wait_for()
        assert not rivers.locator(f'[data-river="{choices[1]}"]').count()
        assert rivers.locator(f'[data-river="{choices[0]}"]').count()==1
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    assert not errors,errors
    page.close()


def check_saved_preflop(browser,url):
    page=browser.new_page(viewport={"width":320,"height":680})
    page.set_default_timeout(6000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    try:
        def sample(seat,cards,moves,profit):
            return dict(seat=seat,hole=cards.split(),street=0,time=1,over=True,profit=profit,
                        board=[],villain=["Js","Qd"],history=[
                            dict(street=0,seat=1-i%2,token=token,add=amount)
                            for i,(token,amount) in enumerate(moves)])
        fold=("fold",0)
        opening=("raise:250",200)
        db=dict(hands=[
            sample(1,"9c 2d",[("raise:317",267),fold],100),
            sample(0,"Ad Ks",[opening,fold],-100),
            sample(1,"Ks As",[opening,("raise:875",775),fold],-250),
            sample(0,"4s 4h",[("raise:317",267),fold],-100),
            sample(0,"6c 6h",[("allin:20000",19950),fold],-100),
        ], queue=[])
        page.add_init_script("localStorage.setItem('riverlab.stats.v1',JSON.stringify("+json.dumps(db)+"))")
        page.goto(url+"#progress")
        button=page.locator("[data-do=saved-pre]")
        assert button.inner_text().endswith("(5)")
        before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        panel=page.locator(".preflop-quiz")
        button.click()
        for cards,expected in [("9c 2d","3.17 BB"),("Ad Ks","Fold"),("Ks As","2.5 BB"),
                               ("Ks As","Fold"),("6c 6h","Fold")]:
            assert "Saved hand" in panel.inner_text()
            assert not panel.locator(".pre-record").count()
            assert panel.locator(".card").evaluate_all("xs=>xs.map(x=>x.getAttribute('aria-label'))")==cards.split()
            panel.locator("[data-pre-pick]").first.click()
            result=panel.locator(".pre-record").inner_text()
            assert expected in result
            assert ("outside this chart" in result)==(cards=="9c 2d")
            assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
            panel.locator("[data-pre-next]").click()
        page.select_option("[data-recent=street]","0")
        assert button.inner_text().endswith("(3)")
        page.select_option("[data-recent=wager]","allin")
        assert button.inner_text().endswith("(1)")
        button.click()
        assert "66" in panel.locator("h3").inner_text()
        page.keyboard.press("Escape")
        page.select_option("[data-recent=response]","raise")
        assert not button.count()
        page.select_option("[data-recent=response]","fold")
        page.select_option("[data-recent=street]","3")
        assert not button.count()
        assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        assert not errors,errors
    finally:
        page.close()


def check_preflop_recall(browser,url):
    page=browser.new_page(viewport={"width":320,"height":700})
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.set_default_timeout(5000)
    try:
        page.goto(url+"#ranges")
        page.wait_for_selector("[data-pre-line]")
        bank=page.request.get(url+"api/ranges").json()
        before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        panel=page.locator(".preflop-quiz")
        for i,node in enumerate(bank):
            page.select_option("#line",str(i))
            page.click("[data-pre-line]")
            assert panel.locator("button").first.evaluate("el=>el===document.activeElement")
            if i!=4:
                assert panel.locator("[data-pre-pick]").count()==len(node["actions"])
                page.keyboard.press("Escape")
                continue
            missed=set()
            for size in (8,2):
                seen=set()
                for index in range(size):
                    assert not panel.locator(".pre-result").text_content()
                    assert not panel.locator(".range").count()
                    hand=panel.locator("h3").inner_text().split()[2]
                    assert hand not in seen
                    seen.add(hand)
                    pair=panel.locator(".cards .card").evaluate_all("xs=>xs.map(x=>x.getAttribute('aria-label'))")
                    assert "".join(c[0] for c in pair)==hand[:2] and pair[0]!=pair[1]
                    assert (pair[0][1]==pair[1][1])==hand.endswith("s")
                    assert "61.6 BB" in panel.inner_text()
                    assert "Call 23.1 BB" in panel.inner_text()
                    mix=node["matrix"][hand]
                    best=mix.index(max(mix))
                    wrong=size==8 and index in (0,6)
                    if wrong:
                        missed.add(hand)
                    pick=(best+int(wrong))%len(mix)
                    panel.locator(f"[data-pre-pick='{pick}']").click()
                    assert ("Correct." in panel.inner_text())==bool(not wrong)
                    assert not panel.locator("[data-pre-pick]").count()
                    assert panel.locator(".range .row").count()==len(mix)
                    assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
                    if index+1<size:
                        panel.locator("[data-pre-next]").click()
                if size==8:
                    assert "6 of 8 correct" in panel.inner_text()
                    panel.locator("[data-pre-retry]").click()
                else:
                    assert seen==missed and "2 of 2 correct" in panel.inner_text()
                    assert not panel.locator("[data-pre-retry]").count()
                    panel.locator("[data-pre-next]").click()
            assert page.locator("[data-pre-line]").evaluate("el=>el===document.activeElement")
        page.click('[data-combo="72o"]')
        hand_mode=page.locator("[data-pre-hand]")
        assert hand_mode.inner_text()=="Practice 72o on 3 lines"
        page.click('[data-combo="AKs"]')
        assert hand_mode.inner_text()=="Practice AKs on 9 lines"
        hand_mode.click()
        seen=set()
        for _ in range(9):
            title=panel.locator("h3").inner_text()
            assert "AKs" in title and title not in seen
            seen.add(title)
            assert not panel.locator(".pre-price").count()
            panel.locator("[data-pre-pick]").first.click()
            assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
            if "All-in 200 BB" in panel.locator("p").first.inner_text():
                pot=float(title.split()[-2])
                percent=(400-pot)/4
                assert f"{percent:g}% of the final 400 BB" in panel.locator(".pre-price").inner_text()
            else:
                assert not panel.locator(".pre-price").count()
            panel.locator("[data-pre-next]").click()
        assert hand_mode.evaluate("el=>el===document.activeElement")
        assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        assert not errors,errors
    finally:
        page.close()


def ranges_and_practice(page):
    page.click('a[href="#ranges"]')
    page.wait_for_selector("#line")
    assert page.locator("#line option").count() == 9
    assert page.locator(".matrix [role=row]").count()==13
    assert page.locator(".matrix [role=gridcell]").count()==169
    page.focus("#line")
    for key,hand in (("Tab","AKs"),("ArrowDown","KK"),("ArrowLeft","AKo"),("ArrowLeft","AKo"),
                     ("End","K2s"),("ArrowRight","K2s"),("Home","AKo"),("Control+End","22"),
                     ("ArrowDown","22"),("Control+Home","AA"),("ArrowUp","AA"),("ArrowRight","AKs")):
        page.keyboard.press(key)
        assert page.evaluate("document.activeElement.dataset.combo")==hand
        assert page.locator(".matrix [tabindex='0']").count()==1
        assert page.locator(".matrix [aria-describedby]").count()==1
        assert page.locator(".matrix [aria-pressed=true]").get_attribute("data-combo")==hand
        assert page.inner_text("#range-hand h2").startswith(hand)
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.id")=="line"
    for i in range(9):
        page.select_option("#line", str(i))
        assert page.locator("[data-combo]").count() == 169
        page.click('[data-combo="AKs"]')
        assert "Same suit" in page.inner_text("aside")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#line","4")
    page.click('[data-combo="72o"]')
    assert "SB with 72o" in page.inner_text(".prior-total")
    assert "<0.001%" in page.inner_text(".prior-total")
    assert "rarely" in page.inner_text(".prior-total")
    assert page.locator(".earlier-raises .row").count()==4
    assert page.locator(".earlier-raises .row strong").count()==2
    page.click('[data-combo="AKs"]')
    assert "rarely" not in page.inner_text(".prior-total")
    page.select_option("#line","1")
    assert "first decision for BB" in page.inner_text(".earlier-raises")
    page.select_option("#line","0")
    assert not page.locator(".earlier-raises").count()
    page.click('a[href="#practice"]')
    page.wait_for_selector("[data-choice]")
    assert not page.locator("#feedback").count()
    def stale(route):
        payload = route.request.post_data_json
        payload["question"]["actions"].reverse()
        route.continue_(post_data=json.dumps(payload))

    page.route("**/api/grade", stale, times=1)
    page.click('[data-choice="0"]')
    page.wait_for_selector('[data-do="retry"]')
    assert "This drill changed" in page.inner_text("#error")
    assert not page.locator("#feedback").count()
    assert page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1')).attempts") == 0
    with page.expect_response("**/api/grade") as response:
        page.click('[data-do="retry"]')
    result = response.value.json()
    page.wait_for_selector("#feedback")
    assert result["reason"] in page.inner_text("#feedback")
    page.click(".practice-mix summary")
    sliders=page.locator(".mix-unit input")
    sliders.first.wait_for(state="visible")
    assert sliders.count()==len(result["mix"])
    page.click(".mix-costs > summary")
    costs=page.locator(".mix-cost-rows b")
    assert costs.count()==len(result["mix"])
    has_qwen="lm_mix" in result
    assert bool(page.locator('[data-plan="qwen"]').count())==has_qwen
    for preset in (["qwen"] if has_qwen else [])+["even","solver","answer"]:
        page.click(f'[data-plan="{preset}"]')
        assert page.get_attribute(f'[data-plan="{preset}"]',"aria-pressed")=="true"
        ticks=sliders.evaluate_all("xs=>xs.map(x=>x.valueAsNumber)")
        assert sum(ticks)==1000 and min(ticks)>=0
        for label,tick,ev in zip(costs.all_text_contents(),ticks,result["evs"],strict=True):
            expected=tick*(max(result["evs"])-ev)/1000
            if label=="<0.005 chips":
                assert 0<expected<.005
            else:
                assert abs(float(label.removesuffix(" chips").replace(",",""))-expected)<=.00500001
        if preset in ("solver","qwen"):
            source=result["mix" if preset=="solver" else "lm_mix"]
            assert all(abs(v/1000-q)<.00101 for v,q in zip(ticks,source,strict=True))
            if preset=="qwen":
                assert "solver supplies all action values" in page.inner_text(".mix-values")
        if preset=="answer":
            assert ticks[0]==1000
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    sliders.first.press("Home")
    assert page.locator(".mix-costs[open]").count()==1
    assert costs.first.inner_text()=="0 chips"
    assert page.locator(".mix-cost-rows small").first.inner_text().startswith("0% ")
    assert "Gap to best action" in page.inner_text(".mix-values")
    assert page.locator("#feedback > .mix").count() == len(result["mix"])
    page.click('a[href="#progress"]')
    data = page.evaluate("JSON.parse(localStorage.getItem('riverlab.stats.v1'))")
    assert data["attempts"] == data["count"] == 1
    assert data["correct"] == int(not result["revisit"])
    assert len(data["queue"]) == int(result["revisit"])
    assert data["net"] == -50
    page.click(".attempts summary")
    page.wait_for_selector('[data-do="unanswered"]')
    with page.expect_response("**/api/drill") as unseen:
        page.click('[data-do="unanswered"]')
    question = unseen.value.json()
    assert question["key"] not in data["attemptTypes"]["keys"]
    assert not {"mix","evs","best","reason"}.intersection(question)
    page.wait_for_selector('[data-choice="0"]:enabled')
    assert data["attemptTypes"]["first"] == dict(n=1,correct=data["correct"],gap=result["gap_bb"])
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_river_prices(browser,url):
    """Changing the wager must preserve both kinds of range and the hidden cards."""
    page=browser.new_page(viewport={"width":320,"height":780})
    page.set_default_timeout(7000)
    errors,requests=[],[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r: requests.append(r.post_data_json) if r.url.endswith("/api/river-review") else None)
    try:
        page.goto(url+"#progress")
        page.evaluate("""() => {
            const line=[[0,1,'raise:300',250],[0,0,'call',200],[1,0,'check',0],[1,1,'check',0],
                [2,0,'check',0],[2,1,'check',0],[3,0,'check',0],[3,1,'bet:200',200],
                [3,0,'raise:600',600],[3,1,'raise:2400',2200],[3,0,'fold',0]];
            const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
            const review=history.map(({street,seat,token})=>({street,seat,action:token,reason:'Example',source:'Test'}));
            const h={time:Date.now(),over:true,street:3,seat:0,hole:['As','Ad'],villain:['Ks','Kh'],
                board:['Ac','Ah','Kc','Qc','4h'],pot:1800,profit:-900,history,review};
            localStorage.setItem('riverlab.stats.v1',JSON.stringify({hands:[h,{...h,pot:2400}],queue:[]}));
        }""")
        page.reload()
        original=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        page.click('[data-review="0"]')
        picker=page.locator(".river-price select")
        assert picker.input_value()=="10"
        assert page.locator("[data-river-price]").count()==2
        page.click('[data-river-price="8"]')
        page.wait_for_selector(".rank-filter[open]")
        assert picker.input_value()=="8" and picker.evaluate("s=>s===document.activeElement")
        assert "Raise to 600" in page.inner_text(".river-price")
        assert "20.00%" in page.inner_text(".river-price")
        possible=page.locator(".folded-call")
        possible.locator("summary").click()
        assert possible.locator("tbody th").all_inner_texts()==["Win","Lose"]
        assert possible.locator("td").all_inner_texts()==["+500","+800","+1,400","-500","-200","+400"]
        assert "Folding here gives -300" in possible.inner_text()
        assert page.locator("#review .back").count()==2
        page.click('[data-mark="none"]')
        for name in ("Full house","Straight flush"):
            page.locator('.rank-item').filter(has_text=name).locator("input").check()
        page.select_option('[aria-label="Full house relative weight"]','5')
        page.click(".rank-impact summary")
        assert "Calling earns" in page.inner_text(".rank-impact p")
        page.click('.river-example > summary')
        picks=page.locator(".example-picks select")
        for a,b,w in (("Tc","Jc","75"),("2c","3c","25")):
            picks.first.select_option(a)
            picks.last.select_option(b)
            page.click("[data-list-add]")
            page.locator(".hand-list-item select").first.select_option(w)
        values=page.locator(".hand-list-value")
        assert "Calling returns 50 chips" in values.inner_text()
        assert "25.00% share" in values.inner_text()
        prices=values.locator(".price-point")
        assert prices.locator("b").all_text_contents()==["+50","-450"]
        assert "Need 20.00%" in prices.first.inner_text()
        assert "Need 33.33%" in prices.last.inner_text()
        assert prices.first.get_attribute("aria-current")=="true"
        assert page.locator(".rank-output .price-point b").all_text_contents()==["+110.34","-124.14"]
        picker.select_option("10")
        assert "You folded." in page.inner_text(".river-price")
        assert "33.33%" in page.inner_text(".river-price")
        assert possible.locator("td").all_inner_texts()==["+2,700","+3,600","-2,700","-1,800"]
        assert "Vs play" not in possible.inner_text()
        assert "Folding here gives -900" in possible.inner_text()
        assert "Folding returns 450 chips" in values.inner_text()
        assert prices.last.get_attribute("aria-current")=="true"
        assert prices.locator("b").all_text_contents()==["+50","-450"]
        page.locator(".hand-list-item select").first.select_option("75")
        assert prices.locator("b").all_text_contents()==["+300","+900"]
        page.locator(".hand-list-item select").first.select_option("25")
        assert "Folding earns" in page.inner_text(".rank-impact p")
        assert "Folding returns" in page.inner_text(".rank-output")
        assert page.locator(".hand-list-item select").evaluate_all("l=>l.map(x=>x.value)")==["25","75"]
        assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
        page.click('[data-replay-move="8"]')
        assert not picker.count() and page.locator("#review .back").count()==2
        page.click('[data-step="return"]')
        page.click('[data-river-price="8"]')
        assert "Calling returns 50 chips" in values.inner_text()
        assert possible.locator("td").all_inner_texts()==["+500","+800","+1,400","-500","-200","+400"]
        assert requests==[dict(hole=["As","Ad"],board=["Ac","Ah","Kc","Qc","4h"])]
        page.keyboard.press("Escape")
        page.click('[data-review="1"]')
        assert not picker.count() and not page.locator('[data-river-price]').count()
        assert not possible.count()
        assert page.locator("#review .back").count()==2
        page.keyboard.press("Escape")
        page.select_option('[data-recent="street"]',"river-repeat")
        assert page.locator("#recent-hands [data-review]").count()==1
        assert "2 decisions" in page.inner_text(".reply-counts")
        for mode,index in (("raise","8"),("fold","10")):
            page.select_option('[data-recent="response"]',mode)
            page.click('[data-review="0"]')
            page.wait_for_selector(".rank-filter[open]")
            assert picker.input_value()==index
            assert picker.evaluate("p=>p===document.activeElement")
            page.keyboard.press("Escape")
        page.select_option('[data-recent="response"]',"call")
        assert not page.locator("#recent-hands [data-review]").count()
        page.click('[data-do="all-hands"]')
        assert page.locator("#recent-hands [data-review]").count()==2
        assert original==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        # The board itself guarantees a split. Never use the private cards of a folded hand.
        page.evaluate("""()=>{
            const key='riverlab.stats.v1',data=JSON.parse(localStorage.getItem(key)),h=data.hands[0];
            h.board=['As','Ks','Qs','Js','Ts'];
            h.hole=['3c','4c'];
            h.villain=['Ac','Ad'];
            h.history.splice(8,3,{street:3,seat:0,token:'fold',add:0});
            h.review=h.review.slice(0,8).concat([{street:3,seat:0,action:'fold',reason:'Test',source:'Test'}]);
            h.profit=-300;h.pot=600;
            localStorage.setItem(key,JSON.stringify(data));
        }""")
        page.reload()
        page.click('[data-review="0"]')
        page.click('.river-counts > summary')
        possible.locator('summary').click()
        assert not picker.count()
        assert possible.locator('tbody th').all_inner_texts()==["Split"]
        assert possible.locator('td').all_inner_texts()==["0","+300"]
        assert "force this result" in possible.inner_text()
        assert requests[-1]==dict(hole=["3c","4c"],board=["As","Ks","Qs","Js","Ts"])
        assert not errors,errors
    finally:
        page.close()


def check_weighted_river(browser,url):
    """A one-percent straight flush is still possible against four aces."""
    page=browser.new_page(viewport={"width":320,"height":720})
    page.set_default_timeout(7000)
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    try:
        page.goto(url+"#progress")
        page.evaluate("""() => {
            const line=[[0,1,'raise:300',250],[0,0,'call',200],[1,0,'check',0],[1,1,'check',0],
                [2,0,'check',0],[2,1,'check',0],[3,0,'bet:200',200],[3,1,'fold',0]];
            const h={time:Date.now(),over:true,street:3,seat:1,hole:['As','Ad'],
                board:['Ac','Ah','Kc','Qc','4h'],pot:600,profit:-300,review:[],
                history:line.map(([street,seat,token,add])=>({street,seat,token,add}))};
            localStorage.setItem('riverlab.stats.v1',JSON.stringify({hands:[h],queue:[]}));
        }""")
        page.reload()
        original=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        page.click('[data-review="0"]')
        page.click('.river-counts > summary')
        page.click('.rank-filter > summary')
        value=page.locator(".rank-output")
        assert "99.90% share" in value.inner_text()
        page.select_option('[aria-label="Straight flush relative weight"]','1')
        assert "99.9990% share" in value.inner_text() and "Losses 0.0010%" in value.inner_text()
        assert "100.00%" not in value.inner_text()
        assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
        page.click('[data-mark="equal"]')
        assert "99.90% share" in value.inner_text()
        impact=page.locator(".rank-impact")
        impact.locator("summary").click()
        assert impact.locator("button").count()==6
        assert "keeps the same result" in impact.inner_text()
        page.click('[data-mark="none"]')
        assert not impact.is_visible()
        first=page.locator('.rank-item').filter(has_text="One pair")
        straight=page.locator('.rank-item').filter(has_text="Straight flush")
        first.locator('input').check()
        first.locator('select').select_option('1')
        assert not impact.is_visible()
        straight.locator('input').check()
        assert "1 of 2 comparisons" in impact.inner_text()
        button=impact.locator("button").first
        assert "Without One pair (525)" in button.inner_text()
        assert "Folding earns 200 chips more" in button.inner_text()
        assert "Calling earns 800 chips more" in impact.locator("button").last.inner_text()
        assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
        button.press("Enter")
        assert not impact.is_visible()
        assert first.locator("input").evaluate("e=>e===document.activeElement && !e.checked")
        assert "Folding returns 200 chips" in value.inner_text()
        first.locator("input").check()
        assert first.locator("select").input_value()=="1"
        assert "Calling returns 640 chips" in value.inner_text()
        assert original==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        assert not errors,errors
    finally:
        page.close()


def check_comparison(page, spot):
    before = page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    with page.expect_response("**/api/river-review") as response:
        page.click(".river-counts summary")
    payload = response.value.request.post_data_json
    assert payload=={"hole":spot["hole"],"board":spot["board"]}
    result = response.value.json()
    page.wait_for_selector('.river-counts[data-state="ready"]')
    assert page.locator(".river-counts .card").count()==5
    counts = [int(x) for x in page.locator(".river-legend b").all_inner_texts()]
    assert counts==[result[k] for k in ("wins","ties","losses")]
    assert sum(counts)==990
    assert f"{100*(counts[0]+counts[1]/2)/990:.2f}%" in page.inner_text(".river-counts")
    assert sum(map(int,page.locator(".river-counts .row b").all_inner_texts()))==counts[2]
    same=next((x for x in result["stronger"] if x["rank"]==result["rank"]),None)
    if same:
        assert sum(map(int,page.locator(".rank-reasons div b").all_inner_texts()))==same["count"]
        assert all(r["label"] in page.inner_text(".rank-reasons") for r in same["reasons"])
    else:
        assert not page.locator(".rank-reasons").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click(".rank-filter summary")
    shown=page.locator(".rank-output")
    if "street" in spot:
        cost=spot["stacks"][spot["seat"]]-spot["stacks"][1-spot["seat"]]
        target=page.locator(".river-lesson .row b").last.inner_text()
        assert target in shown.locator(".solver-share").inner_text()
        assert "Solver share after calling" in shown.inner_text()
    else:
        cost=spot["call"]
        assert not page.locator(".solver-share").count()
    assert f"{100*cost/(cost+spot['pot']):.2f}% to break even" in shown.inner_text()
    assert f"{100*(counts[0]+counts[1]/2)/990:.2f}% share" in shown.inner_text()
    page.click('[data-mark="none"]')
    assert shown.inner_text()=="Select at least one hand type."
    labels=page.locator(".rank-filter label")
    assert labels.count()==len(result["groups"])
    assert labels.evaluate_all("rows=>rows.every(row=>parseFloat(getComputedStyle(row).fontSize)>=12)")
    inputs=page.locator(".rank-filter input")
    for i,group in enumerate(result["groups"]):
        inputs.nth(i).check()
        n=group["wins"]+group["ties"]+group["losses"]
        share=(group["wins"]+group["ties"]/2)/n
        assert f"{n} hand" in shown.inner_text()
        if share==0:
            assert "Folding returns" in shown.inner_text()
        if share==1:
            assert "Calling returns" in shown.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        inputs.nth(i).uncheck()
    page.click('[data-mark="all"]')
    assert "990 hands" in shown.inner_text()
    fields=page.locator(".rank-item select")
    assert fields.count()==len(result["groups"])
    if fields.count()>1:
        equal=shown.inner_text()
        fields.first.select_option("25")
        weights=[25]+[100]*(len(result["groups"])-1)
        wins,ties,losses=[sum(w*g[k] for w,g in zip(weights,result["groups"],strict=True))
                         for k in ("wins","ties","losses")]
        pct=100*(wins+ties/2)/(wins+ties+losses)
        assert f"{pct:.2f}% share" in shown.inner_text()
        assert "With equal weights" in shown.inner_text()
        assert "990 hands" in shown.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        inputs.first.uncheck()
        assert fields.first.is_disabled() and "With equal weights" not in shown.inner_text()
        inputs.first.check()
        assert fields.first.input_value()=="25"
        page.click('[data-mark="equal"]')
        assert shown.inner_text()==equal and fields.first.input_value()=="100"

    from pokerkit import StandardHighHand
    baseline=shown.inner_text()
    page.click(".river-blockers>summary")
    panel=page.locator(".blocker-body")
    toggles=panel.locator("input")
    toggles.first.wait_for(state="visible")
    assert [c.get_attribute("aria-label") for c in toggles.all()]==["Remove "+c for c in spot["hole"]]
    for mask in (3,1,0,2,3):
        for i in (0,1):
            toggles.nth(i).set_checked(bool(mask & (1<<i)))
        removed=[0,46,46,91][mask]
        picker=panel.locator(".blocked-pick select")
        assert picker.is_visible()==bool(mask)
        values=picker.locator("optgroup option").evaluate_all("xs=>xs.map(x=>x.value)")
        held={spot["hole"][i] for i in (0,1) if mask & (1<<i)}
        assert len({tuple(sorted(x.split())) for x in values})==len(values)==removed
        assert all(held.intersection(x.split()) and not set(spot["board"]).intersection(x.split()) for x in values)
        example=panel.locator(".blocked-hand")
        if not mask:
            assert not example.inner_text() and not picker.input_value()
        else:
            pair=" ".join(spot["hole"]) if mask==3 else values[0]
            picker.select_option(pair)
            codes=example.locator(".card").evaluate_all("xs=>xs.map(x=>x.getAttribute('aria-label'))")
            assert codes[:2]==pair.split() and len(codes)==7
            hand=StandardHighHand.from_game("".join(codes[:2]),"".join(spot["board"]))
            assert set(codes[2:])<=set(codes[:2]+spot["board"])
            assert StandardHighHand.from_game("".join(codes[2:]))==hand
            assert hand.entry.label.value in example.inner_text()
        assert panel.locator("tfoot td").all_text_contents()==["1,081",str(removed),f"{1081-removed:,}"]
        if mask==3:
            left=panel.locator("tbody tr").evaluate_all(
                "rows=>Object.fromEntries(rows.map(r=>[r.cells[0].textContent,+r.cells[3].textContent]))")
            assert {k:n for k,n in left.items() if n}=={
                r["rank"]:r["wins"]+r["ties"]+r["losses"] for r in result["groups"]}
        assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth")
    assert shown.inner_text()==baseline
    page.click(".river-blockers>summary")
    page.click(".river-example>summary")
    fields=page.locator(".example-picks select")
    page.wait_for_selector(".example-picks select")
    expected={r+s for r in "23456789TJQKA" for s in "cdhs"}-set(spot["hole"]+spot["board"])
    for picker in fields.all():
        options=picker.locator("optgroup option").evaluate_all("xs=>xs.map(x=>x.value)")
        assert len(options)==45 and set(options)==expected
    shared="".join(spot["board"])
    hero=StandardHighHand.from_game("".join(spot["hole"]),shared)
    group=page.locator(".sample-group select")
    steps=page.locator(".sample-steps")
    assert not steps.is_visible()
    counts_by_label={f"{title} \u00b7 {row['rank']} ({row[key]})":(key,row["rank"],row[key])
                     for key,title in [("wins","You win"),("losses","You lose"),("ties","Split pot")]
                     for row in result["groups"] if row[key]}
    labels=group.locator("optgroup option").all_text_contents()
    assert set(labels)==counts_by_label.keys()
    def verify_pick(label):
        kind,rank,count=counts_by_label[label]
        first,second=fields.first.input_value(),fields.last.input_value()
        assert first in expected and second in expected and first!=second
        other=StandardHighHand.from_game(first+second,shared)
        actual="wins" if hero>other else "losses" if hero<other else "ties"
        assert (actual,other.entry.label.value)==(kind,rank)
        return (first,second)
    for index,label in enumerate(labels):
        group.select_option(str(index))
        pair=verify_pick(label)
        size=counts_by_label[label][2]
        assert steps.locator("span").inner_text()==f"1 of {size}"
        prev=steps.locator('[data-pair-step="-1"]')
        nxt=steps.locator('[data-pair-step="1"]')
        assert prev.is_disabled() and nxt.is_disabled()==(size==1)
        if size>1:
            nxt.click()
            assert steps.locator("span").inner_text()==f"2 of {size}"
            assert verify_pick(label)!=pair
            prev.click()
            assert verify_pick(label)==pair
        assert page.locator(".river-example").evaluate("el=>el.scrollWidth<=el.clientWidth")
    assert shown.inner_text()==baseline
    replacement=next(card for card in sorted(expected) if card not in pair)
    fields.first.select_option(replacement)
    assert not group.input_value() and not steps.is_visible()
    page.click("[data-clear-example]")
    a,b,c=sorted(expected)[:3]
    fields.first.select_option(a)
    assert fields.last.locator(f'option[value="{a}"]:disabled').count()==1
    assert not page.locator(".example-result .card").count()
    for other in (b,c):
        fields.last.select_option(other)
        rival=StandardHighHand.from_game(a+other,shared)
        title="You win." if hero>rival else "Split pot." if hero==rival else "Your opponent wins."
        assert page.inner_text(".example-result strong")==title
        assert fields.first.locator(f'option[value="{other}"]:disabled').count()==1
        assert page.locator(".example-result .card").count()==19
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert page.locator(".river-example").evaluate("el=>el.scrollWidth<=el.clientWidth")
    page.click("[data-list-add]")
    assert page.locator(".hand-list-item").count()==1
    if "street" in spot:
        assert target in page.inner_text(".hand-list-value .solver-share")
    else:
        assert not page.locator(".hand-list-value .solver-share").count()
    page.click("[data-list-clear]")
    page.click("[data-clear-example]")
    assert not page.locator(".example-result .card").count()
    assert fields.first.evaluate("el=>el===document.activeElement")
    assert not page.locator(".example-picks option:disabled").count()
    assert shown.inner_text()==baseline
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def related_practice(page, source_only):
    """Link completed decisions without sending cards, results or the original move."""
    def open_question(button, target):
        before = page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        with page.expect_response("**/api/drill") as response:
            button.click()
        assert response.value.request.post_data_json == {"related": target}
        row = response.value.json()
        page.wait_for_selector('[data-choice="0"]:enabled')
        assert row["street"] == target["street"]
        assert page.input_value('[data-filter="street"]') == str(target["street"])
        assert page.input_value('[data-filter="situation"]') == ("facing" if target["call"] else "free")
        assert page.evaluate("localStorage.getItem('riverlab.stats.v1')") == before
        assert "Only the new drill" in page.inner_text(".related-summary")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not page.locator("dialog[open]").count()
        return row

    page.click('a[href="#pots"]')
    page.click('[data-study="fold"]')
    page.wait_for_selector('[data-related]')
    row = open_question(page.locator('[data-related]'),
        dict(street=3,seat=1,pot=3206,call=100,strength="One pair"))
    assert "33.06 BB" in page.inner_text(".related-summary")
    assert "3.02%" in page.inner_text(".related-summary") and "33.33%" in page.inner_text(".related-summary")
    assert not page.locator(".price-pair").count()
    with page.expect_response("**/api/grade") as grade:
        page.click('[data-choice="1"]')
    assert grade.value.json()["key"] == row["key"]
    assert "related" not in grade.value.request.post_data_json["question"]
    page.click(".price-pair summary")
    initial = page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    assert "Calling returns 7.27 BB" in page.inner_text("#price-before")
    assert "Folding returns" in page.inner_text("#price-after")
    page.focus("#price-share")
    for key,better in (("End","Calling"),("Home","Folding")):
        page.keyboard.press(key)
        for selector in ("#price-before","#price-after"):
            assert page.inner_text(selector).startswith(better)
    assert initial == page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if not source_only:
        assert len(row["alternatives"]) == 1
        open_question(page.locator("#feedback [data-related]"),
                      dict(street=3,seat=1,pot=3206,call=100,strength="One pair"))
        with page.expect_response("**/api/grade") as other:
            page.click('[data-choice="0"]')
        page.wait_for_selector("#feedback")
        assert other.value.request.post_data_json["question"] == row["alternatives"][0]
        assert other.value.json()["key"] != row["key"]
    assert not page.locator("#feedback [data-related]").count()
    page.click('[data-do="drill"]')
    page.wait_for_selector('[data-choice="0"]:enabled')
    assert not page.locator(".related-summary").count()
    page.click('a[href="#pots"]')
    page.click('[data-study="bets"]')
    page.wait_for_selector('[data-study="check"]')
    assert not page.locator("[data-related]").count()
    page.click('[data-study="check"]')
    if source_only:
        assert not page.locator("[data-related]").count()
    else:
        open_question(page.locator('[data-related]'),
            dict(street=3,seat=1,pot=600,call=0,strength="One pair"))

    # A turn card improves this hand. The flop link must still pass High card.
    page.evaluate("""() => {
      const data=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
      const history=[[0,1,'call',50],[0,0,'check',0],[1,0,'check',0],[1,1,'check',0],
        [2,0,'bet:100',100],[2,1,'fold',0]].map(([street,seat,token,add])=>({street,seat,token,add}));
      const review=history.map(({street,seat,token})=>({street,seat,action:token,source:'Replay',reason:'Test'}));
      data.hands.unshift({id:'review-link',time:Date.now(),seat:1,over:true,street:2,profit:-100,
        pot:200,hole:['Ac','Kh'],board:['4h','7d','9c','As'],history,review});
      localStorage.setItem('riverlab.stats.v1',JSON.stringify(data));
    }""")
    page.click('a[href="#progress"]')
    page.click('[data-review="0"]')
    links = page.locator("#review [data-related]")
    assert links.count() == 2
    assert json.loads(links.last.get_attribute("data-related")) == dict(
        street=2,seat=1,pot=300,call=100,strength="One pair")
    open_question(links.first,dict(street=1,seat=1,pot=200,call=0,strength="High card"))


def check_all_in_review(page):
    """Inspect counts from the decision street. A changed turn is a private example."""
    page.evaluate("""() => {
      const key='riverlab.stats.v1';
      const data=JSON.parse(localStorage.getItem(key)||'{"hands":[],"queue":[]}');
      const sample=(street)=>{
        const line=street===0?[[0,1,'allin:20000',19950],[0,0,'call',19900]]:
          [[0,1,'call',50],[0,0,'check',0],...(street===2?[[1,0,'check',0],[1,1,'check',0]]:[]),
            [street,0,'allin:19900',19900],[street,1,'call',19900]];
        const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
        return {over:true,time:Date.now(),id:'allin'+street,history,seat:0,pot:40000,
                profit:20000,street:3,hole:['As','Ad'],villain:['Kd','Kh'],
                board:['Qh','Jh','Th','Ac','Qd']};
      };
      data.hands=[sample(1),sample(2),sample(0),{...sample(1),profit:-20000}];
      localStorage.setItem(key,JSON.stringify(data));
    }""")
    page.click('a[href="#progress"]')
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.select_option('[data-recent="ending"]','early')
    assert "3 of 4 saved hands" in page.inner_text(".recent-total")
    page.click('[data-do="personal-rivers"]')
    question=page.inner_text(".count-rivers").lower()
    assert "1 of 1" in question and "hand a is yours" in question
    assert page.locator(".count-rivers .card").count()==8
    assert not page.locator('.count-rivers [aria-label="Qd"]').count()
    page.fill('.river-answer [name="wins"]',"9")
    page.fill('.river-answer [name="ties"]',"2")
    page.click('.river-answer button')
    assert "Full house (9)" in page.inner_text(".river-result")
    assert "1 of 1 correct" in page.inner_text(".price-summary")
    assert not page.locator(".actual-river").count()
    page.click("#count-next")
    page.select_option('[data-recent="result"]','lost')
    assert not page.locator('[data-do="personal-rivers"]').count()
    page.select_option('[data-recent="result"]','all')
    for index,label in enumerate(("Flop","Turn","Preflop")):
        button=page.locator(f'[data-review="{index}"]')
        assert "All-in" in button.inner_text() and label in button.inner_text()
        button.click()
        assert page.locator('.allin-finish[open]').count()==1
        page.wait_for_selector('.actual-river')
        assert "You won" in page.inner_text('.actual-river')
        assert page.locator(".allin-net .row strong").all_text_contents()==(
            ["-109.09 BB","+200 BB","+309.09 BB"] if index==1 else ["-0.81 BB","+200 BB","+200.81 BB"])
        assert not page.locator(".allin-price").count()
        assert ("After the actual flop" in page.inner_text(".allin-net"))==(index==2)
        assert page.locator('.actual-river .card').get_attribute("aria-label")=="Qd"
        assert page.locator('.allin-finish .finish-line').count()==(1 if index==1 else 2)
        assert ("starts after the flop" in page.inner_text('.allin-finish'))==(index==2)
        page.click(".card-changes summary")
        changes=page.locator(".card-changes")
        values=changes.locator(".row>b")
        cards=changes.locator(".card")
        recorded=values.all_text_contents()
        assert recorded==([] if index==1 else ["-0.81 BB","-108.28 BB"])+[
            "-109.09 BB","+309.09 BB","+200 BB"]
        assert cards.evaluate_all("xs=>xs.map(c=>c.getAttribute('aria-label'))")==(
            ["Qd"] if index==1 else ["Ac","Qd"])
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.click('.possible-rivers summary')
        assert page.locator('.finish-cards .card').count()==44
        assert page.locator('[data-finish="wins"] [aria-label="Qd"]').count()==1
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        for card,outcome in (("Qd","You win."),("Ks","Split pot."),("2d","Your opponent wins.")):
            page.click(f'[data-river="{card}"]')
            assert page.inner_text(".river-pick .best-five strong")==outcome
            assert page.locator(".river-pick .five-pairs .card").count()==10
            assert ("actual river" in page.inner_text(".river-pick summary"))==(card=="Qd")
            assert page.locator(".river-pick summary").evaluate("s=>s===document.activeElement")
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            page.click('.possible-rivers>summary')
            assert page.locator('[data-river][aria-pressed="true"]').count()==1
        if index!=1:
            assert page.locator(".allin-finish option").count()==45
            baseline=page.inner_text(".turn-view .river-legend")
            turns=page.locator(".possible-turns")
            turns.locator("summary").click()
            assert turns.locator("[data-turn]").count()==45
            assert "Higher 32" in turns.inner_text() and "Lower 13" in turns.inner_text()
            assert turns.locator('[aria-pressed="true"]').get_attribute("data-turn")=="Ac"
            assert "+82.63 BB" in turns.locator(".turn-band").first.inner_text()
            assert "-199.19 BB" in turns.locator(".turn-band").last.inner_text()
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            turns.locator('[data-turn="8c"]').press("Enter")
            field=page.locator(".allin-finish select")
            assert field.input_value()=="8c" and field.evaluate("e=>e===document.activeElement")
            assert not turns.evaluate("e=>e.open")
            assert "70.45% share" in page.inner_text(".turn-view")
            assert not page.locator(".actual-river,.allin-net,.river-pick .best-five").count()
            page.select_option('.allin-finish select',"Ah")
            assert turns.locator('[aria-pressed="true"]').get_attribute("data-turn")=="Ah"
            assert not page.locator(".actual-river,.river-pick .best-five,.allin-net").count()
            assert "0.00% share" in page.inner_text(".turn-view")
            assert values.all_text_contents()==["-0.81 BB","-199.19 BB","-200 BB"]
            assert cards.count()==1 and cards.get_attribute("aria-label")=="Ah"
            assert changes.evaluate("c=>c.open")
            page.click('.possible-rivers summary')
            assert page.locator('[data-finish="losses"] .card').count()==44
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            page.click('.restore-turn')
            assert page.input_value('.allin-finish select')=='Ac'
            assert values.all_text_contents()==recorded and changes.evaluate("c=>c.open")
            assert turns.locator('[aria-pressed="true"]').get_attribute("data-turn")=="Ac"
            assert "+200.81 BB" in page.inner_text(".allin-net")
            assert page.inner_text(".turn-view .river-legend")==baseline
            assert page.locator(".actual-river").count()==1
        else:
            assert not page.locator(".allin-finish select,.possible-turns").count()
        page.locator("dialog").evaluate("d=>d.scrollTop=d.scrollHeight")
        close=page.locator('dialog button[aria-label="Close review"]')
        assert close.evaluate("""button=>{
            const r=button.getBoundingClientRect();
            return r.width>=44 && r.height>=44 && document.elementFromPoint(r.x+22,r.y+22)===button;
        }""")
        close.click()
        page.wait_for_selector('dialog[open]',state="detached")
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def check_saved_price_quiz(page):
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    action=page.locator('[data-do="personal-allin-prices"]')
    assert "(2)" in action.inner_text()
    for street,count in [("3",0),("2",1),("1",1),("any",2)]:
        page.select_option('[data-recent="street"]',street)
        assert (f"({count})" in action.inner_text()) if count else not action.count()
    action.click()
    assert page.locator(".quiz-deal .card").count()==7
    assert not page.locator(".count-rivers [aria-label=Ac],.count-rivers [aria-label=Qd]").count()
    # Cancel a pending enumeration and open a new exercise immediately.
    page.evaluate("""() => {
        document.querySelector('.turn-prices [value=call]').click();
        document.querySelector('dialog').close();
        document.querySelector('[data-do=personal-allin-prices]').click();
    }""")
    assert page.locator(".turn-prices").is_visible()
    page.click('.turn-prices [value="call"]')
    page.wait_for_selector(".turn-examples select")
    assert "Correct." in page.inner_text(".river-result")
    assert "19.19 chips more" in page.inner_text(".allin-price")
    assert page.locator(".turn-examples select option").count()==46
    assert page.input_value(".turn-examples select")==""
    menu=page.locator('.turn-examples .possible-turns')
    menu.locator("summary").click()
    assert menu.locator("[data-turn]").count()==45
    assert not menu.locator('[aria-pressed="true"]').count()
    assert "Actual" not in menu.inner_text()
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    menu.locator('[data-turn="Ac"]').click()
    assert page.input_value(".turn-examples select")=="Ac"
    assert menu.locator('[aria-pressed="true"]').get_attribute("data-turn")=="Ac"
    assert "22.73%" in page.inner_text(".turn-outcomes")
    page.click(".possible-rivers summary")
    assert page.locator(".finish-cards button").count()==44
    page.click('[data-river="Qd"]')
    assert "Hand A wins" in page.inner_text(".river-pick strong")
    assert not page.locator(".actual-river").count()
    page.select_option(".turn-examples select","Ah")
    assert "0.00%" in page.inner_text(".turn-outcomes")
    page.select_option(".turn-examples select","")
    assert not menu.locator('[aria-pressed="true"]').count()
    assert not page.locator(".turn-outcomes .card").count()
    assert not page.locator(".river-pick .card").count()
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.click("#count-next")
    assert page.locator(".quiz-deal .card").count()==8
    assert not page.locator(".count-rivers [aria-label=Qd]").count()
    page.click('.turn-prices [value="fold"]')
    assert "2 of 2 correct" in page.inner_text(".price-summary")
    page.click("#count-next")
    assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")


def check_saved_transfers(page):
    page.evaluate("""() => {
      const hand=(seat,check,last)=>{
        const bettor=Number(check);
        const line=[[0,1,'call',50],[0,0,'check',0],[1,0,'check',0],[1,1,'check',0],
          [2,0,'check',0],[2,1,'check',0],...(check?[[3,0,'check',0]]:[]),
          [3,bettor,'bet:200',200],[3,1-bettor,'raise:550',550],[3,bettor,'raise:1500',1300],
          [3,1-bettor,last,last==='call'?950:0]];
        const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
        const hands=[['As','Ad'],['Kh','Kd']];
        return {over:true,time:Date.now(),id:'river'+seat+last,history,seat,
          pot:last==='call'?3200:1300,profit:last==='call'?(seat?-1600:1600):650,
          street:3,hole:hands[seat],villain:hands[1-seat],board:['Ac','7h','9s','4d','Qc']};
      };
      const hands=[hand(0,false,'call'),hand(1,true,'call'),hand(0,false,'fold'),
        {...hand(1,true,'call'),profit:1600}];
      localStorage.setItem('riverlab.stats.v1',JSON.stringify({hands,queue:[]}));
    }""")
    page.reload()
    page.wait_for_selector("#status.online")
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    ledger=page.locator(".seat-ledger")
    active=ledger.locator("[data-transfer]:visible")
    for i in range(4):
        page.click(f'[data-review="{i}"]')
        if i<2:
            page.click(".seat-ledger summary")
            assert ledger.locator("option").count()==6+i
            assert active.get_attribute("data-transfer")=="raise2-call"
            assert active.locator("tbody tr:last-child td").all_text_contents()==["21,600","18,400"]
            assert "Original play" in active.inner_text()
            page.select_option(".seat-ledger select","raise2-fold")
            assert active.locator("tbody tr:nth-child(3) td").all_text_contents()==(
                ["950","0"] if i==0 else ["0","950"])
            assert "Matched pot 13 BB" in active.inner_text()
            assert active.locator("tfoot td").all_text_contents()==(
                ["-950","+950"] if i==0 else ["-2,250","+2,250"])
            ledger.locator("[data-river-line]").click()
            assert active.locator("tfoot td").all_text_contents()==["0","0"]
            assert active.get_attribute("data-transfer")=="raise2-call"
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            if i==1:
                page.select_option(".seat-ledger select","check")
                assert active.locator("tbody tr:last-child td").all_text_contents()==["20,100","19,900"]
        else:
            assert not ledger.count()
        page.keyboard.press("Escape")
        page.wait_for_selector("dialog[open]",state="detached")
    assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")


def check_call_audit(page):
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    outer=page.locator(".final-calls>summary")
    panel=page.locator(".allin-audit")
    trigger=panel.locator("summary")
    assert not panel.locator("[role=status]").inner_text()
    outer.click()
    assert "(2)" in trigger.inner_text()
    trigger.click()
    panel.locator("[data-finish-review='1']").wait_for()
    assert panel.locator(".row b").all_text_contents()==["+402 BB","-107.9 BB","+509.9 BB"]
    assert "1 of 2" in panel.inner_text()
    for index,average in enumerate(("+0.19 BB","-108.09 BB")):
        link=panel.locator(f"[data-finish-review='{index}']")
        assert average in link.inner_text() and "+201 BB" in link.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        link.click()
        page.wait_for_selector(".allin-finish[open] .allin-price")
        assert ("Your flop call" in page.inner_text(".allin-price"))==(index==0)
        page.keyboard.press("Escape")
        page.wait_for_selector("dialog[open]",state="detached")
    street=page.locator('[data-recent="street"]')
    street.select_option("3")
    assert not panel.count()
    street.select_option("1")
    outer.click()
    # Change the filter before the first asynchronous count can finish.
    page.evaluate("""() => {
        document.querySelector('.allin-audit summary').click();
        const field=document.querySelector('[data-recent=street]');
        field.value='2';
        field.dispatchEvent(new Event('change',{bubbles:true}));
    }""")
    outer.click()
    trigger.click()
    panel.locator("[data-finish-review='1']").wait_for()
    assert panel.locator(".row b").all_text_contents()==["+201 BB","-108.09 BB","+309.09 BB"]
    assert panel.locator("[data-finish-review]").count()==1
    street.select_option("any")
    assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")


def check_all_in_call_price(page):
    page.evaluate("""() => {
      const hands=[1,2].map(street=>{
        const line=[[0,1,'call',50],[0,0,'check',0],...(street===2?[[1,0,'check',0],[1,1,'check',0]]:[]),
          [street,0,'allin:19900',19900],[street,1,'call',19900]];
        const history=line.map(([street,seat,token,add])=>({street,seat,token,add}));
        return {over:true,time:Date.now(),id:'price'+street,history,seat:1,pot:40000,
                profit:20000,street:3,hole:['As','Ad'],villain:['Kd','Kh'],
                board:['Qh','Jh','Th','Ac','Qd']};
      });
      localStorage.setItem('riverlab.stats.v1',JSON.stringify({hands,queue:[]}));
    }""")
    page.reload()
    page.wait_for_selector("#status.online")
    page.select_option('[data-recent="ending"]','early')
    check_call_audit(page)
    check_saved_price_quiz(page)
    for i,share,gap in [(0,"49.80%","Calling averaged 19.19 chips more."),
                        (1,"22.73%","Folding averaged 10,809.09 chips more.")]:
        page.click(f'[data-review="{i}"]')
        panel=page.locator(".allin-price")
        panel.wait_for()
        text=panel.inner_text()
        assert share in text and gap in text and "49.75%" in text, text
        assert "You won" in page.inner_text(".actual-river")
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if not i:
            page.select_option('.allin-finish select',"Ah")
            assert not panel.count()
            page.click('.restore-turn')
            assert panel.inner_text()==text
        page.keyboard.press("Escape")
        page.wait_for_selector('dialog[open]',state="detached")


def from_big_pots(page):
    page.click('a[href="#pots"]')
    page.wait_for_selector('[data-study="fold"]')
    assert not page.locator(".river-counts").count()
    page.click('[data-study="fold"]')
    check_comparison(page, page.request.get(page.url.split("#")[0]+"pots.json").json()["items"][0])
    with page.expect_response("**/api/drill") as response:
        page.click('[data-do="river-drills"]')
    spot = response.value.json()
    assert spot["street"] == 3 and "Call" in spot["actions"]
    page.wait_for_selector('[data-choice="1"]:enabled')
    assert page.input_value('[data-filter="situation"]') == "facing"
    assert page.input_value('[data-filter="street"]') == "3"
    assert not page.locator(".river-lesson").count()
    assert not page.locator(".river-counts").count()
    page.click(f'[data-choice="{spot["actions"].index("Call")}"]')
    page.wait_for_selector(".river-lesson")
    check_comparison(page, spot)
    seat = spot["seat"]
    price = spot["stacks"][seat]-spot["stacks"][1-seat]
    assert f"{100*price/(spot['pot']+price):.2f}%" in page.inner_text(".river-lesson")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if spot["choices"]["situation"].get("free"):
        with page.expect_response("**/api/drill") as response:
            page.select_option('[data-filter="situation"]', "free")
        assert "Check" in response.value.json()["actions"]
    page.click('[data-do="clear-drills"]')
    page.wait_for_selector('[data-choice="0"]:enabled')
    assert page.locator("[data-filter]").evaluate_all("fields=>fields.every(f=>!f.value)")
    assert not page.locator('[data-do="clear-drills"]').count()


def practice_sizes(page,source_only):
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    menu=page.locator('[data-filter="minimum"]')
    # Return a valid but smaller drill once. Its cards and result must not appear.
    small=page.request.post(page.url.split("#")[0]+"api/drill",data={
        "filters":{"street":"1","pot_type":"srp200_lab","situation":"free"},"previous":""}).json()
    assert 40000-2*min(small["stacks"])<2000
    page.route("**/api/drill",lambda route:route.fulfill(json=small),times=1)
    menu.select_option("20")
    page.wait_for_selector('[data-do="retry"]')
    assert "different drill" in page.inner_text("#error")
    assert not page.locator("[data-choice]").count()
    assert not page.locator(".practice-pot").count()
    for value in ("20","10","50"):
        choice=menu.locator(f'option[value="{value}"]')
        if source_only and value=="50":
            assert choice.evaluate("el=>el.disabled")
            continue
        with page.expect_response("**/api/drill") as response:
            if value=="20":
                page.click('[data-do="retry"]')
            else:
                menu.select_option(value)
        h=response.value.json()
        page.wait_for_selector(".practice-pot")
        assert h["pool"]==h["choices"]["minimum"][value]
        assert h["pool"]==({"20":1,"10":2} if source_only else {"10":136,"20":48,"50":16})[value]
        assert page.input_value('[data-filter="minimum"]')==value
        total=40000-2*min(h["stacks"])
        assert total>=100*int(value)
        text=page.inner_text(".practice-pot")
        assert ("After calling" if "Call" in h["actions"] else "After checking") in text
        assert f"{total:,.3f}".rstrip("0").rstrip(".")+" chips" in text
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click('[data-do="clear-drills"]')
    page.wait_for_selector('[data-choice="0"]:enabled')
    assert menu.input_value()=="" and not page.locator(".practice-pot").count()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def pot_progress(page):
    state="JSON.parse(localStorage.getItem('riverlab.stats.v1'))"
    before=page.evaluate(state)
    page.click('a[href="#progress"]')
    page.click(".pot-score summary")
    with page.expect_response("**/api/drill") as event:
        page.click('[data-do="large-drills"]')
    h=event.value.json()
    assert event.value.request.post_data_json["filters"]["minimum"]=="20"
    assert 40000-2*min(h["stacks"])>=2000
    page.wait_for_selector(".practice-pot")
    with page.expect_response("**/api/grade") as event:
        page.click('[data-choice="0"]')
    grade=event.value.json()
    page.wait_for_selector("#feedback")
    after=page.evaluate(state)
    assert after["attempts"]==before["attempts"]+1
    for key in ("n","correct","gap"):
        assert after["practicePots"]["under20"][key]==before["practicePots"]["under20"][key]
        change={"n":1,"correct":int(not grade["revisit"]),"gap":grade["gap_bb"]}[key]
        assert after["practicePots"]["atLeast20"][key]==before["practicePots"]["atLeast20"][key]+change
    page.click('a[href="#progress"]')
    page.reload()
    page.click(".pot-score summary")
    for key in ("under20","atLeast20"):
        row=after["practicePots"][key]
        expected=f'{row["correct"]} of {row["n"]} accepted' if row["n"] else "No attempts yet"
        assert expected in page.inner_text(f'[data-pot-score="{key}"]')
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    with page.expect_download() as export:
        page.click('[data-do="practice-report"]')
    report=json.loads(export.value.path().read_text(encoding="utf8"))
    assert report["practicePots"]==after["practicePots"]
    assert sum(report["practicePots"][key]["n"] for key in ("under20","atLeast20"))==report["attempts"]


def board_examples(page):
    from pokerkit import StandardHighHand

    def cards(selector):
        return page.locator(selector+" .card").evaluate_all("xs=>xs.map(x=>x.getAttribute('aria-label'))")

    saved="localStorage.getItem('riverlab.stats.v1')"
    before=page.evaluate(saved)
    drill=cards(".arena")
    page.click('[data-do="examples"]')
    seen=set()
    ties=0
    labels=set()
    for _ in range(12):
        board=cards(".quiz-board")
        pair=cards(".quiz-pairs")
        assert len(set(board+pair))==9
        assert not page.locator(".board-quiz .best-five").count()
        seen.add(frozenset(board+pair))
        a,b=[StandardHighHand.from_game("".join(cards_), "".join(board)) for cards_ in (pair[:2],pair[2:])]
        labels.update([a.entry.label.value,b.entry.label.value])
        ties+=int(a==b)
        page.click(f'[data-win="{(a>b)-(a<b)}"]')
        assert "Correct." in page.inner_text(".board-quiz")
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if len(seen)==12:
            assert "12 of 12 correct" in page.inner_text(".price-summary")
        page.click("#quiz-next")
    assert len(seen)==12 and ties==2 and len(labels)==9,(len(seen),ties,labels)
    assert not page.locator("dialog").is_visible()
    assert cards(".arena")==drill and drill
    assert page.evaluate(saved)==before
    assert page.locator('[data-choice="0"]').is_enabled()


@lru_cache(maxsize=16)
def exact_flop_counts(pairs,board):
    from itertools import combinations
    from pokerkit import StandardHighHand
    deck={r+s for r in "23456789TJQKA" for s in "cdhs"}
    assert len(set(pairs+board))==7
    wins=ties=0
    for turn,river in combinations(deck-set(pairs+board),2):
        shared="".join(board)+turn+river
        x,y=(StandardHighHand.from_game("".join(pair),shared) for pair in (pairs[:2],pairs[2:]))
        wins+=x>y
        ties+=x==y
    return wins,ties


def check_flop_prices(page):
    import re
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    def codes(selector):
        return tuple(page.locator(selector+" .card").evaluate_all("els=>els.map(c=>c.getAttribute('aria-label'))"))
    drill=codes(".arena")
    page.click('[data-do="flop-prices"]')
    examples=[]
    assert "flop" in page.inner_text("#review-title")
    for i in range(11):
        form=page.locator(".turn-prices")
        assert form.locator("button").first.evaluate("el=>el===document.activeElement")
        assert not page.locator(".possible-turns,.finish-line,.flop-note,.allin-price").count()
        pairs,board=codes(".quiz-pairs"),codes(".quiz-board")
        assert len(board)==3 and len(pairs)==4
        call,pot=map(int,re.findall(r"[0-9]+",page.inner_text(".count-rivers h3").replace(",","")))
        assert 0<call<=19900 and call+pot==40000
        wins,ties=exact_flop_counts(pairs,board)
        margin=(2*wins+ties)*20000-call*990
        answer="call" if margin>0 else "fold" if margin<0 else "equal"
        examples.append((pairs,board,call,answer))
        picked="fold" if i==8 else answer
        form.locator(f'[value="{picked}"]').click()
        page.wait_for_selector(".flop-note")
        assert page.inner_text(".river-result strong")==("Incorrect." if i==8 else "Correct.")
        assert "990 finishes" in page.inner_text(".allin-price")
        assert ("broke even" in page.inner_text(".allin-price"))==(answer=="equal")
        assert page.locator(".finish-line .river-legend b").all_text_contents()==[
            str(wins),str(ties),str(990-wins-ties)]
        assert page.locator(".possible-turns [data-turn]").count()==45
        assert not page.locator('.possible-turns [aria-pressed="true"]').count()
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if i in (0,4,6,8):
            panel=page.locator(".test-cost")
            panel.locator("summary").click()
            panel.locator(".cost-result b").first.wait_for()
            slider=panel.locator("input")
            assert slider.input_value()==str(call)
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
            if i==0:
                panel.locator('[data-test-cost="13696"]').click()
                assert "Call earns 0.97 chips more" in panel.inner_text()
                slider.press("ArrowRight")
                assert slider.input_value()=="13697"
                assert "Fold earns 0.03 chips more" in panel.inner_text()
                assert "34.2425%" in panel.inner_text()
                assert panel.locator('[data-test-cost="13697"]').get_attribute("aria-pressed")=="true"
                panel.locator('[data-test-cost="12000"]').click()
                assert slider.input_value()==str(call)
            elif i==4:
                assert "No tested call makes a profit." in panel.inner_text()
                assert "Highest profitable" not in panel.inner_text()
            elif i==6:
                assert "No tested call loses chips." in panel.inner_text()
                assert "Lowest losing" not in panel.inner_text()
            else:
                assert "Both actions pay the same." in panel.inner_text()
                slider.press("ArrowLeft")
                assert "Call earns 1 chip more" in panel.inner_text()
                panel.locator('[data-test-cost="2001"]').click()
                assert "Fold earns 1 chip more" in panel.inner_text()
            assert page.inner_text(".river-result strong")==("Incorrect." if i==8 else "Correct.")
        if i==0:
            page.click(".possible-turns summary")
            page.click('[data-turn="5h"]')
            assert "Hand A on this turn" in page.inner_text(".turn-outcomes")
            assert page.locator(".possible-rivers [data-river]").count()==44
        if i==9:
            assert "9 of 10 correct" in page.inner_text(".price-summary")
            page.click("#count-retry")
        else:
            if i==10:
                assert "1 of 1 correct" in page.inner_text(".price-summary")
            page.click("#count-next")
    assert len(set(examples))==10 and examples[0][:2]==examples[9][:2]
    assert examples[0][-1]=="call" and examples[9][-1]=="fold"
    assert examples[8]==examples[10] and examples[8][-1]=="equal"
    assert not page.locator("dialog[open]").count()
    assert codes(".arena")==drill and page.locator('[data-choice="0"]').is_enabled()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def check_turn_prices(page):
    import re
    from pokerkit import StandardHighHand
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    def codes(selector):
        return page.locator(selector+" .card").evaluate_all("els=>els.map(c=>c.getAttribute('aria-label'))")
    drill=codes(".arena")
    page.click('[data-do="turn-prices"]')
    answers=[]
    for i in range(11):
        form=page.locator(".turn-prices")
        assert form.locator("button").first.evaluate("el=>el===document.activeElement")
        if i==0:
            boxes=form.locator("button").evaluate_all("els=>els.map(el=>el.getBoundingClientRect().toJSON())")
            assert all(b["width"]>=44 and b["height"]>=44 for b in boxes)
            assert boxes[0]["x"]<boxes[1]["x"]<boxes[2]["x"]
            page.keyboard.press("Tab")
            assert form.locator('button[value=fold]').evaluate("el=>el===document.activeElement")
        assert not page.locator(".allin-price,.possible-rivers,.finish-line").count()
        board,pairs=codes(".quiz-board"),codes(".quiz-pairs")
        assert len(board)==len(pairs)==4
        title=page.inner_text(".count-rivers h3")
        call,pot=map(int,re.findall(r"[0-9]+",title.replace(",","")))
        assert 0<call<20000 and call+pot==40000
        margin=0
        for card in {r+s for r in "23456789TJQKA" for s in "cdhs"}-set(board+pairs):
            left,right=(StandardHighHand.from_game("".join(h),"".join(board)+card)
                        for h in (pairs[:2],pairs[2:]))
            margin+=pot if left>right else (pot-call)//2 if left==right else -call
        answer="call" if margin>0 else "fold" if margin<0 else "equal"
        answers.append(answer)
        miss=i==8
        choice="fold" if miss else answer
        form.locator(f'[value="{choice}"]').click()
        assert page.inner_text(".river-result strong")==("Incorrect." if miss else "Correct.")
        assert page.locator(".river-result strong").first.get_attribute("class")==("loss" if miss else "gain")
        text=page.inner_text(".allin-price")
        assert f"{call/400:.2f}%" in text and "44 finishes" in text, text
        assert ("broke even" in text)==(not margin)
        if i==8:
            page.click(".allin-price summary")
            assert "(11 wins + 0 splits / 2) / 44 = 25.00%" in page.inner_text(".allin-price")
            page.click(".test-cost summary")
            page.wait_for_selector(".cost-result b")
            assert "Both actions pay the same." in page.inner_text(".test-cost")
            page.click('[data-test-cost="9999"]')
            assert "Call earns 1 chip more" in page.inner_text(".test-cost")
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if i==0:
            page.click(".possible-rivers summary")
            page.click('[data-river="5h"]')
            assert page.inner_text(".river-pick strong")=="Hand A wins."
        if i==9:
            assert "9 of 10 correct" in page.inner_text(".price-summary")
            page.click("#count-retry")
        else:
            if i==10:
                assert "1 of 1 correct" in page.inner_text(".price-summary")
            page.click("#count-next")
    assert answers[0]=="call" and answers[9]=="fold" and answers[8]==answers[-1]=="equal"
    assert not page.locator("dialog[open]").count()
    assert drill==codes(".arena") and page.locator('[data-choice="0"]').is_enabled()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def count_winning_rivers(page):
    from pokerkit import StandardHighHand

    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    def visible(selector):
        return page.locator(selector+" .card").evaluate_all("els=>els.map(c=>c.getAttribute('aria-label'))")
    drill=visible(".arena")
    page.click('[data-do="rivers"]')
    wins=page.locator('.river-answer [name="wins"]')
    ties=page.locator('.river-answer [name="ties"]')
    for a,b in (("45","0"),("30","15"),("-1","0"),("2.5","0"),("","")):
        wins.fill(a)
        ties.fill(b)
        assert page.locator(".river-answer").evaluate("f=>!f.checkValidity()")
        assert not page.locator(".river-result .card").count()
    seen=set()
    for index in range(9):
        board,pairs=visible(".quiz-board"),visible(".quiz-pairs")
        assert len(board)==len(pairs)==4 and len(set(board+pairs))==8
        assert not page.locator(".possible-rivers,.finish-line").count()
        assert (tuple(board+pairs) in seen)==(index==8)
        seen.add(tuple(board+pairs))
        outcomes={"wins":set(),"ties":set(),"losses":set()}
        for card in {r+s for r in "23456789TJQKA" for s in "cdhs"}-set(board+pairs):
            shared="".join(board)+card
            left,right=(StandardHighHand.from_game("".join(pair),shared) for pair in (pairs[:2],pairs[2:]))
            outcomes["wins" if left>right else "ties" if left==right else "losses"].add(card)
        miss=index==1
        wins.fill(str(len(outcomes["wins"])-int(miss)))
        ties.fill(str(len(outcomes["ties"])))
        page.click(".river-answer button")
        assert page.inner_text(".river-result strong")==("Incorrect." if miss else "Correct.")
        page.click(".possible-rivers summary")
        for key,cards in outcomes.items():
            assert set(visible(f'[data-finish="{key}"]'))==cards
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        if index==0:
            page.click('[data-river="5h"]')
            assert page.inner_text(".river-pick strong")=="Hand A wins."
            assert page.locator(".river-pick .five-pairs .card").count()==10
        if index==7:
            assert "7 of 8 correct" in page.inner_text(".price-summary")
            page.click("#count-retry")
        else:
            if index==8:
                assert "1 of 1 correct" in page.inner_text(".price-summary")
                assert not page.locator("#count-retry").count()
            page.click("#count-next")
    assert not page.locator("dialog[open]").count()
    assert drill==visible(".arena") and page.locator('[data-choice="0"]').is_enabled()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--exe", help="Dated Windows build in dist")
    mode.add_argument("--source-only",action="store_true",help="Use an isolated copy without local models")
    args=parser.parse_args()
    with test_server(args.exe,source_only=args.source_only) as (url, name):
        with sync_playwright() as pw:
            browser = launch_browser(pw)
            for width in (1280, 320):
                page = browser.new_page(viewport={"width": width, "height": 780})
                page.set_default_timeout(6000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                play_and_review(page, url)
                assert page.inner_text("#app-copy") == name
                if args.source_only:
                    assert page.inner_text("#status") == "Local engine"
                ranges_and_practice(page)
                from_big_pots(page)
                practice_sizes(page,args.source_only)
                board_examples(page)
                count_winning_rivers(page)
                check_turn_prices(page)
                check_flop_prices(page)
                pot_progress(page)
                assert not errors, errors
                page.close()
                page=browser.new_page(viewport={"width":width, "height":780})
                page.set_default_timeout(6000)
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.goto(url+"#progress")
                page.wait_for_selector("#status.online")
                related_practice(page,args.source_only)
                check_all_in_review(page)
                check_all_in_call_price(page)
                check_saved_transfers(page)
                assert not errors, errors
                page.close()
            check_next_cards(browser,url)
            check_weighted_river(browser,url)
            check_river_prices(browser,url)
            check_paired_progress(browser,url)
            check_paired_wagers(browser,url)
            check_saved_preflop(browser,url)
            check_preflop_recall(browser,url)
            check_invalid_size_navigation(browser,url)
            check_pending_navigation(browser,url)
            check_missing_deal(browser,url)
            check_play_sequence(browser,url)
            check_resume(browser,url)
            check_inconsistent_table(browser,url)
            check_conflicting_tabs(browser,url)
            simultaneous_hands(browser, url)
            browser.close()
    print("Local play, review, ranges, practice and simultaneous hand saves passed")


if __name__ == "__main__":
    main()

