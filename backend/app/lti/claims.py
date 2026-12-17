"""The LTI 1.3 claim names, and what this tool reads out of a launch.

Claim URIs are spelled out rather than imported from a library so that what the code trusts
is visible in one place. They are from the IMS Global LTI 1.3 core specification.
"""

from pydantic import BaseModel

from app.models import Role

MESSAGE_TYPE = "https://purl.imsglobal.org/spec/lti/claim/message_type"
VERSION = "https://purl.imsglobal.org/spec/lti/claim/version"
DEPLOYMENT_ID = "https://purl.imsglobal.org/spec/lti/claim/deployment_id"
TARGET_LINK_URI = "https://purl.imsglobal.org/spec/lti/claim/target_link_uri"
RESOURCE_LINK = "https://purl.imsglobal.org/spec/lti/claim/resource_link"
ROLES = "https://purl.imsglobal.org/spec/lti/claim/roles"
CONTEXT = "https://purl.imsglobal.org/spec/lti/claim/context"

# Assignment and Grade Services. The endpoint claim carries the URLs a score is
# posted to and the scopes the platform is willing to grant for them. A launch that
# omits it is a launch with no gradebook column behind it, which is normal: Moodle
# sends it only when the activity accepts grades.
AGS_ENDPOINT = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
SCORE_SCOPE = "https://purl.imsglobal.org/spec/lti-ags/scope/score"

# Deep Linking 2.0. A platform sends the settings claim when an instructor is choosing what
# an activity should point at; the tool answers with a content_items claim in a JWT of its
# own, and the data claim is an opaque string that must come back unchanged.
DEEP_LINKING_SETTINGS = "https://purl.imsglobal.org/spec/lti-dl/claim/deep_linking_settings"
CONTENT_ITEMS = "https://purl.imsglobal.org/spec/lti-dl/claim/content_items"
DEEP_LINKING_DATA = "https://purl.imsglobal.org/spec/lti-dl/claim/data"

# Parameters the tool asked the platform to store against a link, sent back on every launch
# of it. This is how a deep-linked activity says which question it is.
CUSTOM = "https://purl.imsglobal.org/spec/lti/claim/custom"
CUSTOM_QUESTION_ID = "question_id"

RESOURCE_LINK_REQUEST = "LtiResourceLinkRequest"
DEEP_LINKING_REQUEST = "LtiDeepLinkingRequest"
DEEP_LINKING_RESPONSE = "LtiDeepLinkingResponse"
ACCEPTED_MESSAGE_TYPES = frozenset({RESOURCE_LINK_REQUEST, DEEP_LINKING_REQUEST})
SUPPORTED_VERSION = "1.3.0"

# Role URIs that mean "may author and mark", in the context role vocabulary. A launch carries
# a list; anything not in here is treated as a learner, so an unrecognised role never gains
# privilege by accident.
STAFF_ROLES = frozenset(
    {
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor",
        "http://purl.imsglobal.org/vocab/lis/v2/membership#ContentDeveloper",
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Administrator",
        "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Instructor",
        "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator",
        "http://purl.imsglobal.org/vocab/lis/v2/system/person#Administrator",
        # Moodle and others still send the short forms from LTI 1.1.
        "Instructor",
        "ContentDeveloper",
        "Administrator",
        "urn:lti:role:ims/lis/Instructor",
        "urn:lti:instrole:ims/lis/Administrator",
    }
)


class LaunchIdentity(BaseModel):
    """Who launched, from where, as whom: everything the app needs out of an id_token."""

    issuer: str
    subject: str
    deployment_id: str
    role: Role
    email: str | None = None
    display_name: str
    context_id: str | None = None
    context_title: str | None = None
    resource_link_id: str | None = None
    target_link_uri: str = ""
    # Where a score for this link is posted, and what the platform will let us do there.
    # Both empty unless the launch carried an AGS endpoint claim with the score scope.
    ags_lineitem_url: str | None = None
    ags_scopes: list[str] = []
    # LtiResourceLinkRequest for an ordinary launch, LtiDeepLinkingRequest when an
    # instructor is choosing what an activity should point at.
    message_type: str = RESOURCE_LINK_REQUEST
    # Where a deep linking response is posted, and the opaque string to echo back in it.
    # Both None on an ordinary launch.
    deep_link_return_url: str | None = None
    deep_link_data: str | None = None
    # The question this link was deep-linked to, from the custom claim. None on a link that
    # was not deep-linked, which lands on the question list instead.
    question_id: int | None = None


def question_id_from(custom: dict | None) -> int | None:
    """Read the deep-linked question id out of a launch's custom claim.

    Platforms vary on what they store and send back: Moodle lowercases parameter names and
    returns everything as a string, and a value the instructor edited by hand in the
    activity settings could be anything at all. Anything that is not a positive integer is
    treated as absent, which lands the launch on the question list.

    Args:
        custom: The value of the custom claim, or None if the launch carried none.

    Returns:
        The question id, or None.
    """
    raw = (custom or {}).get(CUSTOM_QUESTION_ID)
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def role_from_claim(roles: list[str] | None) -> Role:
    """Map a launch's role URIs onto this app's single role.

    Args:
        roles: The value of the LTI roles claim, or None if it was absent.

    Returns:
        Role.instructor if any role is a staff role, otherwise Role.student. Defaulting to
        student matters: a launch with roles this tool does not recognise must not be able
        to read answer keys.
    """
    return Role.instructor if set(roles or ()) & STAFF_ROLES else Role.student


def name_from_token(token: dict) -> str:
    """The best display name an id_token offers, falling back to something always printable.

    Args:
        token: The decoded id_token claims.

    Returns:
        The name claim, or given/family name, or the local part of the email, or "Someone".
        A platform may send none of these: name is optional in LTI, and often suppressed by
        a privacy setting.
    """
    if name := (token.get("name") or "").strip():
        return name
    parts = [token.get("given_name", ""), token.get("family_name", "")]
    if joined := " ".join(p for p in parts if p).strip():
        return joined
    if email := token.get("email"):
        return email.split("@")[0]
    return "Someone"
