"""The tool's own signing key, and what happens without one (app.lti.toolkey)."""

import json

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.config import settings
from app.lti.toolkey import (
    ToolKeyError,
    forget_key,
    have_key,
    key_id,
    private_key,
    public_jwks,
)


def pem_of(key) -> str:
    """Serialise a private key the way a deployment would store it.

    Args:
        key: An asymmetric private key.

    Returns:
        Unencrypted PKCS#8 PEM text.
    """
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


@pytest.fixture()
def no_key(monkeypatch):
    """Clear any configured key, as a deployment that never set one would be."""
    monkeypatch.setattr(settings, "lti_private_key_file", None)
    monkeypatch.setattr(settings, "lti_private_key", None)
    forget_key()
    yield
    forget_key()


@pytest.fixture()
def rsa_key(monkeypatch):
    """Configure a real RSA key inline, and return it."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(settings, "lti_private_key_file", None)
    monkeypatch.setattr(settings, "lti_private_key", pem_of(key))
    forget_key()
    yield key
    forget_key()


class TestWithoutAKey:
    """A tool with no key still runs; it just cannot sign."""

    def test_have_key_is_false(self, no_key):
        assert have_key() is False

    def test_the_keyset_is_empty_rather_than_an_error(self, no_key):
        # A valid JWKS meaning "no keys". Serving an error instead would make the endpoint
        # a way to find out whether a deployment has got as far as configuring one.
        assert public_jwks() == {"keys": []}

    def test_asking_for_the_key_says_how_to_make_one(self, no_key):
        with pytest.raises(ToolKeyError, match="CHEMFLUX_LTI_PRIVATE_KEY_FILE"):
            private_key()


class TestWithAKey:
    def test_it_is_the_key_that_was_configured(self, rsa_key):
        assert private_key().public_key().public_numbers() == rsa_key.public_key().public_numbers()

    def test_the_keyset_carries_one_signing_key(self, rsa_key):
        keys = public_jwks()["keys"]
        assert len(keys) == 1
        assert keys[0]["alg"] == "RS256"
        assert keys[0]["use"] == "sig"
        assert keys[0]["kid"] == key_id()

    def test_the_keyset_holds_no_private_material(self, rsa_key):
        # The private exponent and the primes. Publishing any of them hands over the key.
        published = json.dumps(public_jwks())
        for field in ('"d"', '"p"', '"q"', '"dp"', '"dq"', '"qi"'):
            assert field not in published

    def test_the_published_key_verifies_what_the_private_one_signs(self, rsa_key):
        # The whole point: a platform fetches the key set and checks our signature with it.
        token = jwt.encode(
            {"iss": "us"}, private_key(), algorithm="RS256", headers={"kid": key_id()}
        )
        published = jwt.PyJWK.from_dict(public_jwks()["keys"][0])
        assert jwt.decode(token, published, algorithms=["RS256"]) == {"iss": "us"}

    def test_the_key_id_is_stable_across_calls(self, rsa_key):
        assert key_id() == key_id()

    def test_a_different_key_gets_a_different_id(self, rsa_key, monkeypatch):
        first = key_id()
        monkeypatch.setattr(
            settings,
            "lti_private_key",
            pem_of(rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        )
        forget_key()
        assert key_id() != first


class TestBadConfiguration:
    """Each of these used to be a 500 on a student's submission, hours later."""

    def test_a_file_that_is_not_there_names_the_setting(self, monkeypatch, tmp_path):
        monkeypatch.setattr(settings, "lti_private_key_file", tmp_path / "absent.pem")
        monkeypatch.setattr(settings, "lti_private_key", None)
        forget_key()
        with pytest.raises(ToolKeyError, match="cannot be read"):
            private_key()
        forget_key()

    def test_text_that_is_not_a_key(self, monkeypatch):
        monkeypatch.setattr(settings, "lti_private_key_file", None)
        monkeypatch.setattr(settings, "lti_private_key", "not a key")
        forget_key()
        with pytest.raises(ToolKeyError, match="could not be read"):
            private_key()
        forget_key()

    def test_an_elliptic_curve_key_is_refused_by_name(self, monkeypatch):
        # A perfectly good key of the wrong kind: LTI 1.3 signs with RS256.
        monkeypatch.setattr(settings, "lti_private_key_file", None)
        monkeypatch.setattr(
            settings, "lti_private_key", pem_of(ec.generate_private_key(ec.SECP256R1()))
        )
        forget_key()
        with pytest.raises(ToolKeyError, match="not RSA"):
            private_key()
        forget_key()

    def test_a_file_wins_over_an_inline_value(self, monkeypatch, tmp_path):
        # A mounted secret is the deliberate one; a leftover env var is likelier to be stale.
        from_file = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path = tmp_path / "lti-key.pem"
        path.write_text(pem_of(from_file))
        monkeypatch.setattr(settings, "lti_private_key_file", path)
        monkeypatch.setattr(
            settings,
            "lti_private_key",
            pem_of(rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        )
        forget_key()
        assert (
            private_key().public_key().public_numbers() == from_file.public_key().public_numbers()
        )
        forget_key()

    def test_escaped_newlines_in_an_env_var_are_accepted(self, monkeypatch):
        # A one-line environment variable cannot hold real newlines everywhere.
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        monkeypatch.setattr(settings, "lti_private_key_file", None)
        monkeypatch.setattr(settings, "lti_private_key", pem_of(key).replace("\n", "\\n"))
        forget_key()
        assert private_key().public_key().public_numbers() == key.public_key().public_numbers()
        forget_key()
