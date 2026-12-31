"""Run against a short-lived loopback server with a clean, headless browser."""
from pathlib import Path
import argparse
from local_test_server import test_server
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright
from riverlab_browser import launch_browser

root=Path(__file__).resolve().parents[1]

def check_all_replays(page, url):
    """Check the complete bank without simulated mouse delays or new matches."""
    page.goto(url+"#pots")
    page.wait_for_selector(".pot-felt")
    cases = page.request.get(url+"pots.json").json()["items"]
    assert len(cases) == 64
    visited = page.evaluate("""hands => {
      const node = sel => document.querySelector(sel);
      const click = sel => {
        const button = node(sel);
        if (!button || button.disabled) throw Error('Unavailable '+sel);
        button.click();
      };
      const labels = sel => Array.from(document.querySelectorAll(sel+' .card'),el=>el.getAttribute('aria-label'));
      const equal = (actual, expected, which) => {
        if (JSON.stringify(actual)!==JSON.stringify(expected))
          throw Error(which+' expected '+expected+' got '+actual);
      };
      const bb = chips => (chips/100).toLocaleString('en-US')+' BB';
      let count=0;
      for (const [i,h] of hands.entries()) {
        equal(node('.pot-trail').textContent.includes(h.key),true,'Deal '+i);
        equal(labels('.pot-felt').slice(0,2),['Hidden card','Hidden card'],'Before answer');
        equal(!!node('.best-five,.seat-ledger'),false,'No early comparison');
        click('[data-study=replay]');
        for (let j=0;j<=h.line.length;j++) {
          const last = j===h.line.length;
          const [street,actor] = last ? [3,h.seat] : h.line[j];
          const loc = 'Hand '+i+' frame '+j;
          const dialog = node('dialog');
          equal(dialog.open,true,loc);
          equal(dialog.scrollWidth<=dialog.clientWidth,true,loc+' horizontal fit');
          equal(labels('.replay-seat:first-child'),['Hidden card','Hidden card'],loc);
          equal(labels('.replay-seat:last-child'),h.hole,loc);
          equal(labels('.replay-board'),h.board.slice(0,[0,3,4,5][street]),loc);
          equal(node('.replay-seat:last-child').classList.contains('acting'),actor===h.seat,loc);
          if (last) {
            equal(node('.replay-board>b').textContent.endsWith(' '+bb(h.pot)),true,loc+' pot');
            equal(node('.replay-status').textContent.includes(bb(h.call)+' to call'),true,loc+' call');
          }
          count++;
          click('[data-nav=next]');
        }
        equal(node('dialog').open,false,'Return to question');
        equal(!!node('.pot-answer'),false,'No automatic answer');
        const move = i%2?'fold':'call';
        click('[data-study='+move+']');
        equal(labels('.pot-felt').slice(0,2),h.rival,'After answer');
        click('.best-five summary');
        equal(labels('.best-five').length,10,'Five cards each');
        equal(node('.best-five summary').textContent.includes('if you call'),true,'Call alternative');
        const verdict=h.outcomes.call>0?'You win.':h.outcomes.call<0?'Your opponent wins.':'Split pot.';
        equal(node('.best-five strong').textContent,verdict,'Cards if called');
        equal(!!node('.deciding'),h.ours===h.theirs && h.outcomes.call!==0,'Tie breaker');
        const chips=h.outcomes[move];
        equal(node('.pot-answer h2 strong').textContent,(chips>0?'+':'')+bb(chips),'Net return');
        click('.seat-ledger summary');
        const ledger=node('.seat-ledger [data-transfer]:not([hidden])');
        equal(ledger.querySelectorAll('tbody tr:last-child td')[h.seat].textContent,
              (20000+chips).toLocaleString('en-US'),'Selected final stack');
        equal(ledger.textContent.includes('Original play'),h.move===move,'Recorded choice');
        const checkOption=node('.seat-ledger option[value=check]');
        equal(!!checkOption,h.line.find(r=>r[0]===3)[2]==='check','Only a closing check');
        click('[data-study=next]');
      }
      equal(node('.pot-trail').textContent.includes(hands[0].key),true,'Wrap to first hand');
      return count;
    }""",cases)
    assert visited == sum(len(h["line"])+1 for h in cases)
    print(f"All {len(cases)} hands and {visited} public frames passed",flush=True)


def check_repeated_deals(page,url):
    hands=page.request.get(url+"pots.json").json()["items"]
    assert "64 betting lines use 60 deals" in page.inner_text(".deal-count")
    page.select_option("#pot-repeats","once")
    for opponent, total in (("",60),("wiz",31),("cfr",32)):
        page.select_option("#pot-rival",opponent)
        expected={}
        for h in hands:
            if not opponent or h["opponent"]==opponent:
                expected.setdefault(h["key"],h)
        assert len(expected)==total
        assert f"Hand 1 of {total}" in page.inner_text(".heading")
        page.evaluate("""items=>{
          const get=s=>document.querySelector(s);
          for(const h of items) {
            if (!get('.pot-trail').textContent.includes(h.key) ||
                !get('.pot-felt small').textContent.includes(h.opponent==='wiz'?'WizGTO':'CFR-NLHE') ||
                !get('.pot-own .card').getAttribute('aria-label').includes(h.hole[0]) ||
                document.querySelectorAll('.pot-felt .back').length!==2) throw Error('Wrong deal '+h.key);
            get('[data-study=skip]').click();
          }
        }""",list(expected.values()))
    page.select_option("#pot-rival","wiz")
    page.select_option("#pot-repeats","")
    seen=set()
    for h in hands:
        if h["opponent"]!="wiz":
            continue
        if h["key"]=="2930000003:232":
            page.click('[data-study="call"]')
            with page.expect_download() as saved:
                page.click('[data-study="export"]')
            assert saved.value.path().read_text()==h["phh"]
            seen.add(saved.value.suggested_filename)
        page.evaluate("document.querySelector('[data-study=skip]').click()")
    assert seen=={"Riverlab-wiz-2930000003-232-BB.phh","Riverlab-wiz-2930000003-232-SB.phh"}
    page.select_option("#pot-rival","")
    print("Distinct deals and both seat exports passed",flush=True)


def check_river_list(page):
    saved=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.click(".river-counts summary")
    page.click(".river-example>summary")
    group=page.locator(".sample-group select")
    add=page.locator("[data-list-add]")
    entries=page.locator(".hand-list-item")
    total=page.locator(".hand-list-value")
    picks=page.locator(".example-picks select")
    assert add.is_disabled()
    group.select_option("0")
    first,second=picks.first.input_value(),picks.last.input_value()
    add.click()
    assert add.is_disabled() and entries.count()==1
    assert "Folding returns 100 chips" in total.inner_text()
    sense=page.locator(".list-sensitivity")
    sense.locator("summary").click()
    assert "Add 1 hand you beat" in sense.inner_text() and "Calling would" in sense.inner_text()
    sense.locator("button").click()
    assert page.inner_text(".example-result strong")=="You win."
    assert entries.count()==1 and add.is_enabled()
    assert add.evaluate("b=>b===document.activeElement")
    page.click("[data-clear-example]")
    picks.first.select_option(second)
    picks.last.select_option(first)
    assert add.is_disabled() and entries.count()==1
    group.select_option(index=group.locator("option").count()-1)
    add.click()
    assert "50.00% share" in total.inner_text() and entries.count()==2
    assert "Calling returns 1,553 chips" in total.inner_text()
    assert "Add 32 hands that beat you" in sense.inner_text()
    ident=group.input_value()
    entries.first.locator("select").select_option("25")
    assert group.input_value()==ident and add.is_disabled()
    assert "20.00% share" in total.inner_text() and "561.2 chips" in total.inner_text()
    assert "With equal weights" in total.inner_text()
    assert "Add 8 hands that beat you" in sense.inner_text()
    assert "Folding would" in sense.inner_text()
    assert page.locator(".hand-list").evaluate("e=>e.scrollWidth<=e.clientWidth")
    entries.first.locator("button").click()
    assert add.is_enabled() and "Folding returns 100 chips" in total.inner_text()
    add.click()
    page.click("[data-list-clear]")
    assert not entries.count() and add.is_enabled() and not total.is_visible()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==saved
    page.click(".river-counts summary")


def check_value_example(page):
    saved=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.click('[data-study="bets"]')
    page.click('.value-example summary')
    def rate(key):
        return page.locator(f'[data-rate="{key}"]')
    assert rate("vsRaise").is_disabled()
    assert "Betting earns 0.257 BB" in page.inner_text(".value-headline")
    def threshold():
        return page.inner_text("[data-call-target]")
    assert page.inner_text("[data-call-rate]")=="65%"
    assert "50.00%" in threshold()
    page.click('[data-case="risk"]')
    assert "Checking earns 0.576 BB" in page.inner_text(".value-headline")
    assert page.locator(".value-result .row b").all_text_contents()==[
        "+3.93 BB","+3.354 BB","-0.576 BB","0 BB","+0.198 BB","-0.774 BB"]
    assert "69.55%" in threshold()
    rate("vsCall").fill("69")
    assert "Checking earns" in page.inner_text(".value-headline")
    rate("vsCall").fill("70")
    assert "Betting earns" in page.inner_text(".value-headline")
    assert "69.55%" in threshold()
    rate("raise").fill("60")
    assert "even if you win every call" in threshold()
    assert rate("vsRaise").is_enabled()
    rate("raise").press("End")
    assert rate("fold").input_value()=="0" and page.inner_text("[data-call-rate]")=="0%"
    assert rate("vsCall").is_disabled() and rate("vsFold").is_disabled()
    assert "no calls" in threshold()
    assert not page.locator(".value-presets [aria-pressed=true]").count()
    rate("fold").press("End")
    assert rate("raise").input_value()=="0"
    assert "Same average return" in page.inner_text(".value-headline")
    rate("vsFold").press("Home")
    assert "Betting earns 6 BB" in page.inner_text(".value-headline")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click('[data-case="bluff"]')
    assert "even if you lose every call" in threshold()
    assert "Betting earns 0.024 BB" in page.inner_text(".value-headline")
    assert page.locator(".pot-felt .back").count()==2
    assert not page.locator(".pot-answer,[data-study=export],.best-five").count()
    page.click('[data-study="calls"]')
    assert not page.locator(".value-example").count()
    page.click('[data-study="bets"]')
    assert page.locator(".value-example[open]").count()==1
    assert rate("fold").input_value()=="40"
    page.click('[data-study="check"]')
    assert "Betting earns 0.024 BB" in page.inner_text(".value-headline")
    page.click('[data-study="next"]')
    assert not page.locator(".value-example[open]").count()
    assert rate("fold").input_value()=="35" and rate("vsCall").input_value()=="55"
    page.select_option("#bet-band","raised")
    assert not page.locator(".value-example").count()
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==saved


def check_betting(page,url):
    page.click('[data-study="bets"]')
    page.wait_for_selector("#bet-band")
    assert "Hand 1 of 125" in page.inner_text(".heading")
    for value,count in (("small",107),("large",18),("",125)):
        page.select_option("#bet-band",value)
        assert f"Hand 1 of {count}" in page.inner_text(".heading")
    page.click('[data-study="replay"]')
    page.click('[data-nav="end"]')
    assert "Can check" in page.inner_text(".replay-status")
    assert page.locator("dialog .back").count()==2
    page.click('[data-nav="next"]')
    cases=page.request.get(url+"checkbacks.json").json()["items"]
    assert len(cases)==125
    page.evaluate("""items=>{
      const first=sel=>document.querySelector(sel);
      const act=name=>first('[data-study="'+name+'"]').click();
      const bb=c=>(c>0?'+':'')+(c/100).toLocaleString('en-US')+' BB';
      const check=(ok,msg)=>{if (!ok) throw Error(msg);};
      for (const move of ['bet','check']) {
        for (const h of items) {
          check(first('.pot-trail').textContent.includes(h.key),h.key);
          check(document.querySelectorAll('.pot-felt .back').length===2,'Hidden cards');
          check(!first('.pot-answer') && !first('[data-study=export]') && !first('.transfer-note'),'Early answer');
          check(!first('.pot-hint') && !first('[data-study=call]') && !first('.river-lines'),'Wrong exercise');
          act('hint');
          const rate=first('#pot-equity');
          check(rate===document.activeElement && rate.value==='25','Initial fold rate');
          const percent=(100*h.bet/(h.bet+h.pot)).toFixed(2)+'%';
          check(first('.pot-hint').textContent.includes(percent),'Bluff threshold '+h.key);
          for (const tenths of [0,250,500,1000]) {
            rate.value=String(tenths/10);
            rate.dispatchEvent(new Event('input',{bubbles:true}));
            const ev=tenths*h.pot-(1000-tenths)*h.bet;
            const display=first('#pot-value').textContent;
            const label=ev===0?'Bluffing and checking':ev>0?'Bluffing returns':'Checking returns';
            check(display.startsWith(label),'Direction '+h.key);
            if (Math.abs(ev)>=1000) check(display.includes((Math.floor((Math.abs(ev)+500)/1000)/100).toFixed(2)+' BB'),'Value '+h.key);
          }
          check(!first('.pot-answer') && !first('[data-study=export]') && !first('.best-five'),'Bluff result leaked');
          check(document.querySelectorAll('.pot-felt .back').length===2,'Bluff cards leaked');
          check(document.documentElement.scrollWidth<=innerWidth,'Bluff overflow '+h.key);
          act(move);
          if (move==='bet' && h.finish.length===3) {
            check(!first('.pot-hint'),'Fold rate carried into call decision');
            act('hint');
            check(first('#pot-equity').value==='25' && first('.pot-hint').textContent.includes('Example equity'),'Wrong call hint');
            check(document.querySelectorAll('.pot-felt .back').length===2,'Early raise reveal');
            check(!first('.pot-answer') && !first('[data-study=export]') && !first('.best-five'),'Response leaked');
            check(first('.raise-notice').textContent.includes('raised to'),'Raise missing');
            act(h.finish[2]);
          } else {
            check(first('.pot-answer .pot-trail li').textContent.includes('Bet '),'Missing opening bet');
            check(document.querySelectorAll('.pot-answer li').length===h.finish.length,'Incomplete reply');
          }
          check(first('.pot-answer h2 strong').textContent===bb(h.outcomes[move]),'Net profit '+h.key);
          check(!!first('.river-lines')===(h.finish.length===3),'Incorrect raise comparison');
          if (h.finish.length===3) {
            const rows=document.querySelectorAll('.river-lines .row');
            check(rows.length===3 && rows[0].querySelector('b').innerText===bb(h.outcomes.check),'Checking net');
            check(rows[0].textContent.includes('Your choice')===(move==='check'),'Check marker');
            const original=rows[h.finish[2]==='fold'?1:2];
            check(original.textContent.includes('Original play') && original.querySelector('b').innerText===bb(h.outcomes.bet),'Original net');
          }
          const explanation=first('.transfer-note').innerText;
          if (h.finish.length===3 && move==='bet') {
            check(explanation.includes('Folding loses'),h.key);
          } else if (h.finish[1]==='fold') {
            const wording=h.outcomes.check<0?'stronger':h.outcomes.check>0?'weaker':'split';
            check(explanation.includes(wording),h.key);
          } else if (h.finish.at(-1)==='fold') {
            check(explanation.includes('folded to the raise'),h.key);
          } else {
            const wording=h.outcomes.check===0?'tied':h.outcomes.check>0?'won':'lost';
            check(explanation.includes(wording),h.key);
          }
          check(!first('.pot-felt .back'),'Concealed answer');
          first('.best-five summary').click();
          const context=move==='bet' && h.finish.length===3?'if you call':'if you check';
          check(first('.best-five summary').textContent.includes(context),'Wrong showdown line');
          check(document.querySelectorAll('.best-five .card').length===10,'Missing best cards');
          const verdict=h.outcomes.check>0?'You win.':h.outcomes.check<0?'Your opponent wins.':'Split pot.';
          check(first('.best-five strong').textContent===verdict,'Wrong best hand');
          check(document.documentElement.scrollWidth<=innerWidth,'Overflow '+h.key);
          act('next');
        }
      }
    }""",cases)
    page.click('[data-study="check"]')
    with page.expect_download() as download:
        page.click('[data-study="export"]')
    assert download.value.path().read_text()==cases[0]["phh"]
    page.click('[data-study="calls"]')
    assert "Hand 1 of 64" in page.inner_text(".heading")
    assert not page.locator(".pot-answer").count()
    page.click('[data-study="bets"]')
    assert "Checking" in page.inner_text(".pot-answer h2")
    page.select_option("#bet-band","raised")
    assert "Hand 1 of 8" in page.inner_text(".heading")
    page.click('[data-study="replay"]')
    page.click('[data-nav="end"]')
    assert page.inner_text(".pot-price b") in page.inner_text(".replay-status")
    assert page.locator("dialog .back").count()==2
    page.click('[data-nav="next"]')
    page.click('[data-study="hint"]')
    page.locator("#pot-equity").press("End")
    page.click('[data-study="calls"]')
    assert not page.locator(".raise-notice").count()
    page.click('[data-study="bets"]')
    assert page.input_value("#pot-equity")=="100"
    assert not page.locator(".pot-answer").count()
    page.evaluate("""hands=>{
      const first=sel=>document.querySelector(sel);
      const act=name=>first('[data-study="'+name+'"]').click();
      const net=n=>(n>0?'+':'')+(n/100).toLocaleString('en-US')+' BB';
      for (const move of ['call','fold']) for (const h of hands) {
        const raise=+h.finish[1].split(':')[1];
        const expected=move==='fold'?-(h.pot/2+h.bet):Math.sign(h.outcomes.check)*(h.pot/2+raise);
        if (first('.pot-price b').innerText!==net(raise-h.bet).slice(1)+' to call') throw Error('Call amount');
        act(move);
        if (first('.pot-answer h2 strong').innerText!==net(expected)) throw Error('Raised result '+h.key);
        const results=[h.outcomes.check,-(h.pot/2+h.bet),Math.sign(h.outcomes.check)*(h.pot/2+raise)];
        const rows=document.querySelectorAll('.river-lines .row');
        if (rows.length!==3) throw Error('Incomplete comparison');
        rows.forEach((row,i)=>{
          const id=['check','fold','call'][i];
          if (row.querySelector('b').innerText!==net(results[i]) ||
              row.textContent.includes('Original play')!==(h.finish[2]===id) ||
              row.textContent.includes('Your choice')!==(move===id)) throw Error('Raise line '+h.key);
        });
        if (document.documentElement.scrollWidth>innerWidth) throw Error('Raised view overflows');
        act('next');
      }
    }""",[h for h in cases if len(h["finish"])==3])
    print("Bet, check, raise responses and export passed",flush=True)


def check_unrevealed(browser,url):
    page=browser.new_page(viewport={"width":320,"height":760})
    page.set_default_timeout(5000)
    try:
        page.goto(url+"#pots")
        page.wait_for_selector(".pot-felt")
        hands=page.request.get(url+"pots.json").json()["items"]
        result=page.evaluate(r"""items=>{
          const node=s=>document.querySelector(s);
          const move=kind=>node('[data-study='+kind+']').click();
          const taken=new Set();
          const first=items[0].key;
          move('skip');
          for (let i=0;i<60;i++) {
            const current=items[Number(node('.heading span').innerText.match(/Hand (\d+)/)[1])-1].key;
            if (taken.has(current) || i===59 && current!==first) throw Error('Incorrect next deal');
            taken.add(current);
            if (node('.pot-answer') || document.querySelectorAll('.pot-felt .back').length!==2)
              throw Error('Revealed cards');
            move(i%2?'fold':'call');
            const button=node('[data-study=unseen]');
            if (i===59) {
              if (button || !node('.all-seen')) throw Error('List did not end');
              break;
            }
            if (!button.textContent.includes('('+(59-i)+' left)')) throw Error('Wrong count');
            move('unseen');
            if (document.activeElement!==node('.pot-controls')) throw Error('Focus lost');
          }
          return [...taken];
        }""",hands)
        assert set(result)=={h["key"] for h in hands}
        page.select_option("#pot-rival","wiz")
        page.click('[data-study="fold"]')
        assert page.locator(".all-seen").count()==1
        page.reload()
        page.select_option("#pot-rival","cfr")
        page.click('[data-study="fold"]')
        assert "(31 left)" in page.inner_text("[data-study=unseen]")
        page.click("[data-study=unseen]")
        assert "CFR-NLHE" in page.inner_text(".pot-felt small")
        # Skipping a hand still reveals that seat. The opposite seat cannot
        # support a blind estimate. Seeing the same seat again is fine.
        for first,second in [(8,39),(10,63),(53,54)]:
            page.reload()
            page.wait_for_selector(".pot-felt")
            a,b=hands[first],hands[second]
            assert a["key"]==b["key"]
            skip="n=>{for(let i=0;i<n;i++) document.querySelector('[data-study=skip]').click()}"
            page.evaluate(skip,first)
            assert a["key"] in page.inner_text(".pot-trail")
            page.evaluate(skip,second-first)
            page.click('[data-study="hint"]')
            assert b["key"] in page.inner_text(".pot-trail")
            assert page.locator("#track-share").count()==int(a["seat"]==b["seat"])
            if a["seat"]!=b["seat"]:
                page.click('[data-study="fold"]')
                assert not page.locator(".estimate-summary").count()
        print("All 60 deals, filtered navigation and skipped seat checks passed",flush=True)
    finally:
        page.close()


def check_transfers(browser,url):
    for width in (320,1280):
        page=browser.new_page(viewport={"width":width,"height":760})
        page.set_default_timeout(5000)
        page.goto(url+"#pots")
        act=lambda name:page.click(f'[data-study="{name}"]')
        ledger=page.locator(".seat-ledger")
        visible=ledger.locator("[data-transfer]:visible")
        act("bets")
        page.select_option("#bet-band","raised")
        assert not ledger.count()
        act("fold")
        page.click(".seat-ledger summary")
        assert "Your choice" in visible.inner_text() and "Original play" not in visible.inner_text()
        assert visible.get_attribute("data-transfer")=="raise-fold"
        assert visible.locator("thead th").all_text_contents()==["Chips","BB","SB (you)"]
        assert ledger.locator("select").evaluate("s=>s.clientWidth>160")
        moves={
            "check": ["21,160","18,840"],
            "fold": ["18,840","21,160"],
            "call": ["22,691","17,309"],
            "raise-fold": ["22,691","17,309"],
            "raise-call": ["24,222","15,778"],
        }
        for name,stacks in moves.items():
            page.select_option(".seat-ledger select",name)
            assert visible.count()==1 and visible.get_attribute("data-transfer")==name
            assert visible.locator("tbody tr:last-child td").all_text_contents()==stacks
            delta=int(stacks[0].replace(",",""))-24222
            assert visible.locator("tfoot td").all_text_contents()==(
                [f"{delta:+,}",f"{-delta:+,}"] if delta else ["0","0"])
            assert ("Original play" in visible.inner_text())==(name=="raise-call")
            assert ("Uncalled return" in visible.inner_text())
            assert ("gets 15.31 BB back" in visible.inner_text())==(name in ("fold","raise-fold"))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        for key in ("raise-fold","raise-call"):
            jump=ledger.locator(f'[data-river-line="{key}"]')
            jump.focus()
            page.keyboard.press("Enter")
            assert jump.get_attribute("aria-pressed")=="true"
            assert ledger.locator("select").input_value()==key
            assert visible.get_attribute("data-transfer")==key
        act("defend")
        page.wait_for_selector("#defend-band")
        page.evaluate("()=>{for(let i=0;i<13;i++)document.querySelector('[data-study=skip]').click()}")
        assert not ledger.count()
        act("call")
        page.click(".seat-ledger summary")
        assert visible.get_attribute("data-transfer")=="call"
        assert visible.locator("thead th").all_text_contents()==["Chips","BB (you)","SB"]
        assert visible.locator("tbody tr:last-child td").all_text_contents()==moves["call"]
        act("next")
        assert not ledger.count()
        act("fold")
        assert ledger.locator("option").count()==3
        page.close()
    print("Compared all endings and uncalled chips in both seats",flush=True)


def check_defense(browser,url):
    page=browser.new_page(viewport={"width":320,"height":760})
    page.set_default_timeout(6000)
    page.goto(url+"#pots")
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    act=lambda name:page.click(f'[data-study="{name}"]')
    act("defend")
    page.wait_for_selector("#defend-band")
    items=page.request.get(url+"checkbacks.json").json()["items"]
    assert len(items)==125
    for band,n in [("small",107),("large",18),("",125)]:
        page.select_option("#defend-band",band)
        assert f"Hand 1 of {n}" in page.inner_text(".heading")
    page.evaluate("""hands=>{
      const first=s=>document.querySelector(s);
      const act=name=>first('[data-study="'+name+'"]').click();
      const bb=c=>(c/100).toLocaleString('en-US')+' BB';
      const labels=s=>Array.from(document.querySelectorAll(s+' .card'),c=>c.getAttribute('aria-label'));
      const check=(ok,what)=>{if(!ok) throw Error(what)};
      for(const move of ['call','fold']) for(const h of hands){
        check(first('.pot-trail').textContent.includes(h.key),'Deal');
        check(first('.pot-felt small').textContent.includes('Riverlab'),'Wrong bettor');
        check(labels('.pot-own').join()==h.rival.join(),'Wrong cards');
        check(labels('.pot-felt').slice(0,2).join()=='Hidden card,Hidden card','Early reveal');
        check(!first('.pot-answer,.best-five,[data-study=export]'),'Early answer');
        check(first('.pot-price b').innerText==bb(h.bet)+' to call','Call price');
        check(first('.pot-price span').innerText==bb(h.pot+2*h.bet)+' after calling','Matched chips');
        act('hint');
        check(first('.pot-hint').textContent.includes((100*h.bet/(h.pot+2*h.bet)).toFixed(2)+'%'),'Share');
        act('replay');
        first('[data-nav=end]').click();
        check(labels('.replay-seat:last-child').join()==h.rival.join(),'Replay cards');
        check(labels('.replay-seat:first-child').join()=='Hidden card,Hidden card','Replay leak');
        check(first('.replay-board b').textContent.endsWith(bb(h.bet+h.pot)),'Replay pot');
        check(first('.replay-status').textContent.includes(bb(h.bet)+' to call'),'Replay amount');
        first('[data-nav=next]').click();
        act(move);
        check(labels('.pot-felt').slice(0,2).join()==h.hole.join(),'Bettor cards');
        const net=move==='fold'?-h.pot/2:h.outcomes.check===0?0:h.outcomes.check>0?-h.pot/2-h.bet:h.pot/2+h.bet;
        check(first('.pot-answer h2 strong').innerText===(net>0?'+':'')+bb(net),'Net chips '+h.key+' '+first('.pot-answer h2 strong').innerText+' vs '+bb(net));
        const reply=h.finish.length===3?'raised to':h.finish[1]==='fold'?'folded':'called';
        check(first('.pot-answer').textContent.includes('CFR-NLHE '+reply),'Original response');
        check(document.documentElement.scrollWidth<=innerWidth,'Page width');
        act('next');
      }
    }""",items)
    page.reload()
    act("defend")
    act("hint")
    page.check("#track-share")
    act("call")
    assert page.locator(".estimate-summary tfoot td").first.text_content()=="1"
    with page.expect_download() as dl:
        act("export")
    assert dl.value.path().read_text(encoding="utf8")==items[0]["phh"]
    act("unseen")
    assert items[1]["key"] in page.inner_text(".pot-trail")
    act("bets")
    act("skip")
    act("defend")
    act("hint")
    assert not page.locator("#track-share").count()
    assert "already saw" in page.inner_text(".pot-hint")
    act("fold")
    assert page.locator(".estimate-summary tfoot td").first.text_content()=="1"
    assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.close()
    print("All 125 defender prices, both replies, seat changes, replays and exports passed",flush=True)


def check_raise_estimates(browser,url):
    page=browser.new_page(viewport={"width":320,"height":740})
    page.set_default_timeout(5000)
    page.goto(url+"#pots")
    act=lambda name:page.click(f'[data-study="{name}"]')
    record=page.locator("#track-share")
    act("bets")
    page.wait_for_selector("#bet-band")
    skip="n=>{for(let i=0;i<n;i++) document.querySelector('[data-study=skip]').click()}"
    page.evaluate(skip,13)
    act("hint")
    assert not record.count()
    act("check")
    page.select_option("#bet-band","raised")
    act("hint")
    assert not record.count() and "already saw" in page.inner_text(".pot-hint")
    act("fold")
    assert "7 left" in page.inner_text("[data-study=unseen]")
    act("unseen")
    act("hint")
    assert not record.is_checked()
    page.locator("#pot-equity").press("End")
    record.check()
    act("fold")
    assert "win 0%" in page.inner_text(".share-note")
    page.click(".estimate-summary>summary")
    act("price-review")
    quiz=page.locator(".price-practice")
    assert "Call 3,944 into 7,888 chips" in quiz.inner_text()
    assert quiz.locator(".card").count()==7
    page.keyboard.press("Escape")
    page.select_option("#bet-band","")
    page.evaluate(skip,40)
    act("bet")
    assert page.locator(".raise-notice").count()==1
    act("hint")
    record.check()
    page.locator("#pot-equity").press("Home")
    act("call")
    assert "win 50%" in page.inner_text(".share-note")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    totals=page.locator(".estimate-summary tfoot td")
    assert totals.all_text_contents()==["2","50.0%","25.0%"]
    page.select_option("#bet-band","raised")
    page.evaluate(skip,2)
    act("hint")
    assert not record.count()
    act("calls")
    act("fold")
    assert totals.all_text_contents()==["2","50.0%","25.0%"]
    page.close()
    print("First reveal, price and split pot checks passed for river raises",flush=True)


def check_estimates(browser,url):
    page=browser.new_page(viewport={"width":320,"height":740})
    page.set_default_timeout(5000)
    page.goto(url+"#pots")
    page.wait_for_selector(".pot-felt")
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    act=lambda name:page.click(f'[data-study="{name}"]')
    act("hint")
    record=page.locator("#track-share")
    assert not record.is_checked()
    page.locator("#pot-equity").press("End")
    record.check()
    act("bets")
    page.wait_for_selector('[data-study="bet"]')
    assert not record.count()
    act("calls")
    assert record.is_checked() and page.input_value("#pot-equity")=="100"
    assert page.locator(".pot-felt .back").count()==2
    assert not page.locator(".share-note").count()
    act("fold")
    note=page.inner_text(".share-note")
    assert "100%" in note and "went against" in note and "win 0%" in note
    page.locator("#pot-equity").press("Home")
    assert page.inner_text(".share-note")==note
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    act("next")
    act("hint")
    assert not record.is_checked()
    act("call")
    assert not page.locator(".share-note").count()
    totals=page.locator(".estimate-summary tfoot td")
    assert totals.all_text_contents()==["1","100.0%","0.0%"]
    act("next")
    assert not page.locator(".estimate-summary").count()
    act("hint")
    record.check()
    page.locator("#pot-equity").press("Home")
    act("fold")
    page.click(".estimate-summary>summary")
    assert totals.all_text_contents()==["2","50.0%","0.0%"]
    assert page.locator(".estimate-summary tbody tr").count()==2
    assert "1 of 2" in page.inner_text(".estimate-summary")
    page.click(".estimate-summary details summary")
    assert "70.7 percentage points" in page.inner_text(".estimate-summary")
    assert page.locator(".estimate-summary").evaluate("el=>el.scrollWidth<=el.clientWidth")
    act("price-review")
    retry=page.locator(".price-practice")
    assert "Call 100 into 3,206 chips" in retry.inner_text()
    assert retry.locator(".card").count()==7 and not retry.locator(".estimate-price-note").count()
    retry.locator("input").fill("3")
    retry.locator("button").click()
    assert "100% share" in retry.inner_text() and "3,206 chips" in retry.locator(".estimate-price-note").inner_text()
    page.click("#price-next")
    assert "Call 1,740 into 4,640 chips" in retry.inner_text()
    retry.locator("input").fill("0")
    retry.locator("button").click()
    assert "Folding had an estimated advantage of 1,740 chips" in retry.inner_text()
    page.click("#price-retry")
    assert "Question 1 of 1" in retry.text_content() and "Call 1,740" in retry.inner_text()
    page.keyboard.press("Escape")
    assert page.locator("[data-study=price-review]").evaluate("e=>e===document.activeElement")
    assert totals.all_text_contents()==["2","50.0%","0.0%"]
    page.select_option("#pot-repeats","once")
    act("hint")
    assert not record.count() and "already saw" in page.inner_text(".pot-hint")
    assert page.locator(".pot-felt .back").count()==2
    act("fold")
    assert totals.all_text_contents()==["2","50.0%","0.0%"]
    page.reload()
    act("hint")
    assert record.count()==1 and not record.is_checked()
    act("call")
    assert not page.locator(".estimate-summary").count()
    assert before==page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    page.close()
    print("River estimate and first-reveal checks passed",flush=True)


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--exe",help="Dated Windows build in dist")
with test_server(parser.parse_args().exe) as (url, name):
    with TemporaryDirectory(dir=root/"data") as work, sync_playwright() as pw:
        out=Path(work)
        browser=launch_browser(pw)
        check_estimates(browser,url)
        check_raise_estimates(browser,url)
        check_defense(browser,url)
        check_transfers(browser,url)
        check_unrevealed(browser,url)
        for w,h in ((1280,860),(390,844),(720,720),(320,690)):
            page=browser.new_page(viewport={"width":w,"height":h})
            problems=[]
            page.on("pageerror",lambda e:problems.append(str(e)))
            page.goto(url+"#pots")
            page.wait_for_selector(".pot-felt",timeout=12000)
            page.screenshot(path=out/f"review{w}.png",full_page=True)
            assert page.locator(".pot-felt .back").count()==2
            assert page.evaluate("document.documentElement.scrollWidth")<=w
            page.click('[data-study="replay"]')
            dialog=page.locator("dialog")
            assert dialog.is_visible()
            assert "Pot" in dialog.inner_text() and "1.5 BB" in dialog.inner_text()
            assert dialog.locator(".back").count()==2
            assert dialog.locator(".replay-board .card").count()==0
            page.keyboard.press("ArrowRight")
            assert "1 of" in dialog.inner_text().lower()
            page.keyboard.press("ArrowLeft")
            assert dialog.locator('[data-nav="prev"]').is_disabled()
            for street,board in ((1,3),(2,4),(3,5),(0,0)):
                dialog.locator(f'[data-jump="{street}"]').click()
                assert dialog.locator(".replay-board .card").count()==board
                assert dialog.locator(".back").count()==2
                assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
            dialog.locator('[data-nav="end"]').click()
            assert dialog.locator(".replay-board > b").inner_text().split()[-2:]==page.locator(".pot-amount").inner_text().split()[-2:]
            assert page.locator(".pot-price b").inner_text() in dialog.inner_text()
            page.keyboard.press("ArrowRight")
            assert dialog.is_visible()
            dialog.locator('[data-nav="next"]').click()
            assert not dialog.is_visible()
            assert not page.locator(".pot-answer").count()
            assert page.locator('.pot-controls').evaluate("el=>el===document.activeElement")
            page.click('[data-study="call"]')
            check_river_list(page)
            page.select_option("#pot-wager","allin")
            assert "Hand 1 of 2" in page.inner_text(".heading")
            assert "remaining chips" in page.inner_text(".pot-controls")
            assert page.locator(".pot-felt .back").count()==2
            page.select_option("#pot-rival","cfr")
            assert "No saved hands" in page.inner_text(".pot-page")
            assert not page.locator('[data-study="skip"]').count()
            page.click('[data-study="clear"]')
            assert page.locator("#pot-rival").evaluate("el => el === document.activeElement")
            assert "Hand 1 of 64" in page.inner_text(".heading")
            for kind,count in (("raise",14),("bet",48)):
                page.select_option("#pot-wager",kind)
                assert f"Hand 1 of {count}" in page.inner_text(".heading")
                assert page.evaluate("document.documentElement.scrollWidth")<=w
                assert page.locator(".pot-felt .back").count()==2
            page.select_option("#pot-wager","")
            page.select_option("#pot-rival","wiz")
            page.select_option("#pot-band","big")
            page.click('[data-study="hint"]')
            assert "break even" in page.inner_text(".pot-hint")
            assert page.locator('.pot-equity label').evaluate_all(
                "rows=>rows.length>0 && rows.every(e=>parseFloat(getComputedStyle(e).fontSize)>=12)")
            slider=page.locator("#pot-equity")
            assert slider.input_value()=="25" and slider.evaluate("el => el === document.activeElement")
            slider.press("Home")
            assert page.inner_text("#pot-value").startswith("Folding returns")
            slider.press("End")
            assert page.inner_text("#pot-value").startswith("Calling returns")
            slider.press("ArrowLeft")
            assert page.inner_text("#pot-share")=="99.9%"
            assert page.locator(".pot-felt .back").count()==2
            assert page.evaluate("document.documentElement.scrollWidth")<=w
            page.click('[data-study="call"]')
            assert page.locator(".pot-felt .back").count()==0
            assert slider.input_value()=="99.9"
            page.click('[data-study="replay"]')
            dialog.locator('[data-nav="end"]').click()
            assert dialog.locator(".back").count()==2
            assert "Back to answer" in dialog.inner_text()
            page.keyboard.press("Escape")
            assert not dialog.is_visible()
            assert slider.input_value()=="99.9"
            with page.expect_download() as download:
                page.click('[data-study="export"]')
            data=download.value.path().read_text()
            assert "variant = 'NT'" in data
            page.click('[data-study="next"]')
            assert not page.locator(".pot-answer").count()
            page.click('[data-study="fold"]')
            assert slider.input_value()=="25"
            page.click('a[href="#progress"]')
            page.click('a[href="#pots"]')
            page.wait_for_selector(".pot-answer")
            check_value_example(page)
            assert not problems,problems
            page.close()
            print(w,"passed",flush=True)
        page=browser.new_page(viewport={"width":320,"height":690})
        page.set_default_timeout(6000)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        check_all_replays(page,url)
        check_repeated_deals(page,url)
        check_betting(page,url)
        assert not errors,errors
        page.close()
        # Use synthetic prices for exact break-even and sub-centiblind changes.
        page=browser.new_page()
        def sample(route):
            payload=route.fetch().json()
            hand=payload["items"][0]
            def at_price(prior):
                line=[[0,1,f"raise:{prior}"],[0,0,"call"],[1,0,"check"],[1,1,"check"],
                      [2,0,"check"],[2,1,"check"],[3,0,"bet:1000"]]
                cards=hand["board"]
                actions=["d dh p1 "+"".join(hand["rival"]),"d dh p2 "+"".join(hand["hole"]),
                         f"p2 cbr {prior}","p1 cc","d db "+"".join(cards[:3]),"p1 cc","p2 cc",
                         "d db "+cards[3],"p1 cc","p2 cc","d db "+cards[4],"p1 cbr 1000","p2 cc",
                         "p1 sm "+"".join(hand["rival"]),"p2 sm"]
                phh=hand["phh"].split("actions = ")[0]+"actions = "+repr(actions)
                return dict(hand,key=f'1:{prior}',seat=1,pot=2*prior+1000,phh=phh,call=1000,line=line,
                            stacks=[19000-prior,20000-prior],outcomes={"fold":-prior,"call":-prior-1000})
            payload["items"]=[at_price(n) for n in (1000,1001,999)]
            route.fulfill(json=payload)
        page.route("**/pots.json",sample)
        page.goto(url+"#pots")
        for label in ("same average result", "Calling returns less than 0.01 BB", "Folding returns less than 0.01 BB"):
            page.click('[data-study="hint"]')
            assert label in page.inner_text("#pot-value")
            page.click('[data-study="skip"]')
        page.close()
        print("Exact and near break-even checks passed")
        # A malformed local row must not disable navigation or produce fictitious prices.
        page=browser.new_page()
        page.set_default_timeout(4000)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        def damaged(route):
            payload=route.fetch().json()
            hand=payload["items"][0]
            if failures:
                change=failures.pop()
                if change=="wrong hand":
                    hand["phh"]=payload["items"][1]["phh"]
                elif change=="wrong size":
                    hand["phh"]=hand["phh"].replace("cbr ","cbr 1",1)
                elif change=="extra":
                    hand["phh"]+="\nnotes = 'extra'"
                elif change=="repeat":
                    payload["items"].append(hand)
                elif change=="mismatch":
                    other=next(r for r in payload["items"] if r["key"]!=hand["key"]
                               and (r["seat"],r["opponent"])!=(hand["seat"],hand["opponent"]))
                    hand["key"]=other["key"]
                else:
                    hand.update(change)
            route.fulfill(json=payload)
        failures=["wrong hand","wrong size","extra","repeat","mismatch",{"key":"01:01"},{"key":"1:9007199254740992"},{"line":[]},{"board":["As"]*5},{"pot":2011},{"call":0},
                  {"stacks":[0,0]},{"outcomes":{"fold":1,"call":0}},{"phh":None},
                  {"outcomes":{"fold":-1553,"call":1653}},{"ours":"Straight"},{"theirs":"Flush"}]
        # Valid tokens do not guarantee a correct price or action order.
        line=page.request.get(url+"pots.json").json()["items"][0]["line"]
        failures.extend([{"line":line[1:]},{"line":line[:-1]+[[3,0,"bet:101"]]},
                         {"line":[[0,1,"raise:150"],[0,0,"call"]]+line[4:]}])
        page.route("**/pots.json",damaged)
        count=len(failures)
        page.goto(url+"#pots")
        for _ in range(count):
            page.wait_for_selector('[data-study="retry"]')
            assert not page.locator(".pot-felt").count()
            page.click('[data-study="retry"]')
        page.wait_for_selector(".pot-felt")
        assert page.locator(".pot-felt .back").count()==2
        assert not errors,errors
        page.close()
        print("Damaged library recovery passed")
        # An invalid bet exercise must leave the independently loaded call exercise intact.
        page=browser.new_page(viewport={"width":390,"height":840})
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        failures=["wrong hand","wrong size","extra","repeat",{"key":"1:05"},{"pot":999},{"finish":[]},{"finish":["bet:100","raise:500"]},
                  {"outcomes":{"check":1,"bet":-1}},{"seat":0},{"line":[]},{"call":9},
                  {"bet":None},{"finish":["bet:396","call","fold"]},
                  {"outcomes":{"check":300,"bet":300}},{"theirs":"One pair"}]
        page.route("**/checkbacks.json",damaged)
        page.goto(url+"#pots")
        page.click('[data-study="hint"]')
        page.locator("#pot-equity").press("Home")
        page.click('[data-study="bets"]')
        page.wait_for_selector('[data-study="retry"]')
        page.click('[data-study="calls"]')
        assert page.input_value("#pot-equity")=="0"
        page.click('[data-study="bets"]')
        while True:
            page.wait_for_selector('[data-study="retry"]')
            assert not page.locator(".pot-felt").count()
            final=not failures
            page.click('[data-study="retry"]')
            if final:
                break
        page.wait_for_selector('[data-study="bet"]')
        assert page.locator(".pot-felt .back").count()==2
        assert not errors,errors
        page.close()
        print("Independent check-back library recovery passed")
        browser.close()
