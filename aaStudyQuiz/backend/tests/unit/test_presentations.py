import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import presentations as refs


def test_exact_locator_and_title():
    row = dict(
        name=r"Course\Lecture 07.pdf",
        chunk_text="abc",
        pages=24,
        passage_hash=hashlib.sha256(b"abc").hexdigest(),
        allowed=True,
        active=True,
        published=True,
        sha256="a" * 64,
    )
    citation = {"locator": "page 13, part 2"}
    result = refs.describe(citation, row)
    assert (result["title"], result["page"], result["viewer"]) == ("Lecture 07", 13, row["sha256"])
    assert "viewer" not in refs.describe(citation, {**row, "allowed": False})
    assert "viewer" not in refs.describe(citation, {**row, "active": False})
    assert "viewer" not in refs.describe(citation, {**row, "chunk_text": "other"})
    assert "viewer" not in refs.describe(citation, {**row, "pages": 10})
    assert "page" not in refs.describe({"locator": "Lecture 07, part 2"}, row)
    assert refs.display_title("My Study Guide_abcd1234") == "My Study Guide"


async def test_no_access_or_wrong_revision(monkeypatch):
    db = SimpleNamespace(scalar=AsyncMock(return_value=None))
    read = AsyncMock(return_value=b"wrong")
    monkeypatch.setattr(refs, "read_pdf", read)
    with pytest.raises(HTTPException) as e:
        await refs.presentation(uuid4(), "b" * 64, db, str(uuid4()))
    assert e.value.status_code == 403
    read.assert_not_awaited()
    db.scalar.return_value = 1
    with pytest.raises(HTTPException) as e:
        await refs.presentation(uuid4(), "b" * 64, db, str(uuid4()))
    assert e.value.status_code == 503
