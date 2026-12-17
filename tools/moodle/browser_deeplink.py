"""Open the deep linking picker in a real Chrome and hand a choice back to Moodle.

drive_deeplink.py proves the protocol with httpx. This checks the part only a browser
decides: that the picker renders inside the window Moodle opens for content selection, that
an instructor can click a question there, and that Moodle accepts what the click posts back.

    uv run --with playwright python browser_deeplink.py --typeid 8 --question "Unknown A"

Moodle 5 renders the activity settings form with JavaScript and no longer supports building
an External tool instance without a course tool, so the teacher's final "Save" is not driven
here. What that step writes is `instructorcustomparameters`, and Moodle's own return page
prints the value it will write -- this script reports it.
"""

import argparse
import sys

from playwright.sync_api import sync_playwright

# Moodle's own "Select content" button posts exactly this. Driving the button itself would
# mean going through the activity chooser, which is JavaScript all the way down; the form it
# submits is the stable part.
SELECTION_FORM = """(args) => {
  const form = document.createElement('form');
  form.method = 'POST';
  form.action = '/mod/lti/contentitem.php';
  const fields = {course: args.course, id: args.typeid, title: args.title,
                  text: '', sesskey: M.cfg.sesskey};
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = name;
    input.value = value;
    form.appendChild(input);
  }
  document.body.appendChild(form);
  form.submit();
}"""


def sign_in(page, moodle: str, user: str, password: str) -> bool:
    """Log a user into Moodle.

    Args:
        page: The Playwright page.
        moodle: Moodle's base URL.
        user: Username.
        password: Password.

    Returns:
        True if the login worked.
    """
    page.goto(f"{moodle}/login/index.php", wait_until="domcontentloaded")
    page.fill("#username", user)
    page.fill("#password", password)
    page.click("#loginbtn")
    page.wait_for_load_state("domcontentloaded")
    return "login" not in page.url


def main() -> int:
    """Drive the picker in Chrome and report what Moodle made of the choice.

    Returns:
        0 when Moodle accepted the response, 1 otherwise.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--moodle", default="http://localhost:8080")
    parser.add_argument("--tool", default="http://localhost:5173")
    parser.add_argument("--user", default="teacher1")
    parser.add_argument("--password", default="Password1!")
    parser.add_argument("--course", default="2")
    parser.add_argument("--typeid", required=True, help="The LTI tool type id")
    parser.add_argument(
        "--question",
        default=None,
        help="Part of the title to pick. Omitted, picks the whole question list.",
    )
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()

    with sync_playwright() as play:
        browser = play.chromium.launch(channel="chrome", headless=not args.headed)
        page = browser.new_context(viewport={"width": 1000, "height": 700}).new_page()
        errors: list[str] = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        print(f"[1] Logging into Moodle as {args.user}", flush=True)
        if not sign_in(page, args.moodle, args.user, args.password):
            print("    FAILED: Moodle rejected the login", file=sys.stderr)
            return 1

        print("[2] Asking Moodle to select content for the tool", flush=True)
        page.goto(f"{args.moodle}/course/view.php?id={args.course}", wait_until="domcontentloaded")
        page.evaluate(
            SELECTION_FORM,
            {"course": args.course, "typeid": args.typeid, "title": "ChemFlux-X"},
        )
        page.wait_for_timeout(9000)
        print(f"    landed at {page.url}")
        if "#/deeplink" not in page.url:
            print("    FAILED: expected the picker. Is lti_contentitem on?", file=sys.stderr)
            return 1

        print("[3] What the instructor is offered", flush=True)
        choices = page.eval_on_selector_all(
            ".deeplink-choices button", "els => els.map(e => e.textContent.trim())"
        )
        for choice in choices:
            print(f"    - {choice}")
        if errors:
            print(f"    FAILED: the page errored: {errors[0]}", file=sys.stderr)
            return 1
        if not choices:
            print("    FAILED: the picker rendered nothing", file=sys.stderr)
            return 1
        page.screenshot(path="browser_deeplink.png")
        print("    screenshot: browser_deeplink.png")

        wanted = args.question or "The whole question list"
        print(f"[4] Clicking {wanted!r}", flush=True)
        page.get_by_role("button", name=wanted).first.click()
        page.wait_for_timeout(8000)

        print("[5] What Moodle said", flush=True)
        print(f"    now at {page.url.split('?')[0]}")
        body = page.inner_text("body")
        if "Successfully fetched tool configuration" not in body:
            print(f"    FAILED: {body[:400]}", file=sys.stderr)
            return 1
        print("    Successfully fetched tool configuration from the selected content.")
        # The values Moodle will write into the activity when the teacher saves it.
        settings = page.evaluate(
            "() => (document.documentElement.innerHTML.match"
            "(/instructorcustomparameters\\\\?[\"']?:\\\\?[\"']([^\"'\\\\]*)/) || [])[1] || ''"
        )
        print(f"    instructorcustomparameters it will write: {settings!r}")
        if args.question and "question_id=" not in settings:
            print("    FAILED: no question id in what Moodle will save", file=sys.stderr)
            return 1

        browser.close()

    print("\nDEEP LINK OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
