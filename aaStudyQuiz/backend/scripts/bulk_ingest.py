"""
Bulk-ingests a directory tree of PDFs plus a directory of already-converted
.md files (produced by the PowerpointToPDF/graphify pipeline for docx/pptx
sources pypdf can't read directly) as source_resource + resource_chunk rows.

Every resource here is created with license_status='cleared' and activated
immediately - the operator has confirmed redistribution rights for
everything passed to this script, so there's no manual per-file review gate
(unlike the /resources/{id}/ingest-pdf endpoint, which requires that step).

USAGE:
    python -m scripts.bulk_ingest \
        --pdf-dir "C:\\Users\\chris\\Desktop\\AADocs" \
        --md-dir "C:\\Users\\chris\\Desktop\\AADocs\\graphify-out\\converted"

Safe to re-run: a file is skipped if a source_resource with the same name
already has at least one resource_chunk (i.e. a prior run fully ingested
it). A prior run that failed mid-document leaves an empty resource row
behind and will retry that document - harmless, just a stray empty row.

ponytail: one embed_passages call per document (same pattern as ingest_pdf/
embed_and_store_chunks elsewhere). Ceiling: a document whose chunk count
exceeds the embedding API's per-request batch limit will fail and be
logged, not silently truncated - split into sub-batches if that's ever hit.
"""
import argparse
import asyncio
import re
import sys
from pathlib import Path

from sqlalchemy import select

from app.db import get_db
from app.ingestion.chunk_and_embed import embed_and_store_chunks
from app.ingestion.ingest_document import ingest_pdf
from app.ingestion.resources import activate_resource, create_resource
from app.models.orm import ResourceChunk, SourceResource

_HASH_SUFFIX = re.compile(r"_[0-9a-f]{8}$")


async def _already_ingested_names(db) -> set[str]:
    result = await db.execute(
        select(SourceResource.name)
        .join(ResourceChunk, ResourceChunk.source_resource_id == SourceResource.id)
        .distinct()
    )
    return {row[0] for row in result.all()}


async def _ingest_one(db, *, name: str, resource_type: str, ingest_fn) -> int:
    resource = await create_resource(db, name=name, resource_type=resource_type, license_status="cleared")
    await activate_resource(db, resource.id)
    return await ingest_fn(resource.id)


async def _ingest_pdfs(db, pdf_dir: Path, seen: set[str]) -> None:
    paths = sorted(pdf_dir.rglob("*.pdf"))
    for i, path in enumerate(paths, 1):
        name = str(path.relative_to(pdf_dir))
        if name in seen:
            continue
        try:
            count = await _ingest_one(
                db,
                name=name,
                resource_type="slide_deck",
                ingest_fn=lambda rid, p=path: ingest_pdf(db, rid, str(p)),
            )
            print(f"[pdf {i}/{len(paths)}] {count} chunks: {name}")
        except Exception as exc:
            print(f"[pdf {i}/{len(paths)}] FAILED {name}: {exc}", file=sys.stderr)


async def _ingest_markdown(db, md_dir: Path, seen: set[str]) -> None:
    paths = sorted(md_dir.glob("*.md"))
    for i, path in enumerate(paths, 1):
        name = path.stem
        if name in seen:
            continue
        text = path.read_text(encoding="utf-8")
        display_title = _HASH_SUFFIX.sub("", name)
        try:
            count = await _ingest_one(
                db,
                name=name,
                resource_type="study_guide",
                ingest_fn=lambda rid, t=text, lp=display_title: embed_and_store_chunks(
                    db, rid, t, locator_prefix=lp
                ),
            )
            print(f"[md {i}/{len(paths)}] {count} chunks: {name}")
        except Exception as exc:
            print(f"[md {i}/{len(paths)}] FAILED {name}: {exc}", file=sys.stderr)


async def run(pdf_dir: Path | None, md_dir: Path | None) -> None:
    db_gen = get_db()
    db = await anext(db_gen)
    seen = await _already_ingested_names(db)

    if pdf_dir:
        await _ingest_pdfs(db, pdf_dir, seen)
    if md_dir:
        await _ingest_markdown(db, md_dir, seen)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdf-dir", type=Path, default=None, help="Directory to search recursively for *.pdf")
    parser.add_argument("--md-dir", type=Path, default=None, help="Directory (non-recursive) of converted *.md files")
    args = parser.parse_args()

    if not args.pdf_dir and not args.md_dir:
        parser.error("at least one of --pdf-dir / --md-dir is required")

    asyncio.run(run(args.pdf_dir, args.md_dir))


if __name__ == "__main__":
    main()
