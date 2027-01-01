import csv
import hashlib
import os
from uuid import uuid4

import pytest
from fastapi import HTTPException
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import text

from app import presentations as refs
from app.models.orm import ResourceChunk, SourceResource
from scripts.match_presentations import audit
from scripts.register_presentations import register


@pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="test database required")
async def test_private_presentation_lifecycle(db_session, monkeypatch, tmp_path):
    db = db_session
    sid, user, admin = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(refs.settings, "presentation_dir", str(tmp_path / "private"))
    file = tmp_path / "Deck.pdf"
    c = Canvas(str(file))
    c.drawString(50, 400, "Test evidence")
    c.save()
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    resource = SourceResource(
        id=sid,
        name="Deck.pdf",
        resource_type="slide_deck",
        license_status="cleared",
        is_active=True,
    )
    db.add(resource)
    await db.flush()
    db.add(
        ResourceChunk(
            source_resource_id=sid,
            locator="page 1",
            chunk_index=0,
            chunk_text="Test evidence",
            embedding=[0.0] * 1024,
        )
    )
    await db.commit()
    citation = dict(source_resource_id=str(sid), locator="page 1")
    rows = audit(
        [
            dict(
                source_id=str(sid),
                name="Deck.pdf",
                locator="page 1",
                chunk_text="Test evidence",
                status="warned",
                question_id=str(uuid4()),
                ingestion_version=1,
            )
        ],
        tmp_path,
    )
    report = tmp_path / "matched.csv"
    with report.open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    monkeypatch.setattr(
        "scripts.register_presentations._session_maker", async_sessionmaker(db.bind)
    )
    await register(tmp_path, report, set(), True)
    assert "viewer" not in await refs.citation_for(db, citation, str(user))
    await refs.grant(user, refs.Grant(approved=True), db, str(admin))
    assert user in await refs.grants(db, str(admin))
    local = await refs.citation_for(db, citation, str(user))
    assert local["local_revision"] == digest and "viewer" not in local
    assert await refs.local_access(sid, digest, db, str(user)) == {"allowed": True}
    with pytest.raises(HTTPException) as denied:
        await refs.presentation(sid, digest, db, str(user))
    assert denied.value.status_code == 403
    await register(tmp_path, report, {sid}, True)
    assert (await refs.citation_for(db, citation, str(user)))["viewer"] == digest
    assert (await refs.presentation(sid, digest, db, str(user))).body == file.read_bytes()
    await refs.grant(user, refs.Grant(approved=False), db, str(admin))
    with pytest.raises(HTTPException) as e:
        await refs.presentation(sid, digest, db, str(user))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        await refs.local_access(sid, digest, db, str(user))
    assert denied.value.status_code == 403
    assert (
        await db.scalar(
            text("SELECT count(*) FROM presentation_access_event WHERE user_id=:id"), {"id": user}
        )
        == 2
    )
