"""Registering a platform, and the command that does it (app.lti.registration)."""

import pytest

from app.db import SessionLocal
from app.lti.registration import (
    RegistrationError,
    list_registrations,
    moodle_urls,
    register_platform,
    remove_platform,
)
from app.models import LtiDeployment, LtiPlatform
from app.register_platform import main

MOODLE = "https://moodle.example.org"
CLIENT = "AbCdEf123"


def register(**overrides):
    """Register a platform with sensible defaults.

    Args:
        **overrides: Passed through to register_platform.

    Returns:
        The Registration.
    """
    with SessionLocal() as session:
        return register_platform(
            session,
            **{
                "issuer": MOODLE,
                "client_id": CLIENT,
                "deployment_ids": ["1"],
                **overrides,
            },
        )


class TestMoodleUrls:
    """A stock Moodle serves all three endpoints under its site URL."""

    def test_derives_the_three_endpoints(self):
        assert moodle_urls(MOODLE) == {
            "auth_login_url": f"{MOODLE}/mod/lti/auth.php",
            "auth_token_url": f"{MOODLE}/mod/lti/token.php",
            "jwks_url": f"{MOODLE}/mod/lti/certs.php",
        }

    def test_a_trailing_slash_does_not_double_up(self):
        assert moodle_urls(f"{MOODLE}/")["jwks_url"] == f"{MOODLE}/mod/lti/certs.php"

    def test_a_moodle_in_a_subdirectory_keeps_it(self):
        assert moodle_urls(f"{MOODLE}/vle")["jwks_url"] == f"{MOODLE}/vle/mod/lti/certs.php"


class TestRegistering:
    def test_writes_the_platform_and_its_deployment(self, db):
        result = register()
        assert result.created is True
        assert result.deployment_ids == ["1"]
        with SessionLocal() as s:
            platform = s.query(LtiPlatform).one()
            assert platform.issuer == MOODLE
            assert platform.jwks_url == f"{MOODLE}/mod/lti/certs.php"
            assert s.query(LtiDeployment).filter_by(platform_id=platform.id).count() == 1

    def test_registering_twice_updates_rather_than_duplicates(self, db):
        register()
        again = register()
        assert again.created is False
        with SessionLocal() as s:
            assert s.query(LtiPlatform).count() == 1
            assert s.query(LtiDeployment).count() == 1

    def test_re_registering_moves_the_urls(self, db):
        register()
        register(jwks_url="https://moodle.example.org/new/certs.php")
        with SessionLocal() as s:
            assert s.query(LtiPlatform).one().jwks_url.endswith("/new/certs.php")

    def test_more_deployments_are_added_not_replaced(self, db):
        register()
        result = register(deployment_ids=["2", "3"])
        assert result.deployment_ids == ["1", "2", "3"]

    def test_the_same_deployment_twice_is_added_once(self, db):
        register(deployment_ids=["1", "1"])
        with SessionLocal() as s:
            assert s.query(LtiDeployment).count() == 1

    def test_two_tools_on_one_platform_are_separate_registrations(self, db):
        """One Moodle can issue a client_id per tool; they must not collide."""
        register()
        register(client_id="SecondTool")
        with SessionLocal() as s:
            assert s.query(LtiPlatform).count() == 2

    def test_explicit_urls_win_over_the_moodle_defaults(self, db):
        result = register(
            auth_login_url="https://canvas.example.org/api/lti/authorize_redirect",
            auth_token_url="https://canvas.example.org/login/oauth2/token",
            jwks_url="https://canvas.example.org/api/lti/security/jwks",
        )
        assert "canvas" in result.auth_login_url
        assert "canvas" in result.jwks_url

    def test_a_trailing_slash_on_the_issuer_is_dropped(self, db):
        """The token's `iss` has no trailing slash, and the lookup is exact."""
        result = register(issuer=f"{MOODLE}/")
        assert result.issuer == MOODLE

    def test_registering_with_no_deployment_is_allowed_but_useless(self, db):
        result = register(deployment_ids=[])
        assert result.deployment_ids == []


class TestRefusals:
    @pytest.mark.parametrize(
        "issuer", ["", "   ", "moodle.example.org", "ftp://moodle.example.org"]
    )
    def test_an_unusable_issuer_is_refused(self, db, issuer):
        with pytest.raises(RegistrationError):
            register(issuer=issuer)

    def test_an_empty_client_id_is_refused(self, db):
        with pytest.raises(RegistrationError, match="client_id"):
            register(client_id="  ")

    def test_a_relative_jwks_url_is_refused(self, db):
        """It would only fail at launch time, long after whoever typed it has gone."""
        with pytest.raises(RegistrationError, match="absolute"):
            register(jwks_url="/mod/lti/certs.php")

    def test_nothing_is_written_when_a_url_is_refused(self, db):
        with pytest.raises(RegistrationError):
            register(jwks_url="not-a-url")
        with SessionLocal() as s:
            assert s.query(LtiPlatform).count() == 0


class TestListingAndRemoving:
    def test_listing_an_empty_database(self, db):
        with SessionLocal() as s:
            assert list_registrations(s) == []

    def test_listing_shows_deployments(self, db):
        register(deployment_ids=["1", "2"])
        with SessionLocal() as s:
            assert list_registrations(s)[0].deployment_ids == ["1", "2"]

    def test_removing_takes_the_deployments_with_it(self, db):
        register(deployment_ids=["1", "2"])
        with SessionLocal() as s:
            assert remove_platform(s, MOODLE, CLIENT) is True
        with SessionLocal() as s:
            assert s.query(LtiPlatform).count() == 0
            assert s.query(LtiDeployment).count() == 0

    def test_removing_something_absent_says_so(self, db):
        with SessionLocal() as s:
            assert remove_platform(s, MOODLE, CLIENT) is False


class TestTheCommand:
    """The thin wrapper: exit statuses and the messages an administrator reads."""

    def test_registers_and_reports(self, db, capsys):
        status = main(["--issuer", MOODLE, "--client-id", CLIENT, "--deployment-id", "1"])
        assert status == 0
        out = capsys.readouterr().out
        assert "Registered." in out
        assert MOODLE in out

    def test_says_when_it_updated_instead(self, db, capsys):
        main(["--issuer", MOODLE, "--client-id", CLIENT, "--deployment-id", "1"])
        capsys.readouterr()
        main(["--issuer", MOODLE, "--client-id", CLIENT, "--deployment-id", "1"])
        assert "Updated" in capsys.readouterr().out

    def test_warns_when_no_deployment_was_given(self, db, capsys):
        main(["--issuer", MOODLE, "--client-id", CLIENT])
        assert "No deployment id yet" in capsys.readouterr().err

    def test_listing_an_empty_database_says_no_launch_will_work(self, db, capsys):
        assert main(["--list"]) == 0
        assert "No platforms are registered" in capsys.readouterr().out

    def test_listing_after_registering(self, db, capsys):
        main(["--issuer", MOODLE, "--client-id", CLIENT, "--deployment-id", "7"])
        capsys.readouterr()
        main(["--list"])
        out = capsys.readouterr().out
        assert "1 platform(s)" in out
        assert "7" in out

    def test_removing(self, db, capsys):
        main(["--issuer", MOODLE, "--client-id", CLIENT, "--deployment-id", "1"])
        capsys.readouterr()
        assert main(["--remove", "--issuer", MOODLE, "--client-id", CLIENT]) == 0
        assert "Removed" in capsys.readouterr().out

    def test_removing_what_is_not_there_fails(self, db, capsys):
        assert main(["--remove", "--issuer", MOODLE, "--client-id", CLIENT]) == 2
        assert "Nothing to remove" in capsys.readouterr().err

    def test_missing_arguments_fail_without_a_traceback(self, db, capsys):
        assert main(["--issuer", MOODLE]) == 2
        assert "required" in capsys.readouterr().err

    def test_a_bad_url_fails_without_a_traceback(self, db, capsys):
        status = main(["--issuer", "moodle.example.org", "--client-id", CLIENT])
        assert status == 2
        assert "absolute" in capsys.readouterr().err
