"""Playwright browser agent driving the bundled SIMULATED portal.

Real browser automation: logs in (form + session state), searches a case,
walks pagination, detects the mid-run portal failure banner, retries, and
re-reads the case summary afterwards so changed facts are observed.
The baseline retriever (baseline.py) shares the login/search steps but
never retries and never leaves page 1 — that contrast is what the portal
eval dimension measures.
"""
from __future__ import annotations
from playwright.sync_api import sync_playwright

def _login_and_search(page, base_url: str, case_ref: str) -> None:
    page.goto(base_url + "/")
    page.fill("#user", "operator")
    page.fill("#pass", "demo")
    page.click("#login-btn")
    page.wait_for_selector("#app", state="visible")
    page.fill("#case-input", case_ref)
    page.click("#search-btn")
    page.wait_for_selector(".record-row")

def retrieve_records(base_url: str, case_ref: str, *, max_retries: int = 3) -> dict:
    """Candidate retrieval: pagination + failure recovery + summary re-read."""
    attempts, recovered, rows = 0, False, []
    insurer_before, insurer_after = "", ""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        _login_and_search(page, base_url, case_ref)
        insurer_before = page.inner_text("#case-insurer")
        while True:
            attempts += 1
            current = page.query_selector_all(".record-row")
            rows.extend(r.inner_text() for r in current)
            banner = page.query_selector("#error-banner")
            if banner and banner.is_visible():
                if attempts <= max_retries:
                    recovered = True
                    page.click("#retry-btn")
                    page.wait_for_timeout(150)
                    continue
                break
            nxt = page.query_selector("#next-page")
            if nxt and not nxt.is_disabled():
                page.click("#next-page")
                page.wait_for_timeout(150)
                # a failed page load shows the banner instead of new rows
                banner = page.query_selector("#error-banner")
                if banner and banner.is_visible():
                    if attempts <= max_retries:
                        recovered = True
                        page.click("#retry-btn")
                        page.wait_for_timeout(150)
                        continue
                    break
                continue
            break
        insurer_after = page.inner_text("#case-insurer")
        browser.close()
    return {"case_ref": case_ref, "records_found": len(rows), "rows": rows,
            "attempts": attempts, "recovered_from_failure": recovered,
            "insurer_before": insurer_before, "insurer_after": insurer_after,
            "changed_fact_observed": insurer_before != insurer_after}

def retrieve_records_naive(base_url: str, case_ref: str) -> dict:
    """Baseline retrieval: first page only, no retry, no summary re-read."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        _login_and_search(page, base_url, case_ref)
        rows = [r.inner_text() for r in page.query_selector_all(".record-row")]
        insurer = page.inner_text("#case-insurer")
        browser.close()
    return {"case_ref": case_ref, "records_found": len(rows), "rows": rows,
            "attempts": 1, "recovered_from_failure": False,
            "insurer_before": insurer, "insurer_after": insurer,
            "changed_fact_observed": False}
