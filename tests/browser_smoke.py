"""Real Chromium UI journeys for the shadcn renderer. Run: pytest tests/browser_smoke.py -v."""

import os
import re
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dotrys.app import create_app
from dotrys.config import Config


class Dashboard:
    """Semantic controls shared by the desktop and mobile journeys."""

    def __init__(self, page):
        self.page = page
        self.dialog = page.get_by_role("dialog", name=re.compile("New download"))

    def new_download(self, url, filename=None, rate=None, schedule=None, mode=None, playlist=False):
        self.page.get_by_role("button", name=re.compile("New download")).first.click()
        expect(self.dialog).to_be_visible()
        self.dialog.get_by_label(re.compile("Download links")).fill(url)
        if mode:
            self.dialog.get_by_label("Download type").click()
            self.page.get_by_role("option", name=mode).click()
        if playlist:
            self.dialog.get_by_role("switch", name="Include playlist").click()
        if filename or rate or schedule:
            self.dialog.get_by_role("button", name=re.compile("More options")).click()
        if filename:
            self.dialog.get_by_label(re.compile("Custom filename")).fill(filename)
        if rate:
            self.dialog.get_by_label(re.compile("Speed limit")).fill(str(rate))
        if schedule:
            self.dialog.get_by_label(re.compile("Start at")).fill(schedule)
        self.dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
        expect(self.dialog).not_to_be_visible()

    def row(self, text):
        return self.page.get_by_role("listitem").filter(has=self.page.get_by_text(text, exact=False)).first

    def job_row(self, text):
        return self.page.locator("[data-job-id]").filter(has_text=text).first


@pytest.fixture
def live_app(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads", allow_private_network=True)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(config), log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        threading.Event().wait(0.05)
    assert server.started, "Local UI test server did not start"
    yield f"http://127.0.0.1:{sock.getsockname()[1]}", config
    server.should_exit = True
    thread.join(timeout=45)
    sock.close()
    assert not thread.is_alive()


@pytest.fixture
def browser_page(request):
    with sync_playwright() as playwright:
        executable = os.environ.get("DOTRYS_TEST_BROWSER")
        browser = playwright.chromium.launch(executable_path=executable or None)
        context = browser.new_context(viewport={"width": 1440, "height": 1100}, accept_downloads=True)
        context.tracing.start(screenshots=True, snapshots=True)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )
        yield page, errors
        output = Path("test-results")
        output.mkdir(exist_ok=True)
        context.tracing.stop(path=output / f"{request.node.name}-trace.zip")
        context.close()
        browser.close()


def test_desktop_download_lifecycle(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    dashboard = Dashboard(page)
    revealed = []
    page.route(
        re.compile(r"/api/jobs/[^/]+/reveal$"),
        lambda route: (revealed.append(route.request.url), route.fulfill(json={"revealed": True, "name": "file"})),
    )
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    expect(page.get_by_role("heading", name=re.compile("Your downloads"))).to_be_visible()
    expect(page.get_by_text("Good things are worth keeping.", exact=True)).to_be_visible()
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/desktop-empty.png", full_page=True)

    # Add a real HTTP file through quick add, inspect it, then save the attachment.
    page.get_by_label("Paste a download URL").fill(http_source["url"] + "/file")
    page.get_by_role("button", name="Add link").click()
    expect(dashboard.dialog).to_be_visible()
    dashboard.dialog.get_by_role("button", name=re.compile("Inspect first link")).click()
    expect(dashboard.dialog.get_by_text("Range resume available", exact=False)).to_be_visible(timeout=20000)
    dashboard.dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(dashboard.dialog).not_to_be_visible()
    completed = page.locator("[data-job-id]").filter(
        has=page.get_by_role("button", name="Show in folder")
    )
    expect(completed).to_have_count(1, timeout=20000)
    with page.expect_download() as download:
        completed.get_by_role("link", name=re.compile("Save")).click()
    assert Path(download.value.path()).read_bytes() == http_source["payload"]
    completed.get_by_role("button", name="Show in folder").click()
    page.wait_for_timeout(200)
    assert len(revealed) == 1, revealed
    expect(page.get_by_role("dialog", name=re.compile("Your files"))).to_have_count(0)

    # A slow, rate-limited transfer can be paused and resumed from the UI.
    dashboard.new_download(http_source["url"] + "/slow", filename="slow-fixture.bin", rate=128)
    slow = dashboard.job_row("slow-fixture.bin")
    expect(slow.get_by_text("Downloading", exact=True)).to_be_visible(timeout=15000)
    slow.get_by_role("button", name="Pause download").click()
    expect(slow.get_by_text("Paused", exact=True)).to_be_visible()
    slow.get_by_role("button", name="Resume download").click()
    expect(slow.get_by_text("Downloading", exact=True)).to_be_visible(timeout=15000)
    slow.get_by_role("button", name="Pause download").click()
    expect(slow.get_by_text("Paused", exact=True)).to_be_visible()

    # A 404 becomes an actionable failed job, not a silent hang.
    dashboard.new_download(http_source["url"] + "/missing", filename="missing-fixture.zip")
    failed = dashboard.job_row("missing-fixture.zip")
    expect(failed.get_by_text("Failed", exact=True)).to_be_visible(timeout=15000)
    expect(failed.get_by_text("404", exact=False)).to_be_visible()

    # Scheduled jobs remain queued and show their local start time.
    future = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    dashboard.new_download(http_source["url"] + "/file", filename="tomorrow-fixture.zip", schedule=future)
    scheduled = dashboard.job_row("tomorrow-fixture.zip")
    expect(scheduled.get_by_text("Queued", exact=True)).to_be_visible()
    expect(scheduled.get_by_text(re.compile("Starts"))).to_be_visible()
    page.screenshot(path="test-results/desktop-populated.png", full_page=True)

    # Search, tabs, theme, settings, sites, cancel, and keyboard shortcuts.
    page.get_by_role("searchbox", name="Search downloads").fill("slow-fixture")
    expect(page.get_by_text("1 download", exact=True)).to_be_visible()
    expect(dashboard.job_row("tomorrow-fixture.zip")).not_to_be_visible()
    page.get_by_role("searchbox", name="Search downloads").fill("")
    page.get_by_role("tab", name=re.compile("Completed")).click()
    expect(page.get_by_text("1 download", exact=True)).to_be_visible()
    page.get_by_role("tab", name=re.compile("All downloads")).click()

    sidebar = page.locator('[data-slot="sidebar-inner"]').first
    sidebar_background = sidebar.evaluate("el => getComputedStyle(el).backgroundColor")
    page.get_by_role("button", name="Change theme").click()
    page.get_by_role("menuitemradio", name="Dark").click()
    expect(page.locator("html")).to_have_class(re.compile("dark"))
    expect(page.locator('[data-slot="sidebar-inner"]').first).not_to_have_css("background-color", sidebar_background)

    page.locator("header").get_by_role("button", name="Settings").click()
    settings = page.get_by_role("dialog", name=re.compile("Settings"))
    expect(settings).to_be_visible()
    expect(settings.get_by_text("FFmpeg", exact=True)).to_be_visible()
    slider = settings.get_by_role("slider", name="Concurrent downloads")
    expect(slider).to_have_attribute("aria-valuenow", "3")
    settings.get_by_label(re.compile("Per-download speed limit")).fill("1024")
    settings.get_by_role("button", name="Save settings").click()
    expect(settings).not_to_be_visible()
    page.locator("header").get_by_role("button", name="Settings").click()
    expect(page.get_by_role("dialog", name=re.compile("Settings")).get_by_label(re.compile("Per-download speed limit"))).to_have_value("1024")
    page.keyboard.press("Escape")

    page.get_by_role("button", name="Supported sites").click()
    sites = page.get_by_role("dialog", name=re.compile("A world of sources"))
    expect(sites).to_be_visible()
    sites.get_by_placeholder("Try YouTube, TikTok, Vimeo…").fill("tiktok")
    expect(sites.get_by_text("TikTok", exact=True)).to_be_visible(timeout=10000)
    page.keyboard.press("Escape")

    slow.get_by_role("button", name="More download actions").click()
    page.get_by_role("menuitem", name="Cancel download").click()
    confirm = page.get_by_role("alertdialog", name=re.compile("Cancel this download"))
    expect(confirm).to_be_visible()
    confirm.get_by_role("button", name="Cancel download").click()
    expect(dashboard.job_row("slow-fixture.bin").get_by_text("Cancelled", exact=True)).to_be_visible()

    page.keyboard.press("n")
    expect(dashboard.dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dashboard.dialog).not_to_be_visible()
    assert not errors, errors


def test_long_filename_stays_inside_download_row(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    dashboard = Dashboard(page)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    long_name = "Machowanfinishme" * 8 + "[7719132437975264786].bin"
    dashboard.new_download(http_source["url"] + "/file", filename=long_name)
    row = dashboard.job_row("[7719132437975264786].bin")
    expect(row.get_by_role("button", name="Show in folder")).to_be_visible(timeout=15000)
    title = row.locator('[data-slot="item-title"]')
    save = row.get_by_role("link", name=re.compile("Save"))
    expect(title).to_be_visible()
    expect(save).to_be_visible()
    row_box, title_box, save_box = (locator.bounding_box() for locator in (row, title, save))
    assert row_box and title_box and save_box
    assert title_box["x"] + title_box["width"] <= row_box["x"] + row_box["width"] + 1
    assert save_box["x"] + save_box["width"] <= row_box["x"] + row_box["width"] + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path="test-results/download-row-long-name.png")
    assert not errors, errors


def test_long_download_title_stays_inside_confirm_dialog(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    dashboard = Dashboard(page)
    long_url = f"{http_source['url']}/missing?token={'aB3dE5gH7jK9mN1pQ' * 12}"
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    dashboard.new_download(long_url)
    row = page.locator("[data-job-id]").first
    expect(row.get_by_role("button", name="Retry download")).to_be_visible(timeout=15000)
    row.get_by_role("button", name="More download actions").click()
    page.get_by_role("menuitem", name=re.compile("Remove from history")).click()
    confirm = page.get_by_role("alertdialog", name=re.compile("Remove this download from history"))
    expect(confirm).to_be_visible()
    title = confirm.get_by_text(long_url, exact=True)
    expect(title).to_be_visible()
    dialog_box, title_box = confirm.bounding_box(), title.bounding_box()
    assert dialog_box and title_box
    for name in ("Keep it", "Remove from history"):
        button_box = confirm.get_by_role("button", name=name, exact=True).bounding_box()
        assert button_box
        assert button_box["x"] >= dialog_box["x"] - 1
        assert button_box["x"] + button_box["width"] <= dialog_box["x"] + dialog_box["width"] + 1
    assert title_box["x"] >= dialog_box["x"] - 1
    assert title_box["x"] + title_box["width"] <= dialog_box["x"] + dialog_box["width"] + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path="test-results/confirm-dialog-long-title.png")
    page.keyboard.press("Escape")
    assert not errors, errors


def test_update_prompt_in_titlebar_and_settings(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    state = {
        "checked_at": "2026-12-23T09:00:00+00:00",
        "installed": {"yt-dlp": "2026.12.12", "yt-dlp-ejs": "0.9.0"},
        "latest": {"yt-dlp": "2027.1.1", "yt-dlp-ejs": "1.0.0"},
        "updates": [
            {"package": "yt-dlp", "installed": "2026.12.12", "latest": "2027.1.1"},
            {"package": "yt-dlp-ejs", "installed": "0.9.0", "latest": "1.0.0"},
        ],
        "error": None,
        "checking": False,
        "applying": False,
        "restart_required": False,
        "last_result": None,
    }
    page.route(re.compile(r"/api/updates$"), lambda route: route.fulfill(json=state))
    page.route(
        re.compile(r"/api/updates/apply$"),
        lambda route: route.fulfill(json={**state, "updates": [], "restart_required": True, "last_result": "installed"}),
    )
    page.goto(base)
    update_button = page.get_by_role("button", name=re.compile("Update available"))
    expect(update_button).to_be_visible(timeout=10000)
    update_button.click()
    confirm = page.get_by_role("alertdialog", name=re.compile("Update Dotrys packages"))
    expect(confirm).to_be_visible()
    expect(confirm.get_by_text("2027.1.1", exact=False)).to_be_visible()
    confirm.get_by_role("button", name=re.compile("Update now")).click()
    expect(page.get_by_role("button", name=re.compile("Restart required")).first).to_be_visible(timeout=10000)
    page.locator("header").get_by_role("button", name="Settings").click()
    settings = page.get_by_role("dialog", name=re.compile("Settings"))
    expect(settings.get_by_text("Updates", exact=True)).to_be_visible()
    expect(settings.get_by_text("yt-dlp-ejs", exact=True).first).to_be_visible()
    expect(settings.get_by_role("button", name=re.compile("Restart required"))).to_be_visible()
    page.keyboard.press("Escape")
    assert not errors, errors


def test_app_release_popup_titlebar_and_settings(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    release_url = "https://github.com/sthashixi-netwanderer/dotrys/releases/tag/v0.2.0"
    state = {
        "checked_at": "2026-12-24T09:00:00+00:00",
        "installed": {"yt-dlp": "2026.12.12", "yt-dlp-ejs": "0.9.0"},
        "latest": {"yt-dlp": "2026.12.12", "yt-dlp-ejs": "0.9.0"},
        "updates": [],
        "error": None,
        "checking": False,
        "applying": False,
        "restart_required": False,
        "last_result": None,
        "app": {
            "current": "0.1.0",
            "latest": "0.2.0",
            "available": True,
            "name": "Dotrys v0.2.0",
            "url": release_url,
            "published_at": "2026-12-24T08:00:00Z",
            "checked_at": "2026-12-24T09:00:00+00:00",
            "error": None,
        },
    }
    page.add_init_script("window.__opened = []; window.open = (...args) => { window.__opened.push(args); return null }")
    page.route(re.compile(r"/api/updates$"), lambda route: route.fulfill(json=state))
    page.goto(base)
    dialog = page.get_by_role("alertdialog", name=re.compile("Dotrys v0.2.0 is available"))
    expect(dialog).to_be_visible(timeout=10000)
    page.screenshot(path="test-results/app-update-popup.png")
    dialog.get_by_role("button", name="Not now").click()
    expect(dialog).not_to_be_visible()

    # Dismissing hides the automatic prompt for this version, but the titlebar
    # and settings keep offering the update.
    titlebar_update = page.get_by_role("button", name=re.compile("Update available: Dotrys v0.2.0"))
    expect(titlebar_update).to_be_visible()
    page.reload()
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    expect(titlebar_update).to_be_visible()
    expect(dialog).not_to_be_visible()

    titlebar_update.click()
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name=re.compile("Download update")).click()
    expect(dialog).not_to_be_visible()
    assert page.evaluate("window.__opened[0]?.[0]") == release_url

    page.locator("header").get_by_role("button", name="Settings").click()
    settings = page.get_by_role("dialog", name=re.compile("Settings"))
    expect(settings.get_by_text("Dotrys app", exact=True)).to_be_visible()
    expect(settings.get_by_text("Installed v0.1.0", exact=False)).to_be_visible()
    expect(settings.get_by_text("latest v0.2.0", exact=False)).to_be_visible()
    expect(settings.get_by_role("button", name=re.compile("Update available: Dotrys v0.2.0"))).to_be_visible()
    page.screenshot(path="test-results/app-update-settings.png")
    page.keyboard.press("Escape")
    assert not errors, errors


def test_media_thumbnail_appears_with_a_file_fallback(live_app, http_source, browser_page):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for the media fixture")
    base, _config = live_app
    page, errors = browser_page
    dashboard = Dashboard(page)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    dashboard.new_download(http_source["url"] + "/watch", mode="Video / audio")
    media = page.locator("[data-job-id]").first
    expect(media.get_by_role("button", name="Show in folder")).to_be_visible(timeout=30000)
    thumbnail = media.locator("[data-thumbnail]")
    expect(thumbnail).to_be_visible(timeout=15000)
    page.wait_for_function(
        "document.querySelector('[data-thumbnail]')?.complete && document.querySelector('[data-thumbnail]')?.naturalWidth > 0"
    )
    assert thumbnail.evaluate("image => image.naturalWidth") > 0
    page.screenshot(path="test-results/media-thumbnail.png")

    play = media.get_by_role("button", name=re.compile("^Play "))
    expect(play).to_be_visible()
    play.click()
    expect(media.locator("video, audio")).to_be_visible()
    expect(media.get_by_role("link", name=re.compile("Save"))).to_be_visible()
    page.screenshot(path="test-results/media-row-player.png")

    dashboard.new_download(http_source["url"] + "/file")
    direct = page.locator("[data-job-id]").first
    expect(direct.get_by_role("button", name="Show in folder")).to_be_visible(timeout=15000)
    expect(direct.locator("[data-thumbnail]")).to_have_count(0)
    assert not errors, errors


def test_shortdrama_episode_picker(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    posts = []
    drama_url = "https://www.tiktok.com/shortdrama/episode/7720847348070519826/1"
    entries = [
        {"index": number, "title": f"Episode {number}", "url": f"https://example.com/drama/episode/{number}"}
        for number in (1, 2, 3)
    ]
    page.route(
        re.compile(r"/api/probe$"),
        lambda route: route.fulfill(
            json={
                "engine": "media",
                "title": "TikTok short drama 7720847348070519826",
                "extractor": "TikTok Short Drama",
                "collection": {
                    "kind": "tiktok-shortdrama",
                    "drama_id": "7720847348070519826",
                    "entries": entries,
                    "episode_count": 3,
                    "message": None,
                },
            }
        ),
    )

    def jobs_route(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": f"job-{len(posts)}"})
        else:
            route.continue_()

    page.route(re.compile(r"/api/jobs$"), jobs_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    dialog.get_by_label(re.compile("Download links")).fill(drama_url)
    # The short-drama link is detected automatically: no Inspect click needed.
    select_all = dialog.get_by_role("checkbox", name="Select all episodes")
    expect(select_all).to_be_visible(timeout=10000)
    expect(select_all).to_be_checked()
    select_all.click()
    expect(dialog.get_by_role("button", name=re.compile("Add to downloads"))).to_be_disabled()
    dialog.get_by_role("checkbox", name="Episode 2").click()
    page.screenshot(path="test-results/shortdrama-picker.png")
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(dialog).not_to_be_visible()
    assert len(posts) == 1
    assert posts[0]["url"] == "https://example.com/drama/episode/2"
    assert posts[0]["mode"] == "media"
    assert posts[0]["episode"] == 2
    assert posts[0]["collection_id"] == "7720847348070519826"
    assert posts[0]["collection_title"].startswith("TikTok short drama")
    assert not errors, errors


def test_bulk_actions_from_the_queue(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    dashboard = Dashboard(page)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    future = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    for number in (1, 2):
        dashboard.new_download(http_source["url"] + "/file", filename=f"bulk-{number}.bin", schedule=future)
    expect(page.locator("[data-job-id]")).to_have_count(2)

    page.get_by_role("button", name="Pause all downloads").click()
    expect(page.locator('[data-job-id][data-status="paused"]')).to_have_count(2)
    page.get_by_role("button", name="Resume all downloads").click()
    expect(page.locator('[data-job-id][data-status="queued"]')).to_have_count(2)
    page.get_by_role("button", name="Stop all downloads").click()
    stop = page.get_by_role("alertdialog", name=re.compile("Stop all downloads"))
    expect(stop).to_be_visible()
    stop.get_by_role("button", name="Stop all").click()
    expect(page.locator('[data-job-id][data-status="cancelled"]')).to_have_count(2)

    page.get_by_role("button", name="More bulk actions").click()
    page.get_by_role("menuitem", name="Delete all history").click()
    delete = page.get_by_role("alertdialog", name=re.compile("Delete download history"))
    expect(delete).to_be_visible()
    delete.get_by_role("button", name="Delete history").click()
    expect(page.locator("[data-job-id]")).to_have_count(0)
    expect(page.get_by_text("Good things are worth keeping.", exact=True)).to_be_visible()
    assert not errors, errors


def test_youtube_music_playlist_and_album_sync_to_collection(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    probes, posts = [], []
    playlist_id = "OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk"
    album_id = "OLAK5uy_lGWnZbqHcsUTWlW1HNYfa1NI7nfxA4L5A"
    entries = [
        {"index": number, "title": f"Track {number}", "url": f"https://www.youtube.com/watch?v=track{number:06d}"}
        for number in (1, 2, 3)
    ]
    album_url = "https://music.youtube.com/browse/MPREb_C47a03Gp5bm"

    def probe_route(route):
        payload = route.request.post_data_json
        probes.append(payload)
        album = "browse" in payload["url"]
        route.fulfill(
            json={
                "engine": "media",
                "title": "Album - SWAGUU (DELUXE)" if album else "A YouTube playlist",
                "extractor": "YouTube Music",
                "collection": {
                    "kind": "youtube-playlist",
                    "collection_id": album_id if album else playlist_id,
                    "entries": entries,
                    "episode_count": len(entries),
                    "message": None,
                },
            }
        )

    def jobs_route(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": f"job-{len(posts)}"})
        else:
            route.continue_()

    page.route(re.compile(r"/api/probe$"), probe_route)
    page.route(re.compile(r"/api/jobs$"), jobs_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    switch = dialog.get_by_role("switch", name="Include playlist")

    # A YouTube Music playlist syncs its full track list automatically.
    dialog.get_by_label(re.compile("Download links")).fill(
        "https://music.youtube.com/playlist?list=OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk"
    )
    expect(switch).to_be_checked()
    select_all = dialog.get_by_role("checkbox", name="Select all tracks")
    expect(select_all).to_be_visible(timeout=10000)
    expect(select_all).to_be_checked()
    for number in (1, 2, 3):
        expect(dialog.get_by_text(f"Track {number}", exact=True)).to_be_visible()
    assert probes[-1]["playlist"] is True
    page.screenshot(path="test-results/youtube-playlist-dialog.png")
    dialog.get_by_role("checkbox", name="Track 2").click()
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(dialog).not_to_be_visible()
    assert [post["url"] for post in posts] == [entries[0]["url"], entries[2]["url"]]
    for post, episode in zip(posts, (1, 3), strict=True):
        assert post["playlist"] is False
        assert post["collection_id"] == playlist_id
        assert post["collection_kind"] == "youtube-playlist"
        assert post["collection_title"] == "A YouTube playlist"
        assert post["episode"] == episode

    # Album browse links sync too, and turning Include playlist off saves one item.
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    switch = dialog.get_by_role("switch", name="Include playlist")
    dialog.get_by_label(re.compile("Download links")).fill(album_url)
    expect(switch).to_be_checked()
    expect(dialog.get_by_role("checkbox", name="Select all tracks")).to_be_visible(timeout=10000)
    assert probes[-1]["url"] == album_url
    assert probes[-1]["playlist"] is True
    switch.click()
    expect(switch).not_to_be_checked()
    expect(dialog.get_by_text("Turn on Include playlist", exact=False)).to_be_visible()
    expect(dialog.get_by_role("checkbox", name="Select all tracks")).to_have_count(0)
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(dialog).not_to_be_visible()
    assert len(posts) == 3
    assert posts[-1]["url"] == album_url
    assert posts[-1]["playlist"] is False
    assert posts[-1].get("collection_id") is None

    # A single track link is not a playlist and keeps the toggle off.
    probe_count = len(probes)
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    switch = dialog.get_by_role("switch", name="Include playlist")
    dialog.get_by_label(re.compile("Download links")).fill(
        "https://music.youtube.com/watch?v=4tkyZ2ye1_c"
    )
    expect(switch).not_to_be_checked()
    expect(dialog.get_by_text("Playlist or album detected", exact=False)).to_have_count(0)
    page.wait_for_timeout(600)
    assert len(probes) == probe_count
    assert not errors, errors


def test_youtube_playlist_submit_expands_before_queueing(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    probes, posts = [], []
    collection_id = "OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk"
    entries = [
        {"index": 1, "title": "First track", "url": "https://www.youtube.com/watch?v=track000001"},
        {"index": 2, "title": "Second track", "url": "https://www.youtube.com/watch?v=track000002"},
    ]
    page.route(
        re.compile(r"/api/probe$"),
        lambda route: (
            probes.append(route.request.post_data_json),
            route.fulfill(
                json={
                    "engine": "media",
                    "title": "Direct submit playlist",
                    "extractor": "YouTube Music",
                    "collection": {
                        "kind": "youtube-playlist",
                        "collection_id": collection_id,
                        "entries": entries,
                        "episode_count": 2,
                        "message": None,
                    },
                }
            ),
        ),
    )

    def jobs_route(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": f"job-{len(posts)}"})
        else:
            route.continue_()

    page.route(re.compile(r"/api/jobs$"), jobs_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    dialog.get_by_label(re.compile("Download links")).fill(
        "https://music.youtube.com/playlist?list=OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk"
    )
    # Deliberately submit before the automatic sync settles.
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(page.get_by_text("2 downloads added to your queue.", exact=True)).to_be_visible(timeout=15000)
    assert [post["url"] for post in posts] == [entry["url"] for entry in entries]
    assert all(post["playlist"] is False for post in posts)
    assert all(post["collection_id"] == collection_id for post in posts)
    assert all(post["collection_kind"] == "youtube-playlist" for post in posts)
    assert all(post["collection_title"] == "Direct submit playlist" for post in posts)
    assert [post["episode"] for post in posts] == [1, 2]
    assert any(probe["playlist"] is True for probe in probes)
    expect(dialog).not_to_be_visible()
    assert not errors, errors


def test_discover_windows_autoload_scroll_and_hide_downloaded(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page

    def tiktok_items(start):
        return [
            {
                "id": str(7700000000000000000 + number),
                "title": f"TikTok result {number}",
                "episode_count": 10,
                "free": True,
                "url": f"https://www.tiktok.com/shortdrama/{7700000000000000000 + number}",
                "thumbnail": "/brand/dotrys-mark.svg",
            }
            for number in range(start, start + 12)
        ]

    def youtube_items(start):
        return [
            {
                "title": f"YouTube result {number}",
                "url": f"https://www.youtube.com/watch?v=video{number:04d}&pp=fixture",
                "channel": "Dotrys Fixture",
                "duration": 60,
                "view_count": 100,
                "kind": "video",
                "thumbnail": "/brand/dotrys-mark.svg",
            }
            for number in range(start, start + 12)
        ]

    def tiktok_route(route):
        offset = int(parse_qs(urlsplit(route.request.url).query).get("offset", ["0"])[0])
        route.fulfill(json={"dramas": tiktok_items(offset + 1), "note": None, "offset": offset,
                            "next_offset": offset + 12, "has_more": offset < 24, "total": 36})

    def youtube_route(route):
        offset = int(parse_qs(urlsplit(route.request.url).query).get("offset", ["0"])[0])
        route.fulfill(json={"videos": youtube_items(offset + 1), "note": None, "offset": offset,
                            "next_offset": offset + 12, "has_more": offset < 24})

    page.route(re.compile(r"/api/discover/tiktok"), tiktok_route)
    page.route(re.compile(r"/api/discover/youtube"), youtube_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    future = (datetime.now() + timedelta(days=1)).astimezone().isoformat()
    page.evaluate(
        """async (jobs) => {
            for (const body of jobs) {
                await fetch('/api/jobs', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json', 'X-Dotrys-Client': 'dotrys'},
                    body: JSON.stringify(body),
                })
            }
        }""",
        [
            {
                "url": f"https://www.tiktok.com/shortdrama/{7700000000000000001}",
                "scheduled_at": future,
                "collection_id": str(7700000000000000001),
                "collection_title": "Downloaded drama",
                "episode": 1,
            },
            {"url": "https://youtu.be/video0001", "scheduled_at": future},
        ],
    )
    page.get_by_role("button", name="TikTok dramas").click()
    discover = page.get_by_role("dialog", name=re.compile("Discover"))
    expect(discover).to_be_visible()
    # The first chunk loads automatically, downloaded drama 1 is hidden, and artwork renders.
    expect(discover.get_by_text("TikTok result 2", exact=True)).to_be_visible(timeout=15000)
    expect(discover.get_by_text("TikTok result 1", exact=True)).not_to_be_visible()
    expect(discover.locator("[data-result-thumbnail]").first).to_be_visible()
    # Scrolling near the end appends the next chunk.
    discover.get_by_test_id("tiktok-results").evaluate("el => { el.scrollTop = el.scrollHeight }")
    expect(discover.get_by_text("TikTok result 13", exact=True)).to_be_visible(timeout=15000)

    discover.get_by_role("tab", name=re.compile("YouTube")).click()
    expect(discover.get_by_text("YouTube result 2", exact=True)).to_be_visible(timeout=15000)
    expect(discover.get_by_text("YouTube result 1", exact=True)).not_to_be_visible()
    expect(discover.locator("[data-result-thumbnail]").first).to_be_visible()
    discover.get_by_test_id("youtube-results").evaluate("el => { el.scrollTop = el.scrollHeight }")
    expect(discover.get_by_text("YouTube result 13", exact=True)).to_be_visible(timeout=15000)
    page.keyboard.press("Escape")
    assert not errors, errors


def test_slow_tiktok_catalog_load_is_not_aborted_by_browser_timeout(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page

    def slow_catalog(route):
        # Browsing the real TikTok catalog starts a headless browser and can take
        # more than 20 seconds; the renderer must wait for the backend budget.
        time.sleep(21)
        route.fulfill(
            json={
                "dramas": [
                    {
                        "id": "7700000000000000099",
                        "title": "Slow catalog drama",
                        "episode_count": 4,
                        "free": True,
                        "url": "https://www.tiktok.com/shortdrama/7700000000000000099",
                        "thumbnail": None,
                    }
                ],
                "note": None,
                "offset": 0,
                "next_offset": 1,
                "has_more": False,
            }
        )

    page.route(re.compile(r"/api/discover/tiktok"), slow_catalog)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name="TikTok dramas").click()
    discover = page.get_by_role("dialog", name=re.compile("Discover"))
    expect(discover).to_be_visible()
    expect(discover.get_by_text("Slow catalog drama", exact=True)).to_be_visible(timeout=30000)
    expect(discover.get_by_text("The request timed out", exact=False)).to_have_count(0)
    page.keyboard.press("Escape")
    assert not errors, errors


def test_discover_download_buttons_queue_without_closing(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    posts = []
    page.route(
        re.compile(r"/api/discover/tiktok"),
        lambda route: route.fulfill(
            json={
                "dramas": [
                    {
                        "id": "7720847348070519826",
                        "title": "Queue me drama",
                        "episode_count": 2,
                        "free": True,
                        "url": "https://www.tiktok.com/shortdrama/7720847348070519826",
                        "thumbnail": "/brand/dotrys-mark.svg",
                    }
                ],
                "note": None,
                "offset": 0,
                "next_offset": 1,
                "has_more": False,
            }
        ),
    )
    page.route(
        re.compile(r"/api/discover/youtube"),
        lambda route: route.fulfill(
            json={
                "videos": [
                    {
                        "title": "Queue me video",
                        "url": "https://www.youtube.com/watch?v=queue00001",
                        "channel": "Dotrys Fixture",
                        "duration": 60,
                        "view_count": 100,
                        "kind": "video",
                        "thumbnail": "/brand/dotrys-mark.svg",
                    }
                ],
                "note": None,
                "offset": 0,
                "next_offset": 1,
                "has_more": False,
            }
        ),
    )
    page.route(
        re.compile(r"/api/probe$"),
        lambda route: route.fulfill(
            json={
                "engine": "media",
                "title": "Queue me drama",
                "extractor": "TikTok Short Drama",
                "collection": {
                    "kind": "tiktok-shortdrama",
                    "drama_id": "7720847348070519826",
                    "entries": [
                        {"index": 1, "title": "Episode 1", "url": "https://www.tiktok.com/@creator/video/7000000000000000001"},
                        {"index": 2, "title": "Episode 2", "url": "https://www.tiktok.com/@creator/video/7000000000000000002"},
                    ],
                    "episode_count": 2,
                    "message": None,
                },
            }
        ),
    )

    def jobs_route(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": f"job-{len(posts)}"})
        else:
            route.continue_()

    page.route(re.compile(r"/api/jobs$"), jobs_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name="TikTok dramas").click()
    discover = page.get_by_role("dialog", name=re.compile("Discover"))
    drama = discover.locator('[data-slot="item"]').filter(has_text="Queue me drama")
    expect(drama).to_be_visible(timeout=15000)
    drama.get_by_role("button", name=re.compile("Download")).click()
    expect(page.get_by_text("2 episodes added to the queue.", exact=True)).to_be_visible(timeout=15000)
    assert len(posts) == 2
    assert posts[0]["collection_id"] == "7720847348070519826"
    assert posts[0]["episode"] == 1
    expect(discover).to_be_visible()

    discover.get_by_role("tab", name=re.compile("YouTube")).click()
    video = discover.locator('[data-slot="item"]').filter(has_text="Queue me video")
    expect(video).to_be_visible(timeout=15000)
    video.get_by_role("button", name=re.compile("Download")).click()
    expect(page.get_by_text("Video added to the queue.", exact=True)).to_be_visible(timeout=15000)
    assert len(posts) == 3
    assert posts[2]["url"] == "https://www.youtube.com/watch?v=queue00001"
    expect(discover).to_be_visible()
    page.keyboard.press("Escape")
    assert not errors, errors

def test_collection_grouping_and_detail(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    future = (datetime.now() + timedelta(days=1)).astimezone().isoformat()
    page.evaluate(
        """async (jobs) => {
            for (const body of jobs) {
                await fetch('/api/jobs', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json', 'X-Dotrys-Client': 'dotrys'},
                    body: JSON.stringify(body),
                })
            }
        }""",
        [
            {
                "url": f"{http_source['url']}/file?episode={episode}",
                "scheduled_at": future,
                "collection_id": "7720847348070519826",
                "collection_title": "Grouped Drama",
                "episode": episode,
            }
            for episode in (1, 2, 3)
        ],
    )
    group = page.locator("[data-group-id]")
    expect(group).to_have_count(1, timeout=10000)
    expect(group.get_by_text("Grouped Drama", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile("3 downloads · 1 group"))).to_be_visible()
    group.get_by_role("button", name=re.compile("Details")).click()
    dialog = page.get_by_role("dialog", name=re.compile("Grouped Drama"))
    expect(dialog).to_be_visible()
    expect(dialog.locator("[data-job-id]")).to_have_count(3)
    for episode in (1, 2, 3):
        expect(dialog.get_by_text(f"Episode {episode}", exact=True)).to_be_visible()
    page.screenshot(path="test-results/collection-detail.png")
    dialog.get_by_role("button", name="Close").click()
    expect(dialog).not_to_be_visible()
    page.get_by_role("searchbox", name="Search downloads").fill("no such drama")
    expect(page.get_by_text("No matches. A fresh search?", exact=True)).to_be_visible()
    assert not errors, errors


def test_youtube_collection_grouping_labels(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    future = (datetime.now() + timedelta(days=1)).astimezone().isoformat()
    page.evaluate(
        """async (jobs) => {
            for (const body of jobs) {
                await fetch('/api/jobs', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json', 'X-Dotrys-Client': 'dotrys'},
                    body: JSON.stringify(body),
                })
            }
        }""",
        [
            {
                "url": f"{http_source['url']}/file?track={track}",
                "scheduled_at": future,
                "collection_id": "OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk",
                "collection_kind": "youtube-playlist",
                "collection_title": "Grouped Album",
                "episode": track,
            }
            for track in (1, 2)
        ],
    )
    group = page.locator("[data-group-id]")
    expect(group).to_have_count(1, timeout=10000)
    expect(group.get_by_text("Grouped Album", exact=True)).to_be_visible()
    expect(group.get_by_text("Playlist collection", exact=True)).to_be_visible()
    expect(group.get_by_text("2 tracks", exact=True)).to_be_visible()
    group.get_by_role("button", name=re.compile("Details")).click()
    dialog = page.get_by_role("dialog", name=re.compile("Grouped Album"))
    expect(dialog).to_be_visible()
    expect(dialog.get_by_text("One collection, every track", exact=True)).to_be_visible()
    expect(dialog.get_by_text("2 tracks", exact=True)).to_be_visible()
    expect(dialog.get_by_text("Shared track folder", exact=True)).to_be_visible()
    expect(dialog.locator("[data-job-id]")).to_have_count(2)
    for track in (1, 2):
        expect(dialog.get_by_text(f"Track {track}", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    expect(dialog).not_to_be_visible()
    assert not errors, errors


def test_cookie_settings_save_and_remove(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    cookie = "# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\tbrowser-secret\n"
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.locator("header").get_by_role("button", name="Settings").click()
    expect(page.get_by_role("dialog", name=re.compile("Settings"))).to_be_visible()
    section = page.get_by_test_id("cookies-section")
    expect(section.get_by_text("Not configured", exact=True)).to_be_visible()
    field = section.get_by_label(re.compile("Paste Netscape cookies"))
    field.fill(cookie)
    section.get_by_role("button", name="Save cookies").click()
    expect(section.get_by_text("Saved locally", exact=True)).to_be_visible(timeout=10000)
    expect(field).to_have_value("")
    expect(section.get_by_text("tiktok.com", exact=True)).to_be_visible()
    field.fill("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tbrowser-youtube\n")
    section.get_by_role("button", name="Save cookies").click()
    expect(section.get_by_text("youtube.com", exact=True)).to_be_visible(timeout=10000)
    expect(section.get_by_text("tiktok.com", exact=True)).to_be_visible()
    section.get_by_role("button", name="How to get cookies").click()
    expect(section.get_by_text("Sign in to YouTube", exact=False)).to_be_visible()
    section.get_by_role("button", name="Remove saved cookies").click()
    expect(section.get_by_text("Not configured", exact=True)).to_be_visible(timeout=10000)
    page.keyboard.press("Escape")
    assert not errors, errors


def test_failed_youtube_bot_check_offers_cookie_settings(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    now = datetime.now().astimezone().isoformat()
    job = {
        "id": "botjob1234567890",
        "url": "https://www.youtube.com/watch?v=abcdefghijk",
        "mode": "media",
        "quality": "best",
        "playlist": False,
        "subtitles": False,
        "filename": None,
        "rate_limit": None,
        "priority": 0,
        "scheduled_at": None,
        "status": "failed",
        "title": "A YouTube video",
        "downloaded": 0,
        "total": None,
        "speed": 0,
        "eta": None,
        "error": "ERROR: [youtube] abcdefghijk: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies for the authentication.",
        "engine": "media",
        "current_item": None,
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    page.route(re.compile(r"/api/jobs$"), lambda route: route.fulfill(json=[job]) if route.request.method == "GET" else route.continue_())
    page.goto(base)
    expect(page.get_by_text("A YouTube video", exact=True)).to_be_visible()
    page.get_by_role("button", name="Add site cookies").click()
    expect(page.get_by_role("dialog", name=re.compile("Settings"))).to_be_visible()
    expect(page.get_by_test_id("cookies-section")).to_be_visible()
    page.keyboard.press("Escape")
    assert not errors, errors


def test_shortdrama_submit_expands_before_queueing(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    posts = []
    page.route(
        re.compile(r"/api/probe$"),
        lambda route: route.fulfill(
            json={
                "engine": "media",
                "title": "Direct submit drama",
                "extractor": "TikTok Short Drama",
                "collection": {
                    "kind": "tiktok-shortdrama",
                    "drama_id": "7720847348070519826",
                    "entries": [
                        {"index": 1, "title": "Episode 1", "url": "https://www.tiktok.com/@creator/video/7000000000000000001"},
                        {"index": 2, "title": "Episode 2", "url": "https://www.tiktok.com/@creator/video/7000000000000000002"},
                    ],
                    "episode_count": 2,
                    "message": None,
                },
            }
        ),
    )

    def jobs_route(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": f"job-{len(posts)}"})
        else:
            route.continue_()

    page.route(re.compile(r"/api/jobs$"), jobs_route)
    page.goto(base)
    expect(page.get_by_text("Local engine connected", exact=True).first).to_be_visible()
    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    dialog.get_by_label(re.compile("Download links")).fill(
        "https://www.tiktok.com/shortdrama/episode/7720847348070519826/1"
    )
    # Deliberately submit before the automatic Inspect settles.
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(page.get_by_text("2 downloads added to your queue.", exact=True)).to_be_visible(timeout=15000)
    assert [post["url"] for post in posts] == [
        "https://www.tiktok.com/@creator/video/7000000000000000001",
        "https://www.tiktok.com/@creator/video/7000000000000000002",
    ]
    assert all(post["collection_id"] == "7720847348070519826" for post in posts)
    expect(dialog).not_to_be_visible()
    assert not errors, errors


def test_search_fields_do_not_blank_the_app(live_app, browser_page):
    base, _config = live_app
    page, errors = browser_page
    page.goto(base)
    expect(page.get_by_role("heading", name=re.compile("Your downloads"))).to_be_visible()
    page.get_by_role("button", name=re.compile("Search anything")).click()
    expect(page.get_by_role("dialog", name="Quick actions")).to_be_visible()
    page.keyboard.press("Escape")
    search = page.get_by_role("searchbox", name="Search downloads")
    search.click()
    search.fill("abc")
    expect(page.get_by_role("heading", name=re.compile("Your downloads"))).to_be_visible()
    assert page.locator("#root").inner_text().strip()
    assert not errors, errors


def test_mobile_layout_and_download(live_app, http_source, browser_page):
    base, _config = live_app
    page, errors = browser_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base)
    expect(page.get_by_role("heading", name=re.compile("Your downloads"))).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile horizontal overflow"
    page.set_viewport_size({"width": 390, "height": 600})
    titlebar = page.locator(".titlebar-drag")
    before = titlebar.bounding_box()
    page.locator("#workspace-scroll").evaluate("el => { el.scrollTop = el.scrollHeight }")
    after = titlebar.bounding_box()
    assert before and after and before["y"] == after["y"], "Titlebar scrolled with the content"
    assert page.evaluate("window.scrollY") == 0

    page.get_by_role("button", name="Toggle navigation").click()
    expect(page.get_by_role("dialog", name=re.compile("Sidebar"))).to_be_visible()
    page.screenshot(path="test-results/mobile-sidebar.png", full_page=True)
    page.keyboard.press("Escape")

    page.get_by_role("button", name=re.compile("New download")).first.click()
    dialog = page.get_by_role("dialog", name=re.compile("New download"))
    expect(dialog).to_be_visible()
    dialog.get_by_label(re.compile("Download links")).fill(http_source["url"] + "/file")
    page.screenshot(path="test-results/mobile-dialog.png", full_page=True)
    dialog.get_by_role("button", name=re.compile("Add to downloads")).click()
    expect(dialog).not_to_be_visible()
    expect(page.get_by_role("button", name="Show in folder")).to_be_visible(timeout=15000)
    expect(page.get_by_role("link", name=re.compile("Save"))).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Populated mobile horizontal overflow"
    page.screenshot(path="test-results/mobile-populated.png", full_page=True)

    page.locator("header").get_by_role("button", name="Settings").click()
    expect(page.get_by_role("dialog", name=re.compile("Settings"))).to_be_visible()
    page.keyboard.press("Escape")
    assert not errors, errors
