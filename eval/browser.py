"""Optional browser smoke test for a running local server, using a disposable profile."""
import sys
from playwright.sync_api import sync_playwright

def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w,h in [(1280,800),(390,844)]:
            page=browser.new_page(viewport=dict(width=w,height=h))
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto("http://127.0.0.1:"+ (sys.argv[1] if len(sys.argv)>1 else "8741") +"/")
            page.locator('#view[aria-busy="false"] .dock button').first.wait_for()
            page.screenshot(path=f'data/play-{w}.png')
            for _ in range(16):
                page.locator('#view[aria-busy="false"]').wait_for()
                if page.locator('[data-do="review"]').count():
                    break
                page.locator('[data-action="call"],[data-action="check"]').first.click()
            page.locator('[data-do="review"]').click()
            page.locator('dialog[open]').wait_for()
            page.keyboard.press('Escape')
            page.locator('select[aria-label="Next seat"]').select_option("1")
            page.locator('[data-do="deal"]').click()
            ready = page.locator('#view[aria-busy="false"]')
            total = ready.locator('input[type="number"]')
            total.wait_for()
            preview = page.locator('#size-preview')
            send = page.locator('[data-do="size"]')
            assert preview.inner_text() == "Menu size · Add 200 · 19,750 left"
            for bad in ("", "199", "200.5", "20001"):
                total.fill(bad)
                assert send.is_disabled() and "whole chip" in preview.inner_text()
                assert not page.locator('[data-size][aria-pressed="true"]').count()
            page.locator('[data-size="20000"]').click()
            assert preview.inner_text() == "Menu size · Add 19,950 · 0 left"
            total.fill("249")
            assert preview.inner_text() == "Custom size · Add 199 · 19,751 left"
            assert send.is_enabled() and send.inner_text() == "Raise 249"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=f'data/size-{w}.png',full_page=True)
            with page.expect_response("**/api/play") as response:
                send.click()
            move = response.value.json()["history"][0]
            assert (move["token"],move["add"]) == ("raise:249",199)
            for _ in range(16):
                ready.wait_for()
                if page.locator('[data-do="review"]').count():
                    break
                page.locator('[data-action="fold"],[data-action="check"]').first.click()
            ready.locator('[data-do="review"]').click()
            price = page.locator("dialog[open] .call-price").first
            assert "149 into 349" in price.inner_text() and "29.9%" in price.inner_text()
            assert "1 chip below the nearest menu size of 250" in page.locator("#review").inner_text()
            box = page.locator('dialog[open] .size-comparison').first
            box.locator('summary').click()
            assert box.locator('label').evaluate("el => parseFloat(getComputedStyle(el).fontSize) >= 12")
            alt = box.locator('.alternative')
            assert alt.locator('td').all_inner_texts() == ['150', '350', '30.00%']
            box.locator('input').fill('199')
            assert 'whole total' in alt.inner_text()
            box.locator('input').fill('400')
            assert alt.locator('td').all_inner_texts() == ['300','500','37.50%']
            box.locator('[data-compare="20000"]').click()
            assert alt.locator('td').all_inner_texts() == ['19,900','20,100','49.75%']
            assert box.locator('tbody').first.locator('td').all_inner_texts() == ['149','349','29.92%']
            assert page.locator('dialog').evaluate("el => el.scrollWidth <= el.clientWidth")
            box.scroll_into_view_if_needed()
            page.screenshot(path=f'data/custom-{w}.png')
            page.keyboard.press('Escape')
            page.locator('[data-do="deal"]').click()
            ready.locator('[data-action="fold"]').click()
            ready.locator('.returned').wait_for()
            assert page.locator('.pot b').inner_text() == "100"
            assert ready.locator('.returned').inner_text() == "Uncalled chips returned to opponent · 50"
            page.locator('[data-do="review"]').click()
            page.locator('dialog[open] .returned').wait_for()
            page.keyboard.press('Escape')
            page.locator('nav a[href="#practice"]').click()
            page.locator('[data-filter="street"]').select_option("3")
            page.locator('#view[aria-busy="false"]').wait_for()
            assert page.locator('.board .card').count()==5
            types = ready.locator('[data-filter="strength"]')
            first_type = types.locator('option').nth(1).get_attribute('value')
            assert first_type
            types.select_option(first_type)
            ready.locator('[data-choice="0"]').wait_for()
            assert types.input_value() == first_type
            assert page.locator('.heading span').inner_text().startswith("Drill 1 of ")
            assert page.locator('.board .card').count()==5
            page.screenshot(path=f'data/filters-{w}.png',full_page=True)
            with page.expect_response("**/api/grade") as response:
                page.locator('[data-choice="0"]').click()
            assert response.value.json()["strength"] == first_type
            page.locator('#feedback').wait_for()
            assert page.locator('.estimate').count()==1
            comparison = page.locator('.estimate .comparison').inner_text()
            assert "Qwen" in comparison and "Solver" in comparison and "percentage point" in comparison
            assert page.locator('#feedback > .mix').first.locator('span').first.inner_text().replace(' ✓','') in comparison
            assert page.locator('.estimate .mix').count() == page.locator('#feedback > .mix').count()
            page.screenshot(path=f'data/drill-{w}.png',full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator('nav a[href="#progress"]').click()
            page.wait_for_timeout(200)
            page.reload()
            page.locator('[data-review]').first.wait_for()
            page.screenshot(path=f'data/stats-{w}.png')
            focus = page.locator(".hand-types [data-strength]")
            assert focus.count()==1 and focus.get_attribute("data-strength")==first_type
            with page.expect_response("**/api/drill") as response:
                focus.click()
            entry = response.value.json()
            assert entry["pool"] >= 1 and entry["position"] == 1
            assert types.input_value() == first_type
            assert ready.locator('[data-filter="street"]').input_value() == ''
            ready.locator('[data-choice="0"]').click()
            with page.expect_response("**/api/drill") as response:
                ready.locator('[data-do="drill"]').click()
            follow = response.value.json()
            assert follow["position"] == (2 if entry["pool"]>1 else 1)
            assert (entry["key"] != follow["key"]) == (entry["pool"]>1)
            assert types.input_value() == first_type
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            # The installed bank contains two full-house decisions.
            if entry["choices"]["strength"].get("Full house") == 2 and first_type != "Full house":
                with page.expect_response("**/api/drill") as response:
                    types.select_option("Full house")
                first = response.value.json()
                assert first["position"] == 1 and first["pool"] == 2
                previous = first["key"]
                for label, position in (("Next drill",2),("New round",1)):
                    ready.locator('[data-choice="0"]').click()
                    button = ready.locator('[data-do="drill"]')
                    assert label in button.inner_text()
                    with page.expect_response("**/api/drill") as response:
                        button.click()
                    item = response.value.json()
                    assert item["key"] != previous and item["position"] == position
                    previous = item["key"]
                    ready.wait_for()
                    assert page.locator(".heading span").inner_text() == f"Drill {position} of 2"
            page.locator('nav a[href="#ranges"]').click()
            page.locator('[data-combo="AA"]').wait_for()
            assert page.locator('[data-combo]').count()==169
            labels = page.locator('[data-combo]').all_text_contents()
            assert labels[:3] == ["AA","AKs","AQs"] and labels[13:15]==["AKo","KK"] and labels[-1]=="22"
            page.locator('#line').select_option("2")
            page.locator('[data-combo="KQo"]').click()
            assert page.locator('[data-combo="KQo"]').get_attribute("aria-pressed")=="true"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=f'data/ranges-{w}.png',full_page=True)
            assert not errors, errors
            print(w,"ok")
            page.close()
        browser.close()

if __name__=='__main__':
    run()
