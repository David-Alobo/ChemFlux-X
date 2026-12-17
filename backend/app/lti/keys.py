"""Fetching and caching a platform's signing keys (JWKS).

A platform publishes its public keys at a URL and rotates them without warning. Keys are
cached for settings.lti_jwks_ttl_s, and a launch signed by an unknown kid refetches once
before being rejected, which is what makes a rotation invisible rather than an outage.
"""

import time

import httpx
from jwt import PyJWK, PyJWKSet

from app.config import settings


class JwksError(Exception):
    """A platform's keys could not be fetched, or did not contain the key a token names."""


# url -> (fetched_at, keyset). Process-local: a second worker simply fetches its own copy.
_CACHE: dict[str, tuple[float, PyJWKSet]] = {}


def _fetch(url: str) -> PyJWKSet:
    """Fetch a JWKS document and parse it.

    Args:
        url: The platform's jwks_url.

    Returns:
        The parsed key set.

    Raises:
        JwksError: The request failed, or the body was not a usable key set.
    """
    try:
        response = httpx.get(url, timeout=10.0, follow_redirects=True)
        response.raise_for_status()
        keyset = PyJWKSet.from_dict(response.json())
    except Exception as exc:  # httpx, JSON and jwt all raise their own types
        raise JwksError(f"Could not read the signing keys at {url}: {exc}") from exc
    if not keyset.keys:
        raise JwksError(f"The signing keys at {url} are empty.")
    return keyset


def signing_key(url: str, kid: str | None) -> PyJWK:
    """The platform key a token was signed with, fetching or refetching as needed.

    Args:
        url: The platform's jwks_url.
        kid: The key id from the token's header, or None if it carried none.

    Returns:
        The matching key. With no kid, the only key is returned when there is exactly one,
        because a single-key platform need not label it.

    Raises:
        JwksError: No key matched, even after a refetch.
    """
    cached = _CACHE.get(url)
    fresh = cached is not None and time.monotonic() - cached[0] < settings.lti_jwks_ttl_s
    keyset = cached[1] if fresh and cached else _fetch(url)
    _CACHE[url] = (time.monotonic(), keyset)

    found = _match(keyset, kid)
    if found is None and fresh:
        # The cached set is stale in a way the TTL did not catch: the platform rotated.
        keyset = _fetch(url)
        _CACHE[url] = (time.monotonic(), keyset)
        found = _match(keyset, kid)
    if found is None:
        raise JwksError(f"The platform has no signing key {kid!r}.")
    return found


def _match(keyset: PyJWKSet, kid: str | None) -> PyJWK | None:
    """Pick the key with this id out of a key set.

    Args:
        keyset: The platform's keys.
        kid: The key id to look for, or None.

    Returns:
        The matching key, the sole key if no id was given and there is only one, else None.
    """
    if kid is None:
        return keyset.keys[0] if len(keyset.keys) == 1 else None
    for key in keyset.keys:
        if key.key_id == kid:
            return key
    return None


def forget_keys() -> None:
    """Drop every cached key set. For tests, and for an operator who has rotated in a hurry."""
    _CACHE.clear()
