"""Drive a deep linking round trip against a real Moodle, printing every hop.

Deep linking is the half of LTI that runs once, when a teacher adds the activity. Moodle
sends an LtiDeepLinkingRequest, the tool offers a picker, and the browser posts a signed
response back. This walks all of it with httpx:

    uv run python ../tools/moodle/drive_deeplink.py --question 1

What it cannot check is anything a browser decides -- the response goes back as a form POST
from inside Moodle's iframe. browser_launch.py is the script for that kind of question.
"""

import argparse
import html
import json
import re
import sys

import httpx

HIDDEN_INPUT = re.compile(r"<input[^>]*type=[\"']hidden[\"'][^>]*>", re.I)
ATTR = re.compile(r"([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*[\"']([^\"']*)[\"']")
FORM = re.compile(r"<form\b[^>]*>.*?</form>", re.I | re.S)
ACTION = re.compile(r"action=[\"']([^\"']+)[\"']", re.I)
SESSKEY = re.compile(r"[\"']sesskey[\"']\s*:\s*[\"']([^\"']+)[\"']")


def hidden_fields(page: str) -> dict[str, str]:
    """Every hidden input on a page, unescaped the way a browser would.

    Args:
        page: The HTML.

    Returns:
        Field names mapped to values.
    """
    fields = {}
    for tag in HIDDEN_INPUT.findall(page):
        attrs = dict(ATTR.findall(tag))
        if "name" in attrs:
            fields[html.unescape(attrs["name"])] = html.unescape(attrs.get("value", ""))
    return fields


def first_form(page: str, needle: str) -> tuple[str, dict[str, str]] | None:
    """The first form whose action contains `needle`, with its hidden fields.

    Args:
        page: The HTML.
        needle: A substring of the action URL to look for.

    Returns:
        The action and fields, or None.
    """
    for block in FORM.findall(page):
        action = ACTION.search(block)
        if action and needle in html.unescape(action.group(1)):
            return html.unescape(action.group(1)), hidden_fields(block)
    return None


def step(number: int, what: str) -> None:
    """Print a step heading.

    Args:
        number: Which step.
        what: What it does.
    """
    print(f"\n[{number}] {what}", flush=True)


def main() -> int:
    """Run the round trip.

    Returns:
        0 when Moodle accepted the response, 1 otherwise.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--moodle", default="http://localhost:8080")
    parser.add_argument("--tool", default="http://localhost:5173")
    parser.add_argument("--user", default="teacher1")
    parser.add_argument("--password", default="Password1!")
    parser.add_argument("--course", type=int, default=2)
    parser.add_argument("--typeid", type=int, required=True, help="The LTI tool type id")
    parser.add_argument(
        "--question",
        type=int,
        default=None,
        help="Which question the activity should open. Omitted, picks the question list.",
    )
    args = parser.parse_args()

    client = httpx.Client(follow_redirects=True, timeout=30.0)

    step(1, f"Logging into Moodle as {args.user}")
    page = client.get(f"{args.moodle}/login/index.php").text
    fields = hidden_fields(page) | {"username": args.user, "password": args.password}
    page = client.post(f"{args.moodle}/login/index.php", data=fields).text
    if "logout" not in page.lower():
        print("    FAILED: Moodle rejected the login", file=sys.stderr)
        return 1
    sesskey = SESSKEY.search(page)
    if not sesskey:
        print("    FAILED: could not read a sesskey", file=sys.stderr)
        return 1
    print(f"    ok, sesskey {sesskey.group(1)}")

    step(2, "Asking Moodle for the content-item selection (the 'Select content' button)")
    selection = client.post(
        f"{args.moodle}/mod/lti/contentitem.php",
        data={
            "course": args.course,
            "id": args.typeid,
            "title": "ChemFlux-X",
            "text": "",
            "sesskey": sesskey.group(1),
        },
    )
    found = first_form(selection.text, "/api/lti/login")
    if not found:
        print("    FAILED: no login form. Is lti_contentitem on for this tool?", file=sys.stderr)
        print(f"    {selection.text[:600]}", file=sys.stderr)
        return 1
    action, login_fields = found
    print(f"    Moodle posts to: {action}")
    print(f"    fields: {sorted(login_fields)}")

    step(3, "Through the OIDC hops to the tool")
    # Each hop by hand: Moodle answers the auth request with response_mode=form_post, which
    # is an HTML page carrying a form a browser submits. Following redirects is not enough.
    initiation = client.post(action, data=login_fields, follow_redirects=False)
    auth_url = initiation.headers.get("location", "")
    print(f"    tool redirects to: {auth_url.split('?')[0]}")
    if initiation.status_code not in (302, 303) or "auth.php" not in auth_url:
        print(
            f"    FAILED: expected a redirect to Moodle's auth endpoint, got "
            f"{initiation.status_code}",
            file=sys.stderr,
        )
        print(f"    {initiation.text[:500]}", file=sys.stderr)
        return 1

    authorised = client.get(auth_url, follow_redirects=False)
    posted = first_form(authorised.text, "/api/lti/launch")
    if not posted or "id_token" not in posted[1]:
        print("    FAILED: Moodle did not return a signed id_token", file=sys.stderr)
        print(f"    {authorised.text[:600]}", file=sys.stderr)
        return 1
    launch_action, launch_fields = posted
    claims = json.loads(_claims(launch_fields["id_token"]))
    message_claim = "https://purl.imsglobal.org/spec/lti/claim/message_type"
    print(f"    message_type: {claims.get(message_claim)}")
    dl = claims.get("https://purl.imsglobal.org/spec/lti-dl/claim/deep_linking_settings", {})
    print(f"    deep_link_return_url: {dl.get('deep_link_return_url')}")
    print(f"    accept_types: {dl.get('accept_types')}")
    print(f"    accept_multiple: {dl.get('accept_multiple')}")

    landing = client.post(launch_action, data=launch_fields, follow_redirects=False)
    print(f"    {landing.status_code} -> {landing.headers.get('location')}")
    if landing.status_code != 303:
        print(f"    FAILED: {landing.text[:600]}", file=sys.stderr)
        return 1
    if not str(landing.headers.get("location", "")).endswith("#/deeplink"):
        print("    FAILED: an instructor setting up should land on the picker", file=sys.stderr)
        return 1
    cookie = ""
    for raw in landing.headers.get_list("set-cookie"):
        if raw.startswith("chemflux_session="):
            cookie = raw.split("=", 1)[1].split(";")[0]
    if not cookie:
        print("    FAILED: no tool session cookie, so the launch did not land", file=sys.stderr)
        return 1
    print("    tool session cookie set, landed on the picker")

    step(4, f"Choosing question {args.question if args.question else '(the list)'}")
    chosen = httpx.post(
        f"{args.tool}/api/lti/deeplink",
        cookies={"chemflux_session": cookie},
        json={"question_id": args.question},
        timeout=30.0,
    )
    print(f"    {chosen.status_code}")
    if chosen.status_code != 200:
        print(f"    FAILED: {chosen.text[:400]}", file=sys.stderr)
        return 1
    body = chosen.json()
    print(f"    return_url: {body['return_url']}")
    payload = json.loads(_claims(body["jwt"]))
    items = payload.get("https://purl.imsglobal.org/spec/lti-dl/claim/content_items", [])
    print(f"    content_items: {json.dumps(items)}")

    step(5, "Posting the signed response back to Moodle")
    returned = client.post(body["return_url"], data={"JWT": body["jwt"]})
    print(f"    {returned.status_code}")
    text = returned.text
    for message in re.findall(r"<p[^>]*class=[\"'][^\"']*alert[^\"']*[\"'][^>]*>(.*?)</p>", text):
        print(f"    Moodle says: {re.sub('<[^>]+>', '', message).strip()}")
    if "question_id" not in text:
        print("    FAILED: Moodle's return page does not carry our content item", file=sys.stderr)
        print(f"    {text[:800]}", file=sys.stderr)
        return 1
    # Moodle hands the items back to its own form as a JSON string; find ours in it.
    for match in re.findall(r"question_id[^<]{0,120}", text):
        print(f"    in Moodle's return page: {html.unescape(match)[:120]}")

    print("\nDEEP LINK OK")
    return 0


def _claims(token: str) -> str:
    """The payload of a JWT, without verifying it.

    Args:
        token: A compact JWT.

    Returns:
        The payload as JSON text.
    """
    import base64

    payload = token.split(".")[1]
    return base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()


if __name__ == "__main__":
    raise SystemExit(main())
