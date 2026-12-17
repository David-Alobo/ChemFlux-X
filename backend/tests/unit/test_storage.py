"""Unit tests for the local file storage used for spectra."""

import pytest

from app import storage
from app.config import settings


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "store")


def test_save_and_read_back():
    key = storage.save(b"##TITLE=x\n", "a.jdx")
    assert storage.path_for(key).read_bytes() == b"##TITLE=x\n"


def test_creates_storage_dir_on_demand():
    assert not settings.storage_dir.exists()
    storage.save(b"x", "a.jdx")
    assert settings.storage_dir.is_dir()


def test_keys_are_unique_for_same_filename():
    assert storage.save(b"1", "a.jdx") != storage.save(b"2", "a.jdx")


@pytest.mark.parametrize(
    ("name", "expected_suffix"),
    [
        ("my spectrum.jdx", "my_spectrum.jdx"),
        ("../../etc/passwd", "passwd"),
        ("C:\\data\\file.dx", "file.dx"),
        ("sub/dir/file.jdx", "file.jdx"),
        ("weird#name?.jdx", "weird_name_.jdx"),
        ("", "file"),
    ],
)
def test_filenames_are_sanitised(name, expected_suffix):
    key = storage.save(b"x", name)
    assert key.endswith(expected_suffix)
    assert "/" not in key and "\\" not in key
    assert storage.path_for(key).parent == settings.storage_dir.resolve()


def test_long_filenames_are_truncated():
    key = storage.save(b"x", "a" * 500 + ".jdx")
    assert len(key) <= 33 + 100


@pytest.mark.parametrize("evil", ["../outside.txt", "sub/dir.txt", "/etc/passwd"])
def test_path_traversal_rejected(evil):
    with pytest.raises(ValueError):
        storage.path_for(evil)
