"""Drive a real LTI 1.3 launch from a real Moodle, and report what each hop did.

This is not a unit test. It logs into Moodle as a real user, opens the External tool
activity, and follows every redirect of the launch by hand so that each hop can be printed.
What it proves that `backend/tests/integration/test_lti_launch.py` cannot: that Moodle's
reading of the specification and ours agree. The fake platform in that test file agrees with
us by construction, because we wrote both halves.

It ends by printing the claims Moodle actually sent and probing the instructor gate, so a
run is a record of what the platform said as well as whether the launch worked.

    python drive_launch.py --user student1 --cmid 2
    python drive_launch.py --user teacher1 --cmid 2

What it cannot check: whether a browser keeps the session cookie. Use browser_launch.py for
that. See ../../docs/lti-testing.md.
"""

import argparse
import base64
import html
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

import httpx

FORM = re.compile(r"<form\b(.*?)</form>", re.I | re.S)
FORM_ACTION = re.compile(r'<form[^>]*action="([^"]+)"', re.I)
HIDDEN_INPUT = re.compile(r'<input[^>]*type="hidden"[^>]*>', re.I)
ATTR = re.compile(r'(\w+)="([^"]*)"')
ERROR_BOX = re.compile(
    r'<div[^>]*class="[^"]*(?:alert|errorbox|errormessage)[^"]*"[^>]*>(.*?)</div>',
    re.I | re.S,
)
TAGS = re.compile(r"<[^>]+>")

REDIRECTS = (301, 302, 303, 307, 308)


def hidden_fields(page: str) -> dict[str, str]:
    """Every hidden input in a page, as a dict.

    Args:
        page: The page source.

    Returns:
        Field name to value, HTML entities resolved.
    """
    fields = {}
    for tag in HIDDEN_INPUT.findall(page):
        attrs = dict(ATTR.findall(tag))
        if "name" in attrs:
            # Attribute values are HTML-escaped in the source: Moodle writes
            # lti_message_hint as {&quot;cmid&quot;:2,...}. A browser unescapes it before
            # POSTing, and Moodle's auth.php json_decodes it. Post the escaped form and the
            # decode returns null, so there is no launch id, and Moodle answers with a bare
            # "Invalid request" that names nothing.
            fields[html.unescape(attrs["name"])] = html.unescape(attrs.get("value", ""))
    return fields


def form_action(page: str) -> str | None:
    """The action URL of the first form on a page.

    Args:
        page: The page source.

    Returns:
        The action, or None if there is no form.
    """
    found = FORM_ACTION.search(page)
    return html.unescape(found.group(1)) if found else None


def forms(page: str) -> list[tuple[str, dict[str, str]]]:
    """Every form on a page, as (action, hidden fields).

    Args:
        page: The page source.

    Returns:
        One pair per form, in document order.
    """
    found = []
    for body in FORM.findall(page):
        action = FORM_ACTION.search("<form" + body)
        if action:
            found.append((html.unescape(action.group(1)), hidden_fields(body)))
    return found


def launch_form(page: str, tool: str) -> tuple[str, dict[str, str]] | None:
    """The form that starts the LTI launch, ignoring any other form on the page.

    An activity page rendered for a teacher also carries Moodle's edit-mode form, and that
    one comes first in the source, so "the first form on the page" is the wrong rule and
    sends the teacher's launch to Moodle's own editmode.php.

    Args:
        page: The page source.
        tool: The tool's base URL, which the launch form posts to.

    Returns:
        The action and hidden fields of the launch form, or None if there is none.
    """
    for action, fields in forms(page):
        if "lti_message_hint" in fields or action.startswith(tool):
            return action, fields
    return None


def moodle_errors(page: str) -> list[str]:
    """The text of every error box on a Moodle page.

    Args:
        page: The page source.

    Returns:
        One cleaned-up string per error box, longest first, duplicates removed, at most
        five. Moodle's own stack trace is usually the most useful of them.
    """
    seen: list[str] = []
    for box in ERROR_BOX.findall(page):
        text = " ".join(TAGS.sub(" ", box).split())
        if text and text not in seen:
            seen.append(text)
    return sorted(seen, key=len, reverse=True)[:5]


def claims_of(id_token: str) -> dict:
    """The payload of a JWT, without verifying it.

    The tool verifies the signature; this is only for printing what arrived.

    Args:
        id_token: The compact JWT.

    Returns:
        The decoded payload.
    """
    body = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def step(number: int, what: str) -> None:
    """Print a numbered step heading.

    Args:
        number: Step number.
        what: What is being done.
    """
    print(f"\n[{number}] {what}", flush=True)


def main() -> int:
    """Run the launch.

    Returns:
        0 if the launch ended in a usable session, 1 otherwise.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--moodle", default="http://localhost:8080")
    parser.add_argument("--tool", default="http://localhost:5173")
    parser.add_argument("--user", default="student1")
    parser.add_argument("--password", default="Password1!")
    parser.add_argument(
        "--structure",
        default="CCO",
        help="The SMILES to submit in step 10. Any answer produces a score, right or wrong, "
        "and the score is what gets passed back.",
    )
    parser.add_argument(
        "--cmid",
        default=None,
        help="Course module id of the External tool activity. Given, it skips the search "
        "through the course list, which Moodle 5 renders with JavaScript that httpx will "
        "not run. setup_lti.php prints the id when it creates the activity.",
    )
    args = parser.parse_args()

    client = httpx.Client(follow_redirects=False, timeout=30.0)

    step(1, f"Logging into Moodle as {args.user}")
    page = client.get(f"{args.moodle}/login/index.php")
    token = hidden_fields(page.text).get("logintoken", "")
    login = client.post(
        f"{args.moodle}/login/index.php",
        data={"username": args.user, "password": args.password, "logintoken": token},
        follow_redirects=True,
    )
    if "loginerrors" in login.text or "Invalid login" in login.text:
        print("    FAILED: Moodle rejected the login", file=sys.stderr)
        return 1
    print(f"    ok, session cookies: {sorted(client.cookies.keys())}")

    step(2, "Finding the External tool activity")
    if args.cmid:
        cmid = args.cmid
        print(f"    using cmid {cmid} (given on the command line)")
    else:
        courses = client.get(f"{args.moodle}/my/courses.php", follow_redirects=True)
        course_link = re.search(r"/course/view\.php\?id=(\d+)", courses.text)
        if not course_link:
            print("    FAILED: no course found for this user. Pass --cmid.", file=sys.stderr)
            return 1
        course_id = course_link.group(1)
        course = client.get(f"{args.moodle}/course/view.php?id={course_id}", follow_redirects=True)
        found_cm = re.search(r"/mod/lti/view\.php\?id=(\d+)", course.text)
        if not found_cm:
            print("    FAILED: no LTI activity in the course", file=sys.stderr)
            return 1
        cmid = found_cm.group(1)
        print(f"    course {course_id}, activity cmid {cmid}")

    step(3, "Opening the activity (Moodle builds the launch)")
    view = client.get(f"{args.moodle}/mod/lti/view.php?id={cmid}", follow_redirects=True)
    found = launch_form(view.text, args.tool)
    if not found:
        # Some launch containers put the launch in an iframe pointing at launch.php.
        frame = re.search(r'src="([^"]*launch\.php[^"]*)"', view.text)
        if not frame:
            print("    FAILED: no launch form or frame on the activity page", file=sys.stderr)
            for message in moodle_errors(view.text):
                print(f"    Moodle says: {message}", file=sys.stderr)
            return 1
        url = html.unescape(frame.group(1))
        view = client.get(
            url if url.startswith("http") else args.moodle + url, follow_redirects=True
        )
        found = launch_form(view.text, args.tool)
        if not found:
            print("    FAILED: the launch frame has no launch form", file=sys.stderr)
            return 1
    action, fields = found
    print(f"    Moodle posts to: {action}")
    print(f"    fields: {sorted(fields)}")

    step(4, "POSTing the OIDC login initiation to the tool")
    initiation = client.post(action, data=fields, follow_redirects=False)
    location = initiation.headers.get("location", "(no location)")
    print(f"    {initiation.status_code}")
    print(f"    location: {location}")
    for key, values in sorted(parse_qs(urlsplit(location).query).items()):
        print(f"      {key} = {values[0]}")
    if initiation.status_code not in REDIRECTS:
        print("    FAILED: expected a redirect to Moodle's auth endpoint", file=sys.stderr)
        print(f"    body: {initiation.text[:500]}", file=sys.stderr)
        return 1

    step(5, "Following to Moodle's auth endpoint")
    auth = client.get(initiation.headers["location"], follow_redirects=True)
    action = form_action(auth.text)
    fields = hidden_fields(auth.text)
    if not action or "id_token" not in fields:
        print("    FAILED: Moodle did not return a signed id_token", file=sys.stderr)
        for message in moodle_errors(auth.text):
            print(f"    Moodle says: {message}", file=sys.stderr)
        return 1
    print(f"    Moodle posts the id_token to: {action}")

    step(6, "POSTing the launch to the tool")
    launch = client.post(action, data=fields, follow_redirects=False)
    print(f"    {launch.status_code}")
    if launch.status_code != 303:
        print(f"    FAILED: {launch.text[:600]}", file=sys.stderr)
        return 1
    print(f"    redirect to: {launch.headers.get('location')}")
    cookies = launch.headers.get_list("set-cookie")
    print(f"    set-cookie: {cookies}")
    if not any("chemflux_session" in c for c in cookies):
        print("    FAILED: no session cookie was set", file=sys.stderr)
        return 1

    step(7, "Using the session: GET /api/me")
    jar = httpx.Cookies()
    for raw in cookies:
        name, _, rest = raw.partition("=")
        jar.set(name.strip(), rest.split(";")[0])
    me = httpx.get(f"{args.tool}/api/me", cookies=jar, timeout=30.0)
    print(f"    {me.status_code} {me.text[:300]}")
    if me.status_code != 200:
        return 1

    step(8, "What Moodle actually claimed")
    claims = claims_of(fields["id_token"])
    interesting = ("iss", "aud", "sub", "name", "email", "nonce")
    prefixes = (
        "https://purl.imsglobal.org/spec/lti/claim/",
        # The AGS endpoint claim, which is what grade passback needs. It is absent unless
        # the activity itself has grades switched on.
        "https://purl.imsglobal.org/spec/lti-ags/claim/",
    )
    for key in sorted(claims):
        if key.startswith(prefixes) or key in interesting:
            print(f"    {key.rsplit('/', 1)[-1]}: {json.dumps(claims[key])[:300]}")
    if not any(key.startswith(prefixes[1]) for key in claims):
        print("    (no AGS claim: the activity has grades off, so no score can be posted)")

    step(9, "The instructor gate: POST /api/questions")
    created = httpx.post(
        f"{args.tool}/api/questions",
        cookies=jar,
        json={"title": f"gate probe ({args.user})"},
        timeout=30.0,
    )
    # The body is deliberately incomplete. 403 means the gate refused this role; 422 means
    # it let the role through and the request failed validation afterwards, which is the
    # answer we want for an instructor without creating anything.
    verdict = {403: "refused", 422: "allowed through (body rejected, as intended)"}
    print(f"    {created.status_code} {verdict.get(created.status_code, 'unexpected')}")
    print(f"    {created.text[:200]}")

    step(10, "Grade passback: submit an attempt and see if the score reaches Moodle")
    questions = httpx.get(f"{args.tool}/api/questions", cookies=jar, timeout=30.0)
    if questions.status_code != 200 or not questions.json():
        print("    skipped: no question to answer", file=sys.stderr)
        return 0
    question_id = questions.json()[0]["id"]
    answer = httpx.post(
        f"{args.tool}/api/questions/{question_id}/attempts",
        cookies=jar,
        json={"structure": args.structure},
        timeout=60.0,
    )
    print(f"    POST attempt on question {question_id}: {answer.status_code}")
    if answer.status_code != 200:
        print(f"    FAILED: {answer.text[:400]}", file=sys.stderr)
        return 1
    result = answer.json()
    reported = result.get("grade_reported")
    said = {
        True: "yes, the platform accepted it",
        False: "NO, the platform refused it",
        None: "no gradebook to post to (dev login, grades off, or an instructor)",
    }
    print(f"    score {result['score']}  grade_reported: {said[reported]}")
    if reported is False:
        return 1

    print("\nLAUNCH OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
