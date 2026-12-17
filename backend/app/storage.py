"""File storage for spectra. Local filesystem in Phase 0; swap for S3/MinIO later.

Keep the interface tiny (save / open / delete by key) so the swap is one file.
"""

import re
import uuid
from pathlib import Path, PureWindowsPath

from app.config import settings

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _root() -> Path:
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    return settings.storage_dir


def save(data: bytes, filename: str) -> str:
    """Store bytes under a new key built from a uuid and a sanitised name.

    PureWindowsPath, not Path, so the result does not depend on the server's OS: it treats
    both "/" and "\\" as separators and understands a drive letter, so a browser on Windows
    that sends "C:\\data\\file.dx" gives the same stored name as one on Linux. The regex
    below is what makes the name safe; this only decides how much of the path is dropped
    first.

    Args:
        data: The file's bytes.
        filename: The client-supplied name. Untrusted.

    Returns:
        An opaque storage key.
    """
    safe = _SAFE.sub("_", PureWindowsPath(filename).name)[:100] or "file"
    key = f"{uuid.uuid4().hex}_{safe}"
    (_root() / key).write_bytes(data)
    return key


def path_for(key: str) -> Path:
    p = (_root() / key).resolve()
    if p.parent != _root().resolve():
        raise ValueError("invalid storage key")
    return p
