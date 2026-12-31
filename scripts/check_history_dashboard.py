"""Check the local sensitivity report. No network connections required."""
from pathlib import Path
import argparse
from playwright.sync_api import sync_playwright
if __package__:
    from .riverlab_browser import launch_browser
else:
    from riverlab_browser import launch_browser

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT/"data/candidates/history_drift01/comparison.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview",action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = launch_browser(pw)
        for width in (1100, 768, 390, 320):
            page = browser.new_page(viewport={"width":width, "height":860})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.route("https://**/*", lambda route:route.abort())
            page.route("http://**/*", lambda route:route.abort())
            page.goto(REPORT.as_uri())
            assert page.locator("article:visible").count()==2
            assert "+5.03" in page.inner_text("fieldset")
            assert all(rate in page.inner_text("body") for rate in ("50.56%", "50.87%", "62.67%", "62.69%"))
            assert "-14.08" in page.inner_text("body")
            results = page.locator("body > .cols table").all_inner_texts()
            assert len(results) == 2
            for plot in page.locator("article:visible").all():
                middle = plot.locator(".ticks span").nth(1).bounding_box()
                axis = plot.locator(".axis").bounding_box()
                assert abs(middle["x"]+middle["width"]/2-axis["x"]-axis["width"]/2) < 1
            page.check("#omit")
            assert page.locator("body > .cols table").all_inner_texts() == results
            assert page.locator("article:visible").count()==2
            assert "98,200 pairs" in page.inner_text("fieldset")
            assert "+4.99" in page.inner_text("fieldset")
            assert "+5.03" not in page.inner_text("fieldset")
            if args.preview and width in (1100,320):
                page.screenshot(path=REPORT.with_name(f"preview-{width}.png"),full_page=True)
            page.click("#sources summary")
            assert page.locator("table:visible").count()==8
            assert all(v in page.inner_text("#sources") for v in ("-16.42", "-36.93", "+22.85", "+40.66", "+23.23"))
            page.click("#funds summary")
            assert page.locator("#funds tbody tr:visible").count()==16
            assert all(v in page.inner_text("#funds") for v in ("13,825","-22.13","-19.49","2,673","+14.21"))
            page.click("#ending summary")
            assert page.locator("#ending tbody tr:visible").count()==16
            assert all(v in page.inner_text("#ending") for v in ("7,374","854","-11.77","-8.34","+15.91"))
            page.click("#river summary")
            assert page.locator("#river tbody tr:visible").count()==8
            assert all(v in page.inner_text("#river") for v in ("7,374", "4,839", "+40.10", "+18.22", "+20.59", "+12.51"))
            page.click("#drift summary")
            assert page.locator(".event:visible").count()==9
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if (ROOT/"data/candidates/history_action_changes01/report.json").exists():
                page.click("#changes summary")
                def check_band(samples):
                    panel = page.locator("#changes")
                    assert panel.locator("table:visible").count() == 2
                    assert panel.locator("tbody tr:visible").count() == 18
                    assert panel.locator("tfoot tr:visible").count() == 2
                    assert all(x in panel.inner_text() for x in samples), panel.inner_text()
                    if width > 800:
                        tops = panel.locator("table:visible").evaluate_all(
                            "ts=>ts.map(t=>Array.from(t.rows,r=>r.getBoundingClientRect().top))")
                        assert tops[0] == tops[1], tops
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                has_replies = (ROOT/"data/candidates/history_action_replay01/report.json").exists()
                def check_replies(values):
                    boxes = page.locator("#changes .raise-replies:visible")
                    assert boxes.count() == (2 if has_replies and values else 0)
                    if has_replies and values:
                        assert all(v in boxes.nth(0).inner_text() for v in ("After 84 raises", "-0.05 to +0.32"))
                        assert all(v in boxes.nth(1).inner_text() for v in values)
                check_replies(["After 63 raises", "+4.20", "+3.32 to +3.98"])
                check_band(["98,200 paired hands", "+3.77", "+1.74 to +6.01", "+2.92"])
                page.check("#act-both")
                check_replies([])
                check_band(["2,060", "1,061", "+3.84"])
                page.check("#act-small")
                check_band(["1,418", "645", "Under 20 BB"])
                page.check("#act-large")
            if (ROOT/"data/candidates/history_windows01/report.json").exists():
                page.click("#windows summary")
                assert page.locator("#windows tbody tr:visible").count()==8
                rows=page.inner_text("#windows")
                assert "491 blocks" in rows and "+6.48" in rows and "+6.29" not in rows
                assert rows.count("The last interval includes zero.")==2
            if (ROOT/"data/candidates/history_transitions01/report.json").exists():
                page.click("#transitions summary")
                assert page.locator("#transitions tbody tr:visible").count()==10
                assert page.locator("#transitions tfoot tr:visible").count()==2
                panel=page.inner_text("#transitions")
                assert all(s in panel for s in ("98,200 pairs","7,835","-0.19","-3.40","+4.41","2,309"))
                assert "2,350" not in panel and "+4.35" not in panel
                assert "-0.002" in panel and "-0.001" in panel
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if (ROOT/"data/candidates/history_runouts01/report.json").exists():
                page.click("#runouts summary")
                assert page.locator("#runouts tbody tr:visible").count()==4
                panel=page.inner_text("#runouts")
                assert all(v in panel for v in ("98,200 pairs","+5.78","+4.24","-14.34","+64.04"))
                if (ROOT/"data/candidates/runout_influence01/report.json").exists():
                    assert "25 pairs in 25 blocks" in panel and "21 pairs in 21 blocks" in panel
                    assert "-0.30 to +2.16" in panel and "+0.79" in panel
                assert "+5.80" not in panel
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if (ROOT/"data/candidates/history_prices01/report.json").exists():
                page.click("#prices summary")
                assert page.locator("#prices tbody tr:visible").count()==8
                prices=page.inner_text("#prices")
                assert all(v in prices for v in ("701 moves","32.83%","21.78%","+8.12","98,200 hands","+5.73"))
                page.check("#p-adaptive")
                assert "691 moves" in page.inner_text("#prices")
                page.check("#pot-small")
                assert "155 moves" in page.inner_text("#prices")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.check("#p-large")
                assert "153 moves" in page.inner_text("#prices")
                page.check("#pot-big")
            if (ROOT/"data/candidates/history_defense01/report.json").exists() and (ROOT/"data/candidates/history_button01/report.json").exists():
                page.click("#button-study summary")
                panel=page.locator("#button-study")
                assert panel.locator("tbody tr:visible").count()==6
                assert all(v in panel.inner_text() for v in ("49,100 button hands","2,900 replies","+12.24 BB/100","+15.59 BB/100","No cases"))
                page.check("#b-big")
                assert all(v in panel.inner_text() for v in ("349 replies","17.50%","+9.99","178 replies"))
                page.check("#b-small")
                assert all(v in panel.inner_text() for v in ("2,520 replies","-5.02","2,722 replies"))
                page.check("#b-adaptive")
                assert "2,485 replies" in panel.inner_text()
                page.check("#b-total")
                assert "+13.24 BB/100" in panel.inner_text()
                page.check("#b-large")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if (ROOT/"data/candidates/history_first_price01/report.json").exists():
                page.click("#first-price summary")
                first=page.locator("#first-price")
                assert first.locator("tbody tr:visible").count()==8
                assert all(v in first.inner_text() for v in (
                    "13,474 first wagers","98,200 hands","6,083 first wagers","+55.91","+4.70 BB/100"))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                def check_costs(visible):
                    costs=first.locator(".payment-costs:visible")
                    assert costs.count()==2
                    for i,expected in enumerate(visible):
                        panel=costs.nth(i)
                        panel.locator("summary").click()
                        assert expected in panel.inner_text()
                        assert panel.locator(".cost-bar i").count()==3
                        assert abs(panel.locator(".cost-bar i").evaluate_all(
                            "els=>els.reduce((s,e)=>s+parseFloat(e.style.width),0)")-100)<0.001
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        panel.locator("summary").click()
                def check_next(counts):
                    if not (ROOT/"data/candidates/history_second_price01/report.json").exists():
                        return
                    panels=first.locator(".next-cost:visible")
                    assert panels.count()==2
                    for i,count in enumerate(counts):
                        panel=panels.nth(i)
                        panel.locator("summary").click()
                        assert f"{count:,} second decisions" in panel.inner_text()
                        assert "Large-pot minus adaptive".lower() in panel.inner_text().lower()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        panel.locator("summary").click()
                check_next([2002,989])
                payments=(ROOT/"data/candidates/history_payments01/report.json").exists()
                if payments:
                    check_costs(["884 of 3,127","320 of 884"])
                page.check("#fp-adaptive")
                check_next([2060,964])
                if payments:
                    check_costs(["905 of 3,189","324 of 869"])
                assert "+53.97" in first.inner_text() and "+55.91" not in first.inner_text()
                assert first.locator("tbody tr:visible").count()==8
                page.check("#fp-large")
            page.check("#all")
            if page.locator("#changes").count():
                check_replies(["After 64 raises", "+4.12", "+3.22 to +3.86"])
                check_band(["100,000 paired hands", "+3.67", "+1.69 to +5.83", "586 hands"])
                page.check("#act-both")
                check_band(["2,060", "1,072", "+3.74"])
                page.check("#act-small")
                check_band(["1,418", "652"])
                check_replies([])
                page.check("#act-large")
            if page.locator("#first-price").count():
                first=page.locator("#first-price")
                assert first.locator("tbody tr:visible").count()==8
                assert all(v in first.inner_text() for v in (
                    "6,201 first wagers","+49.39","+4.63 BB/100","-1.59 to +5.54"))
                assert "98,200 hands" not in first.inner_text()
                check_next([2002,1018])
                if payments:
                    check_costs(["884 of 3,127","331 of 909"])
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if page.locator("#button-study").count():
                panel=page.locator("#button-study")
                assert "49,100 button hands" not in panel.inner_text()
                assert all(v in panel.inner_text() for v in ("2,946 replies","32.41%","+15.56 BB/100"))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if page.locator("#prices").count():
                prices=page.inner_text("#prices")
                assert "98,200 hands" not in prices and "251 moves" in prices and "+5.50" in prices
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if page.locator("#runouts").count():
                panel=page.inner_text("#runouts")
                assert all(v in panel for v in ("+5.80","+0.62 to +7.98","+1.82 to +9.93","-18.58"))
                assert "98,200 pairs" not in panel and "+5.78" not in panel
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if page.locator("#transitions").count():
                panel=page.inner_text("#transitions")
                assert "98,200 pairs" not in panel and "+4.35" in panel and "2,350" in panel
                assert "2,309" not in panel and "+4.41" not in panel
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if page.locator("#windows").count():
                rows=page.inner_text("#windows")
                assert "491 blocks" not in rows and "+6.29" in rows and "+1.25" in rows
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert "+5.03" in page.inner_text("fieldset")
            assert not errors,errors
            page.close()
        browser.close()
    print("Dashboard checks passed at four sizes")


if __name__=="__main__":
    main()

