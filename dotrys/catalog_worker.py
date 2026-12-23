"""Private subprocess for TikTok catalog browsing.

Playwright's sync API must own its thread/main context; FastAPI runs sync
endpoints in a worker thread, so the browser runs in a separate process and
returns only JSON drama cards.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from .collections import browser_cookies
from .discover import CATALOG_MAX, collect_drama_cards


def main() -> None:
    payload = json.load(sys.stdin)
    cookie_file = Path(payload["cookie_file"])
    cookies = browser_cookies(cookie_file)
    if not cookies:
        raise SystemExit("No TikTok cookies are configured. Add them in Settings.")
    executable = os.environ.get("DOTRYS_DISCOVERY_BROWSER") or None
    found: dict = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=executable)
        try:
            context = browser.new_context(
                locale="en-US",
                user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 Dotrys/0.1",
            )
            context.add_cookies(cookies)
            context.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in {"image", "media", "font"}
                else route.continue_(),
            )
            page = context.new_page()

            def on_response(response):
                if "tiktok.com" not in response.url or "/api/drama/" not in response.url:
                    return
                if "json" not in response.headers.get("content-type", ""):
                    return
                try:
                    collect_drama_cards(response.json(), found)
                except Exception:
                    pass

            page.on("response", on_response)
            page.goto("https://www.tiktok.com/shortdrama", wait_until="domcontentloaded", timeout=45_000)
            for _ in range(12):
                if found:
                    break
                page.wait_for_timeout(500)
            previous = len(found)
            stagnant = 0
            for _ in range(12):
                if len(found) >= CATALOG_MAX:
                    break
                page.evaluate(
                    """() => {
                        const nodes = [document.scrollingElement, ...document.querySelectorAll('*')];
                        for (const node of nodes) {
                            if (node && node.scrollHeight > node.clientHeight + 80) {
                                node.scrollTop = node.scrollHeight;
                            }
                        }
                    }"""
                )
                page.wait_for_timeout(1800)
                if len(found) == previous:
                    stagnant += 1
                    if stagnant >= 2:
                        break
                else:
                    stagnant = 0
                previous = len(found)
        finally:
            browser.close()
    print(json.dumps(sorted(found.values(), key=lambda item: item["title"].casefold()),
                     ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print(str(exc)[:1000], file=sys.stderr)
        raise SystemExit(1) from None
