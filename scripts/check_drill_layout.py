"""Check live hands and every public solver question for clipping and overlapping controls in a private browser."""
import argparse
from collections import Counter
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright
from riverlab_browser import launch_browser
from local_test_server import test_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from learning.drills import practice_keys, drill

SIZES=((320,568),(320,640),(336,780),(360,700),(390,844),(430,932),(600,840),
       (568,320),(640,360),(667,375),(740,360),(768,1024),(812,375),(896,414),(920,540),(1024,600),
       (1024,768),(1280,720),(1366,768),(1520,940),
       (320,661),(375,667),(412,732),(500,680),(540,700),(550,320),(600,360),
       (660,344),(691,375),(720,400),(790,390),(810,460),(900,500),(940,580),
       (960,620),(1024,640),(1080,675),(1130,635),(1280,800),(1440,810))
def play_fixtures():
    from engine.deal import make_deal
    from engine.hand import Hand, V1G
    from riverlab import Match

    lines = [
        "", "call", "raise:250", "raise:250 raise:900", "raise:250 raise:900 raise:2100",
        "allin:20000", "raise:250 raise:900 allin:20000",
        "raise:250 call", "raise:250 call check", "raise:250 call bet:375",
        "raise:250 call bet:375 raise:1100",
        "raise:250 raise:900 call check bet:1350 call",
        "raise:250 raise:900 call check bet:1350 call bet:2900",
        "raise:250 raise:900 call check bet:1350 call bet:2900 call check",
        "raise:250 raise:900 call check bet:1350 call bet:2900 call check bet:10000",
        "raise:5000 call bet:14999", "raise:5000 call allin:15000", "raise:250 fold",
        "raise:250 call bet:375 raise:1100 fold", "allin:20000 call",
    ]
    for i,line in enumerate(lines):
        game=Hand(make_deal(2912260944,i),20000,V1G)
        for token in line.split():
            game.apply(token)
        h=Match(i%2 if game.over else game.actor,game).view()
        yield dict(h,key=i)


MEASURE="""({items,live})=>{
  const failures=[];
  const overlaps=(a,b)=>a.left<b.right-0.5 && b.left<a.right-0.5 && a.top<b.bottom-0.5 && b.top<a.bottom-0.5;
  for (const item of items) {
    if (live) {
      hand=item;
      size=hand.max_to===null?null:Math.max(hand.min_to,hand.max_to-1);
    } else drill={...drill,...item};
    render();
    const game=document.querySelector('.game');
    const arena=game.querySelector('.arena').getBoundingClientRect();
    const elements=[];
    const types=['.table-meta span','.identity','.bet','.dealer','.player .card','.board .card','.slot','.pot'];
    const issues=new Set();
    for (const type of types) {
      for (const node of game.querySelectorAll(type)) {
        const b=node.getBoundingClientRect();
        if (b.bottom>innerHeight+0.5) issues.add('scroll to see '+type);
        if (b.width<=0 || b.height<=0 || b.left<arena.left-0.5 || b.right>arena.right+0.5
                || b.top<arena.top-0.5 || b.bottom>arena.bottom+0.5) issues.add('clipped '+type);
        for (const [other,box] of elements) if (overlaps(b,box)) issues.add('overlap '+type+' / '+other);
        elements.push([type,b]);
      }
    }
    const choices=game.querySelectorAll(live?'.actions button, .finish button':'[data-choice]');
    const wanted=live?(item.over?2:item.legal.filter(a=>!a.includes(':')).length+(item.min_to!==null)):item.actions.length;
    if (choices.length!==wanted) issues.add('missing move');
    if (live && item.min_to!==null) {
      const sizer=game.querySelector('.sizer');
      if (!sizer) issues.add('missing sizer');
      else for (const el of sizer.querySelectorAll('input,button,select,output')) {
        const b=el.getBoundingClientRect();
        if (b.bottom>innerHeight+0.5 || b.right>innerWidth || b.left<0 || b.width===0) issues.add('hidden size control');
        if (el.tagName==='BUTTON' && el.scrollWidth>el.clientWidth+1) issues.add('cut size button');
      }
    }
    for (const action of choices) {
      const b=action.getBoundingClientRect();
      if (action.scrollWidth>action.clientWidth+1) issues.add('truncated move');
      if (b.height<43.99 || b.width<44) issues.add('small button');
      if (b.bottom>innerHeight+0.5) issues.add('scroll to move');
    }
    if (document.documentElement.scrollWidth>innerWidth) issues.add('page too wide');
    if (issues.size) failures.push([item.key,Array.from(issues)]);
  }
  return failures;
}"""


def check_rotation(page):
    page.set_viewport_size(dict(width=568,height=320))
    page.reload()
    page.wait_for_selector(".game [data-choice]:enabled")
    toggle=page.locator(".drill-filters-toggle")
    menu=page.locator('[data-filter="minimum"]')
    assert toggle.is_visible() and not menu.is_visible()
    toggle.press("Enter")
    assert toggle.get_attribute("aria-expanded")=="true"
    menu.select_option("20")
    page.wait_for_selector(".practice-pot")
    toggle.click()
    assert toggle.get_attribute("aria-expanded")=="false" and "(1)" in toggle.inner_text()
    assert not menu.is_visible() and not page.locator(".practice-pot").is_visible()
    page.evaluate("window.scrollTo(0,0)")
    assert page.locator(".arena .hero .identity, [data-choice]").evaluate_all(
        "els=>els.length>=3 && els.every(e=>e.getBoundingClientRect().bottom<=innerHeight)")
    page.set_viewport_size(dict(width=320,height=568))
    assert not toggle.is_visible() and menu.is_visible() and menu.input_value()=="20"
    page.wait_for_selector(".practice-pot")
    page.click('[data-do="clear-drills"]')
    page.wait_for_selector(".practice-pot",state="detached")
    assert menu.input_value()==""
    print("Landscape filters, pot size, rotation and reset passed.")


def check_play(page,url):
    from check_local_review import choose_button
    page.route("**/api/play",choose_button)
    page.goto(url+"#play")
    page.wait_for_selector(".game button:enabled")
    before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    bank=list(play_fixtures())
    failures=[]
    for width,height in SIZES:
        if (ROOT/"PAUSE").exists() or (ROOT/"data/PAUSE").exists():
            raise SystemExit("Paused")
        page.set_viewport_size(dict(width=width,height=height))
        problems=page.evaluate(MEASURE,dict(items=bank,live=True))
        if problems:
            failures.append((width,height))
            print(width,height,len(problems),dict(Counter(x for _,row in problems for x in row)),problems[:1])
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before
    assert not failures,failures
    print(len(bank)*len(SIZES),"Play layouts passed.")


def check(exe=None,play_only=False):
    bank=[drill(k) for k in practice_keys()]
    errors=[]
    with test_server(exe) as (url,_), sync_playwright() as pw:
        browser=launch_browser(pw)
        page=browser.new_page(reduced_motion="reduce")
        page.on("pageerror",lambda e:errors.append(str(e)))
        check_play(page,url)
        assert not errors,errors
        if play_only:
            return
        page.goto(url+"#practice")
        page.wait_for_selector(".game [data-choice]:enabled")
        before=page.evaluate("localStorage.getItem('riverlab.stats.v1')")
        for width,height in SIZES:
            page.set_viewport_size(dict(width=width,height=height))
            problems=[]
            for i in range(0,len(bank),16):
                if (ROOT/"PAUSE").exists() or (ROOT/"data/PAUSE").exists():
                    raise SystemExit("Paused")
                problems.extend(page.evaluate(MEASURE,dict(items=bank[i:i+16],live=False)))
            counts=Counter(issue for _,issues in problems for issue in issues)
            print(width,height,len(bank),dict(counts),problems[:1],flush=True)
            if counts:
                errors.append((width,height,dict(counts)))
        check_rotation(page)
        assert page.evaluate("localStorage.getItem('riverlab.stats.v1')")==before
        browser.close()
    assert not errors,errors


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe")
    parser.add_argument("--play-only",action="store_true")
    args=parser.parse_args()
    check(args.exe,args.play_only)

