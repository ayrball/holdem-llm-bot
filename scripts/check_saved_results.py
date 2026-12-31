"""Check a private browser's results against fresh, independently scored local games."""
import argparse
from collections import Counter
from decimal import Decimal
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.check_local_tables import exercise
from scripts.local_test_server import test_server
from scripts.riverlab_browser import launch_browser


def fresh(url):
    # exercise verifies every response, including final cards, payouts and uncalled bets.
    hands = []
    for j, opener in enumerate(["fold", "raise:317", "allin:20000", "raise:200"] + ["raise:250", None]*4):
        if (Path(__file__).resolve().parents[1]/"PAUSE").exists():
            raise SystemExit("Paused")
        view = exercise(url, opener, seat=int(opener is not None))
        hands.append(dict(view, time=1_700_000_000_000-j))
    assert len({h["id"] for h in hands}) == len(hands)
    return hands


def amount(text):
    return Decimal(text.replace(",", "").removesuffix(" chips"))


def verify_table(page, hands):
    group = page.locator(".pot-results")
    if not hands:
        assert not group.count()
        return
    group.locator(":scope > summary").click()
    columns = []
    for band in ("small", "large"):
        records = [h for h in hands if (h["pot"] >= 2000) == (band == "large")]
        values = [h["profit"] for h in records]
        counts = Counter("wins" if p>0 else "losses" if p<0 else "splits" for p in values)
        for key in ("wins","losses","splits"):
            button = group.locator(f'[data-pot-group="{band}"][data-outcome="{key}"]')
            assert button.count() == int(bool(counts[key]))
            if counts[key]:
                assert int(button.inner_text().split()[0]) == counts[key]
        columns.append([sum(p for p in values if p>0), sum(p for p in values if p<0),
                        sum(values)] if values else [])
    actual = group.locator("td b").all_text_contents()
    assert [amount(x)*100 for x in actual] == [c[i] for i in range(3) for c in columns if c]
    assert group.evaluate("e=>e.scrollWidth<=e.clientWidth")


def verify(page, url, hands):
    errors = []
    page.on("pageerror", lambda e:errors.append(str(e)))
    page.set_default_timeout(5000)
    page.goto(url+"#progress")
    stale = dict(hands[0], returned=7000, returned_to=1)
    incomplete = dict(hands[0], history=[])
    page.evaluate("""hands=>localStorage.setItem("riverlab.stats.v1",JSON.stringify({hands,queue:[]}))""",
                  [*hands,stale,incomplete])
    page.reload()
    snapshot = page.evaluate("localStorage.getItem('riverlab.stats.v1')")
    for group, expected in (("mismatch",[stale]), ("incomplete",[incomplete]), ("checked",hands)):
        page.select_option('[data-recent="record"]', group)
        assert page.locator("#recent-hands [data-review]").count() == len(expected)
        assert amount(page.inner_text(".recent-total b")) == sum(h["profit"] for h in expected)
        verify_table(page, expected if group=="checked" else [])
    assert page.locator("#recent-hands [data-review]:visible").count() == 10
    page.click('.pot-results [data-pot-group="small"][data-outcome="losses"]')
    assert "Hand replay" in page.inner_text("#review-title")
    page.click('[data-step="next"]')
    assert "Matched pot" in page.inner_text(".replay-board") and "100" in page.inner_text(".replay-board")
    assert "-50 chips" in page.inner_text(".replay-status")
    assert page.locator(".replay-seat .back").count() == 2
    assert not page.locator(".settlement-note").count()
    page.keyboard.press("Escape")
    for seat in (0,1):
        page.select_option('[data-recent="seat"]', str(seat))
        own = [h for h in hands if h["seat"] == seat]
        assert amount(page.inner_text(".recent-total b")) == sum(h["profit"] for h in own)
        verify_table(page,own)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert page.evaluate("localStorage.getItem('riverlab.stats.v1')") == snapshot
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exe")
    mode.add_argument("--source-only",action="store_true")
    args = parser.parse_args()
    with test_server(args.exe,source_only=args.source_only) as (url,name):
        hands = fresh(url)
        with sync_playwright() as pw:
            browser = launch_browser(pw)
            try:
                for width in (320,1280):
                    page = browser.new_page(viewport=dict(width=width,height=768))
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                    verify(page,url,hands)
                    page.close()
            finally:
                browser.close()
        print(name, len(hands), "fresh hands and two inconsistent copies checked at both widths")


if __name__ == "__main__":
    main()

