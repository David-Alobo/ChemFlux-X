"""Unit tests for reading an LTI launch's claims (app.lti.claims)."""

import pytest

from app.lti.claims import name_from_token, role_from_claim
from app.models import Role

INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"
LEARNER = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
DEVELOPER = "http://purl.imsglobal.org/vocab/lis/v2/membership#ContentDeveloper"


class TestRoleFromClaim:
    """Everything not recognised as staff must come out a student.

    This is the only thing standing between a learner and every answer key in the bank, so
    the default matters more than the mapping does.
    """

    @pytest.mark.parametrize("role", [INSTRUCTOR, DEVELOPER, "Instructor", "Administrator"])
    def test_staff_roles_are_staff(self, role):
        assert role_from_claim([role]) is Role.instructor

    def test_a_learner_is_a_student(self):
        assert role_from_claim([LEARNER]) is Role.student

    def test_staff_wins_when_someone_holds_both(self):
        assert role_from_claim([LEARNER, INSTRUCTOR]) is Role.instructor

    @pytest.mark.parametrize("roles", [None, [], ["Mentor"], ["something/no-one/has#Heard"]])
    def test_anything_unrecognised_is_a_student(self, roles):
        assert role_from_claim(roles) is Role.student

    def test_a_role_that_merely_contains_instructor_is_not_staff(self):
        """Substring matching here would hand marks to a TeachingAssistant impersonator."""
        assert role_from_claim(["http://example.org/NotAnInstructorReally"]) is Role.student


class TestNameFromToken:
    """A platform may send no name at all: privacy settings routinely suppress it."""

    def test_prefers_the_name_claim(self):
        token = {"name": "Ada Lovelace", "given_name": "Ada", "email": "ada@example.org"}
        assert name_from_token(token) == "Ada Lovelace"

    def test_falls_back_to_the_parts(self):
        assert name_from_token({"given_name": "Ada", "family_name": "Lovelace"}) == "Ada Lovelace"

    def test_copes_with_only_one_part(self):
        assert name_from_token({"family_name": "Lovelace"}) == "Lovelace"

    def test_then_the_local_part_of_the_email(self):
        assert name_from_token({"email": "ada@example.org"}) == "ada"

    def test_and_always_returns_something_printable(self):
        assert name_from_token({}) == "Someone"

    def test_whitespace_only_names_do_not_count(self):
        assert name_from_token({"name": "   ", "email": "ada@example.org"}) == "ada"
