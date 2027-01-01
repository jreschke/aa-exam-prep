"""Register matched citations. Publishing private PDFs requires an explicit allowlist."""

import argparse
import asyncio
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import text

from app.config import settings
from app.db import _session_maker
from app.presentations import storage_target


async def store(data, digest):
    if settings.presentation_dir:
        directory = Path(settings.presentation_dir)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = directory / f"{digest}.pdf"
        if not path.exists():
            with path.open("xb") as f:
                f.write(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Stored PDF differs from audited file")
        return
    url, headers = storage_target(digest)
    async with httpx.AsyncClient(timeout=120) as client:
        bucket = await client.get(
            f"{settings.supabase_url.rstrip('/')}/storage/v1/bucket/{settings.presentation_bucket}",
            headers=headers,
        )
        bucket.raise_for_status()
        if bucket.json().get("public") is not False:
            raise ValueError("A private bucket is required")
        response = await client.post(
            url,
            headers={**headers, "Content-Type": "application/pdf", "x-upsert": "true"},
            content=data,
        )
        response.raise_for_status()


async def register(root, report, approved, apply):
    groups = defaultdict(list)
    with report.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["result"] == "Matched" and row["status"] != "excluded":
                groups[UUID(row["source_id"])].append(row)
    if approved - set(groups):
        raise ValueError("Unknown source or no verified pages")
    print(f"{len(groups)} sources, {len(approved)} selected for private file storage")
    if not apply:
        print("Preview only. No writes.")
        return
    async with _session_maker() as db:
        for sid, rows in groups.items():
            first = rows[0]
            digest = first["sha256"]
            path = (root / first["relative_pdf"]).resolve()
            if not path.is_relative_to(root.resolve()) or path.suffix.lower() != ".pdf":
                raise ValueError("Invalid relative PDF path")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest or any(
                r["sha256"] != digest for r in rows
            ):
                raise ValueError(f"Rerun matching for {sid}")
            active = await db.scalar(
                text("""SELECT 1 FROM source_resource WHERE id=:sid AND
              ingestion_version=:v AND is_active AND license_status='cleared'"""),
                dict(sid=sid, v=int(first["version"])),
            )
            if not active:
                print("Skipped inactive or stale source", sid)
                continue
            if sid in approved:
                await store(data, digest)
            await db.execute(
                text("""
              INSERT INTO presentation_file(source_id,version,title,sha256,pages,passages,published)
              VALUES (:sid,:version,:title,:digest,:pages,CAST(:passages AS jsonb),:published)
              ON CONFLICT(source_id,version) DO UPDATE SET
                title=excluded.title,sha256=excluded.sha256,pages=excluded.pages,passages=excluded.passages,
                published=excluded.published OR (presentation_file.published AND presentation_file.sha256=excluded.sha256)
            """),
                dict(
                    sid=sid,
                    version=int(first["version"]),
                    title=first["title"],
                    digest=digest,
                    pages=int(first["pages"]),
                    passages=json.dumps({r["locator"]: r["passage_hash"] for r in rows}),
                    published=sid in approved,
                ),
            )
        await db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--report", type=Path, default=Path("exports/presentations.csv"))
    parser.add_argument(
        "--publish",
        type=UUID,
        action="append",
        default=[],
        help="Source UUID cleared for full-deck viewing. Repeat per file.",
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(register(args.root, args.report, set(args.publish), args.apply))
