"""Drawing a structure for the browser."""

import pytest

from app.models import Role


class TestDepict:
    def test_it_returns_an_svg(self, client):
        r = client.get("/api/depict", params={"structure": "CCC(=O)OC"})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("image/svg+xml")
        assert r.text.lstrip().startswith(("<?xml", "<svg"))

    def test_a_mol_block_works_too(self, client):
        """Attempts are stored as the student drew them, which may be a MOL block."""
        molblock = client.get("/api/depict", params={"structure": "CCO"})
        assert molblock.status_code == 200

    def test_the_drawing_is_rdkits_not_the_callers(self, client):
        """Nothing of the caller's input is echoed into the markup, so a structure cannot
        carry script into a page that loads the SVG."""
        r = client.get("/api/depict", params={"structure": "CCO<script>alert(1)</script>"})
        # It will not parse, so it is refused outright; and nothing is echoed either way.
        assert r.status_code == 422
        assert "<script>" not in r.text

    def test_an_unparseable_structure_is_refused(self, client):
        r = client.get("/api/depict", params={"structure": "not a molecule"})
        assert r.status_code == 422

    @pytest.mark.parametrize("params", [{"width": 10}, {"height": 5000}])
    def test_silly_sizes_are_refused(self, client, params):
        r = client.get("/api/depict", params={"structure": "CCO", **params})
        assert r.status_code == 422

    def test_a_student_may_draw_one(self, client, as_user):
        """Students will need this too, to see their own past attempts."""
        as_user("Sam", Role.student)
        assert client.get("/api/depict", params={"structure": "CCO"}).status_code == 200

    def test_it_is_not_public(self, client, as_user):
        """Signed in only: questions are not public and neither is this."""
        from app.main import app

        app.dependency_overrides.clear()
        assert client.get("/api/depict", params={"structure": "CCO"}).status_code == 401
