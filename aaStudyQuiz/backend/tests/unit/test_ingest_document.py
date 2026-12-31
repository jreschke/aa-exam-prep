import io
from unittest.mock import AsyncMock, MagicMock

import pytest
from reportlab.pdfgen import canvas

from app.ingestion.ingest_document import ingest_pdf
from app.models.orm import ResourceChunk


def _make_test_pdf(page_texts: list[str]) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    for text in page_texts:
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buffer.getvalue()


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 1024 for _ in texts]


@pytest.mark.asyncio
async def test_ingest_pdf_stores_one_chunk_per_page(tmp_path):
    pdf_bytes = _make_test_pdf(["Airway management overview.", "Propofol dosing guidelines."])
    pdf_path = tmp_path / "deck.pdf"
    pdf_path.write_bytes(pdf_bytes)

    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    count = await ingest_pdf(
        db=db, source_resource_id="resource-1", pdf_path=str(pdf_path), embed_fn=_fake_embed
    )

    assert count == 2
    assert db.add.call_count == 2
    db.commit.assert_awaited_once()

    stored: list[ResourceChunk] = [call.args[0] for call in db.add.call_args_list]
    assert stored[0].locator == "page 1"
    assert stored[1].locator == "page 2"
    assert "Airway management" in stored[0].chunk_text
    assert "Propofol dosing" in stored[1].chunk_text
