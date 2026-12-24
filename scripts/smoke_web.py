"""Opt-in browser acceptance. Run with python -m pytest -q scripts/smoke_web.py.

Requires a disposable PostgreSQL test instance, a Vite http build and Playwright.
Only the temporary database contains these invented titles and test permissions.
"""
import json
import os
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import text

from app.catalog.approval import approve, withdraw
from app.catalog.importer import import_records
from app.catalog.permissions import decide
from app.catalog.titles import import_titles
from app.db import make_engine
from app.db.testing import temporary_database
from app.load_test import Server

API = "/api/v2/"
KEY = "movie:wikidata:Q90000"
FILMS = [("深空来信", "Letters from Orbit", "科幻", 125), ("笑场", "The Laugh", "喜剧", 125),
         ("月背", "Far Side", "科幻", 88), ("周末喜剧", "Weekend Comedy", "喜剧", 88),
         ("寻路", "Pathfinder", "冒险", 88)]
SETTINGS = {"PRISM_PERSONALIZATION": "structured", "PRISM_INTENT_MODE": "rules"}
PREVIEW = """
import { preview } from 'vite';
await preview({configFile: false, preview: {
  host: '127.0.0.1', port: Number(process.argv[1]), strictPort: true,
  proxy: {'/api/v2': process.argv[2]}
}});
"""


def seed(db):
    for source in ("wikidata", "demo"):
        decide(db, source, ("store", "display"), allowed=True, basis="invented fixtures", decided_by="test")
    rows = [{"schema_version": 1, "item_key": "anime:demo:1", "title": "折纸", "episodes": 8,
             "provenance": {"snapshot": "web-test"}}]
    titles = []
    for i, (cn, en, genre, minutes) in enumerate(FILMS, 1):
        key = KEY + str(i)
        rows.append({"schema_version": 1, "item_key": key, "title": f"Original {i}", "minutes": minutes,
                     "genres": [genre], "provenance": {"snapshot": "web-test"}})
        titles.append({"item_key": key, "title_zh_cn": cn, "title_en": en})
    report = import_records(db, map(json.dumps, rows), strict=True, approve="test")
    assert report.inserted == len(rows) and not report.rejected
    import_titles(db, json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": "web-test",
                                  "items": titles}).encode())


@contextmanager
def web(url, port):
    with Server(url, SETTINGS) as api:
        origin = f"http://127.0.0.1:{port}"
        process = subprocess.Popen(["node", "--input-type=module", "-e", PREVIEW, str(port), api.url],
                                   cwd="frontend")
        try:
            with httpx.Client(trust_env=False, timeout=2) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Vite stopped during startup")
                    try:
                        if client.get(origin).status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Vite preview did not start")
            yield origin
        finally:
            process.terminate()
            process.wait(timeout=10)


def session(page):
    response = page.request.get(API + "session?include=feedback")
    assert response.ok
    return response.json()


def cards(page):
    return page.locator('[data-testid^="rec-card-"]')


def say(page, message):
    composer = page.locator(".composer-input")
    composer.fill(message)
    with page.expect_response("**/api/v2/chat?*") as reply:
        composer.press("Enter")
    assert reply.value.ok
    return reply.value.json()


def start(browser, origin):
    page = browser.new_page(base_url=origin, locale="zh-CN", viewport={"width": 1440, "height": 960})
    page.set_default_timeout(8000)
    calls = []
    page.on("request", lambda request: calls.append(request.url.split("?")[0]) if request.method == "POST" else None)
    page.goto(origin)
    page.get_by_test_id("onboarding-http-movie-hint").wait_for()
    assert not page.locator('input[type="password"], [data-testid="dev-tools-toggle"]').count()
    page.get_by_test_id("onboarding-skip-btn").click()
    expect(cards(page)).to_have_count(5)
    assert calls.count(origin + API + "recommend") == 1 and origin + API + "chat" not in calls
    assert session(page)["filters"] == {"domain": "movie", "themes": []}
    page.get_by_role("heading", name=FILMS[0][0], exact=True).wait_for()
    page.get_by_test_id("locale-toggle-btn").click()
    page.get_by_role("heading", name=FILMS[0][1], exact=True).wait_for()
    page.get_by_test_id("locale-toggle-btn").click()
    return page


def like(page, seed_id, lose_reply):
    button = page.get_by_test_id("rec-card-" + seed_id).get_by_role("button", name="喜欢", exact=True)
    if lose_reply:
        # The server commits. Only the response is lost. The UI must retry the identical event.
        lost = []

        def timeout(route):
            assert route.fetch().ok
            lost.append(route.request.post_data_json)
            route.abort("timedout")

        page.route("**/api/v2/feedback?*", timeout, times=1)
        button.click()
        banner = page.get_by_test_id("error-banner")
        with page.expect_request("**/api/v2/feedback?*") as retry:
            banner.get_by_role("button", name="重试原请求").click()
        assert lost == [retry.value.post_data_json]
    else:
        button.click()
    expect(page.get_by_test_id("liked-count")).to_have_text("1")
    expect(page.get_by_test_id("saved-count")).to_have_text("0")
    assert session(page)["feedback"]["liked_item_keys"] == [seed_id]


def conflict(page, other):
    state = session(page)
    payload = {"event_id": "foreign", "action": "like", "item_key": KEY + "3",
               "snapshot_id": session(other)["snapshot_id"], "state_version": state["state_version"]}
    assert page.request.post(API + "feedback", data=payload).status == 404
    assert session(page) == state
    # Another tab advances the version while this tab still shows the first list.
    update = page.request.post(API + "recommend?include=feedback", data={
        "request_id": "other-tab", "state_version": state["state_version"], "limit": 10,
        "filters": {"domain": "movie", "themes": [], "max_minutes": 100}})
    assert update.ok
    with page.expect_response("**/api/v2/feedback?*") as stale:
        page.get_by_test_id("rec-card-" + KEY + "3").get_by_role("button", name="喜欢", exact=True).click()
    assert stale.value.status == 409
    banner = page.get_by_test_id("error-banner")
    expect(banner).to_have_attribute("data-error-code", "STALE_STATE")
    expect(banner.get_by_role("button", name="重试原请求")).to_have_count(0)
    banner.get_by_role("button", name="刷新当前列表").click()
    expect(cards(page)).to_have_count(3)
    assert session(page) == update.json()


def exercise(browser, db, url, port):
    with web(url, port) as origin:
        anime = browser.new_page(base_url=origin, locale="zh-CN")
        anime.set_default_timeout(8000)
        anime.goto(origin)
        anime.get_by_test_id("onboarding-choose-anime").click()
        anime.get_by_test_id("onboarding-item-anime:demo:1").wait_for()
        previous = session(anime)
        anime.reload()
        anime.get_by_test_id("rec-card-anime:demo:1").wait_for()
        assert session(anime) == previous

        pages = [start(browser, origin) for _ in range(2)]
        conflict(*pages)
        baseline, saved = [], []
        for n, page in enumerate(pages):
            if n:
                say(page, "100分钟以内")
            expect(cards(page)).to_have_count(3)
            baseline.append(session(page)["items"])
            say(page, "时长不限，其他照旧")
            expect(cards(page)).to_have_count(5)
            seed_id = KEY + str(n + 1)
            like(page, seed_id, lose_reply=n == 0)
            result = say(page, "100分钟以内")
            assert {i["item_key"] for i in result["items"]} == {KEY + str(k) for k in (3, 4, 5)}
            assert result["items"][0]["item_key"] == KEY + str(n + 3)
            expect(cards(page).first).to_have_attribute("data-testid", "rec-card-" + KEY + str(n + 3))
            current = say(page, "时长不限，其他照旧")
            assert "max_minutes" not in current["filters"]
            assert current["feedback"]["liked_item_keys"] == [seed_id]
            saved.append(session(page))
        assert baseline[0] == baseline[1]
    # Same origin and cookies, new API and proxy processes.
    with web(url, port):
        for n, page in enumerate(pages):
            page.reload()
            expect(page.get_by_test_id("liked-count")).to_have_text("1")
            assert session(page) == saved[n]
            page.get_by_test_id("open-library-btn").click()
            page.get_by_test_id("library-tab-liked").click()
            page.get_by_test_id("library-drawer").get_by_role("button", name="撤销", exact=True).click()
            expect(page.get_by_test_id("liked-count")).to_have_text("0")
            page.keyboard.press("Escape")
            reset = say(page, "100分钟以内")
            assert reset["items"] == baseline[n] and reset["feedback"]["active_events"] == []
        with db.connect() as conn:
            counts = conn.execute(text("SELECT action, count(*) FROM interaction_events GROUP BY action"))
            assert dict(counts.all()) == {"like": 2, "undo": 2}
        lookup = API + "presentations/lookup"
        keys = {"item_keys": [KEY + "3", KEY + "4", KEY + "3"]}
        assert [i["item_key"] for i in page.request.post(lookup, data=keys).json()["items"]] == keys["item_keys"][:2]
        assert withdraw(db, basis="test", items=[KEY + "3"]).withdrawn == 1
        assert [i["item_key"] for i in page.request.post(lookup, data=keys).json()["items"]] == [KEY + "4"]

        after = say(page, "100分钟以内")
        assert {i["item_key"] for i in after["items"]} == {KEY + "4", KEY + "5"}
        assert approve(db, basis="restore synthetic fixture", items=[KEY + "3"]).added == 1
        assert say(page, "100分钟以内")["items"] == baseline[1]


def test_web():
    assert Path("frontend/dist/index.html").is_file(), "Build frontend with VITE_PRISM_API_MODE=http first"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url, sync_playwright() as pw:
        db = make_engine(url)
        try:
            seed(db)
            browser = pw.chromium.launch(executable_path=os.getenv("PRISM_TEST_CHROMIUM"))
            try:
                exercise(browser, db, url.render_as_string(hide_password=False), port)
            finally:
                browser.close()
        finally:
            db.dispose()
