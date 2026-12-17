"""Open the Moodle activity in a real Chrome and see whether the launch survives an iframe.

The httpx driver (drive_launch.py) proves the protocol. It cannot prove the part that only a
browser decides: whether Chrome keeps a `Secure; SameSite=None` session cookie that a
cross-site iframe sets over plain http, and whether the app inside the iframe can then use
it. That is what this script checks.

    uv run --with playwright python browser_launch.py --user student1 --cmid 2
"""

import argparse
import sys

from playwright.sync_api import sync_playwright


def main() -> int:
    """Drive the launch in Chrome and report what the iframe could do.

    Returns:
        0 if the app inside the iframe got an authenticated /api/me, 1 otherwise.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--moodle", default="http://localhost:8080")
    parser.add_argument("--tool", default="http://localhost:5173")
    parser.add_argument("--user", default="student1")
    parser.add_argument("--password", default="Password1!")
    parser.add_argument("--cmid", default="2")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()

    with sync_playwright() as play:
        browser = play.chromium.launch(channel="chrome", headless=not args.headed)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()

        console: list[str] = []
        page.on("console", lambda msg: console.append(f"{msg.type}: {msg.text}"))

        print(f"[1] Logging into Moodle as {args.user}", flush=True)
        page.goto(f"{args.moodle}/login/index.php", wait_until="domcontentloaded")
        page.fill("#username", args.user)
        page.fill("#password", args.password)
        page.click("#loginbtn")
        page.wait_for_load_state("domcontentloaded")
        if "login" in page.url:
            print("    FAILED: still on the login page", file=sys.stderr)
            return 1
        print(f"    landed on {page.url}")

        print(f"[2] Opening the activity (cmid {args.cmid})", flush=True)
        page.goto(f"{args.moodle}/mod/lti/view.php?id={args.cmid}", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)

        print("[3] Frames now in the page:", flush=True)
        for frame in page.frames:
            print(f"    {frame.url[:140]}")

        tool_frames = [f for f in page.frames if f.url.startswith(args.tool)]
        if not tool_frames:
            print("    FAILED: no frame reached the tool", file=sys.stderr)
            for line in console[-15:]:
                print(f"    console {line}", file=sys.stderr)
            return 1
        frame = tool_frames[-1]

        print("[4] Cookies Chrome kept for the tool origin:", flush=True)
        kept = [c for c in context.cookies(args.tool)]
        for cookie in kept:
            print(
                f"    {cookie['name']} secure={cookie['secure']} "
                f"sameSite={cookie.get('sameSite')} path={cookie['path']}"
            )
        if not any(c["name"] == "chemflux_session" for c in kept):
            print("    FAILED: Chrome did not keep the session cookie", file=sys.stderr)

        print("[5] /api/me from inside the iframe:", flush=True)
        result = frame.evaluate(
            """async () => {
                const r = await fetch('/api/me', { credentials: 'include' });
                return { status: r.status, body: (await r.text()).slice(0, 300) };
            }"""
        )
        print(f"    {result['status']} {result['body']}")

        page.screenshot(path="browser_launch.png", full_page=True)
        print("    screenshot: browser_launch.png")

        for line in console[-15:]:
            print(f"    console {line}")

        browser.close()
        return 0 if result["status"] == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
