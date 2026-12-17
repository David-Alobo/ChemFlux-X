import os
import tempfile
from pathlib import Path

import pytest

# Point the app at a throwaway database and storage dir *before* importing it.
_tmp = Path(tempfile.mkdtemp(prefix="chemflux-test-"))
os.environ["CHEMFLUX_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["CHEMFLUX_STORAGE_DIR"] = str(_tmp / "storage")
# The suite runs on the shipped defaults, which means dev_login off, and app.main refuses to
# start in that state without a signing key. Supplying one here is what a real deployment
# does; it is not a secret, because nothing it signs outlives the process.
os.environ.setdefault("CHEMFLUX_SESSION_SECRET", "tests-only-" + "x" * 32)

from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402, F401
from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.deps import Principal, current_principal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402


def pytest_collection_modifyitems(items):
    """Mark tests by folder so `pytest -m unit` / `pytest -m integration` work."""
    for item in items:
        path = str(item.fspath)
        if f"{os.sep}unit{os.sep}" in path:
            item.add_marker(pytest.mark.unit)
        elif f"{os.sep}integration{os.sep}" in path:
            item.add_marker(pytest.mark.integration)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Fresh schema and storage dir for every test that touches the database."""
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def db_session(db):
    """An open session on the test database, for code that takes one as an argument."""
    with SessionLocal() as session:
        yield session


@pytest.fixture()
def client(db, as_user):
    """A client acting as an instructor.

    The API tests are about what the API does, not about who may reach it: test_auth.py
    owns that question. This establishes identity with the same override `as_user` uses,
    rather than leaning on dev_login, so these tests say nothing about what the shipped
    default of dev_login happens to be.
    """
    as_user("Test Instructor")
    return TestClient(app)


@pytest.fixture()
def as_user(db):
    """Switch the acting user: `as_user("Alice")` makes later requests come from Alice.

    Overrides current_principal rather than current_user, because that is what both the
    identity dependency and the staff gate resolve through. Pass a role to launch as a
    student: `as_user("Sam", Role.student)`.
    """

    def switch(name: str, role: Role = Role.instructor) -> User:
        with SessionLocal() as s:
            user = s.query(User).filter_by(display_name=name).one_or_none()
            if user is None:
                user = User(email=f"{name.lower()}@example.org", display_name=name)
                s.add(user)
                s.commit()
        app.dependency_overrides[current_principal] = lambda: Principal(user, role)
        return user

    return switch
