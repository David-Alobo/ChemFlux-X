import os
import tempfile
from pathlib import Path

import pytest

# Point the app at a throwaway database and storage dir *before* importing it.
_tmp = Path(tempfile.mkdtemp(prefix="chemflux-test-"))
os.environ["CHEMFLUX_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["CHEMFLUX_STORAGE_DIR"] = str(_tmp / "storage")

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
def client(db):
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
