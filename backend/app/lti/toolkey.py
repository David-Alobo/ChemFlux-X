"""This tool's own signing key, and the JWKS a platform reads it from.

Up to now every signature went the other way: the platform signed a launch and we verified
it (app.lti.launch), so the tool needed no key of its own. Assignment and Grade Services
reverses that. To post a score the tool proves who it is with a JWT it signed itself, which
the platform checks against the key set it fetches from us. So this module owns one RSA
private key and the public half of it, served at /api/lti/jwks.

The key is configuration, like the session secret and for the same reason: a key committed
to a repository is a key everybody has. There is no default and nothing is generated. With
none configured the tool still launches and still grades; it just cannot report a score, and
says so rather than failing a student's submission.

Configure it one of two ways, whichever suits the deployment:

    CHEMFLUX_LTI_PRIVATE_KEY_FILE=/run/secrets/lti-key.pem
    CHEMFLUX_LTI_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\n..."

Generate one with:

    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out lti-key.pem
"""

import hashlib
import json
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey

from app.config import settings


class ToolKeyError(RuntimeError):
    """Raised when a tool key is needed but is missing or unusable."""


def _pem() -> str | None:
    """The configured private key in PEM form.

    The file wins over the inline value when both are set, because a file is the form a
    secret manager mounts and the inline one is likelier to be a leftover.

    Returns:
        The PEM text, or None when no key is configured.

    Raises:
        ToolKeyError: When a key file is named but cannot be read.
    """
    if settings.lti_private_key_file:
        try:
            return settings.lti_private_key_file.read_text()
        except OSError as exc:
            raise ToolKeyError(
                f"CHEMFLUX_LTI_PRIVATE_KEY_FILE is {settings.lti_private_key_file}, "
                f"which cannot be read: {exc}"
            ) from exc
    if settings.lti_private_key:
        # Env vars cannot hold real newlines in every deployment system, so accept the
        # escaped form that a one-line variable has to use.
        return settings.lti_private_key.replace("\\n", "\n")
    return None


def have_key() -> bool:
    """Whether a tool key is configured at all.

    Returns:
        True if a key is configured, whether or not it parses.
    """
    return _pem() is not None


@lru_cache(maxsize=1)
def _loaded(pem: str) -> RSAPrivateKey:
    """Parse a PEM private key, cached so a hot path does no key parsing.

    Args:
        pem: The PEM text.

    Returns:
        The private key.

    Raises:
        ToolKeyError: When the PEM is not a usable RSA private key.
    """
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError) as exc:
        raise ToolKeyError(f"The configured LTI private key could not be read: {exc}") from exc
    if not isinstance(key, RSAPrivateKey):
        raise ToolKeyError(
            f"The configured LTI private key is {type(key).__name__}, not RSA. LTI 1.3 "
            "signs with RS256, so an RSA key is required."
        )
    return key


def private_key() -> RSAPrivateKey:
    """The tool's signing key.

    Returns:
        The private key.

    Raises:
        ToolKeyError: When no key is configured, or it cannot be used.
    """
    pem = _pem()
    if pem is None:
        raise ToolKeyError(
            "No LTI tool key is configured, so this tool cannot sign anything a platform "
            "would accept. Set CHEMFLUX_LTI_PRIVATE_KEY_FILE or CHEMFLUX_LTI_PRIVATE_KEY. "
            "Generate one with: openssl genpkey -algorithm RSA "
            "-pkeyopt rsa_keygen_bits:2048 -out lti-key.pem"
        )
    return _loaded(pem)


def key_id() -> str:
    """A stable identifier for the current key.

    Derived from the public numbers, so it changes when and only when the key does, and two
    processes holding the same key agree on it without coordinating. A platform matches the
    `kid` in a token's header against this to pick the right entry from the key set.

    Returns:
        The key id.

    Raises:
        ToolKeyError: When no key is configured, or it cannot be used.
    """
    public = (
        private_key()
        .public_key()
        .public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    return hashlib.sha256(public).hexdigest()[:32]


def public_jwks() -> dict:
    """The public key set, in the shape a platform expects at a keyset URL.

    An unconfigured tool serves an empty set rather than an error: that is a valid JWKS
    meaning "no keys", which is the truth, and it keeps the endpoint from being a way to
    find out whether a deployment has got as far as configuring one.

    Returns:
        A JWKS document.
    """
    if not have_key():
        return {"keys": []}
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key().public_key()))
    jwk.update({"kid": key_id(), "alg": "RS256", "use": "sig"})
    return {"keys": [jwk]}


def forget_key() -> None:
    """Drop the parsed-key cache, so a changed key or setting is picked up.

    Used by the tests, and after rotating a key in place.
    """
    _loaded.cache_clear()
