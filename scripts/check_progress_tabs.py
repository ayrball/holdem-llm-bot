"""Use two isolated local app tabs to check competing score and schedule updates."""
from contextlib import ExitStack

from playwright.sync_api import sync_playwright
from riverlab_browser import launch_browser

from check_reviews_ui import ORIGIN, answer, reply, stats


def main():
    with sync_playwright() as pw, ExitStack() as cleanup:
        browser = launch_browser(pw)
        cleanup.callback(browser.close)
        context = browser.new_context()
        context.route("**/*", reply)
        a, b = context.new_page(), context.new_page()
        errors = []
        for page in (a,b):
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(4000)
            page.goto(ORIGIN+"#practice")
            page.wait_for_selector('[data-choice="0"]')
            assert page.evaluate("!!navigator.locks")

        # Both tabs loaded with zero attempts. A miss schedules a review.
        answer(a,False)
        answer(b,True)
        data = stats(a)
        assert data["attempts"] == 2 and data["correct"] == 1
        assert data["queue"][0]["stage"] == 0
        assert data["attemptTypes"]["first"]["n"] == 1
        assert data["attemptTypes"]["repeat"]["n"] == 1
        a.click('a[href="#progress"]')
        a.wait_for_selector("#practice-coverage",state="attached")
        b.click('[data-do="drill"]')
        answer(b,True)
        a.click('[data-do="sync-progress"]')
        a.click(".attempts summary")
        assert "2 of 2 accepted" in a.inner_text('[data-attempt="repeat"]')
        assert not a.locator('[data-do="sync-progress"]:visible').count()

        # Both tabs now attempt the same due review. Only one can advance it.
        a.evaluate("""() => {
          const d=JSON.parse(localStorage.getItem('riverlab.stats.v1'));
          d.queue[0].due=Date.now()-100;
          localStorage.setItem('riverlab.stats.v1',JSON.stringify(d));
        }""")
        for page in (a,b):
            page.goto(ORIGIN+"#practice")
            page.reload()
            page.wait_for_selector('[data-choice="1"]')
        for page in (a,b):
            page.evaluate("""document.querySelector('[data-choice="1"]').click()""")
        for page in (a,b):
            page.wait_for_selector("#feedback")
        data = stats(a)
        assert data["attempts"] == 5 and data["correct"] == 4
        assert data["practicePots"]["under20"]==dict(n=5,correct=4,gap=1)
        assert data["practicePots"]["atLeast20"]==dict(n=0,correct=0,gap=0)
        assert len(data["queue"]) == 1 and data["queue"][0]["stage"] == 1
        pairs=data["pairedPractice"]["items"]
        assert len(pairs)==1 and pairs[0]["first"]==dict(gap=1,accepted=False)
        assert pairs[0]["last"]==pairs[0]["due"]==dict(gap=0,accepted=True)
        assert data["attemptTypes"]["due"]["n"] == 1
        assert data["attemptTypes"]["repeat"]["n"] == 3
        assert not errors, errors
        print("Two-tab progress and due review checks passed")


if __name__ == "__main__":
    main()

