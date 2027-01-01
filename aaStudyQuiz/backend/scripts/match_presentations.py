"""Read-only evidence audit. Never upload or change quiz data here."""

import argparse
import asyncio
import csv
import hashlib
import json
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from pypdf import PdfReader
from sqlalchemy import text

from app.db import _session_maker

INVENTORY = """
SELECT q.id::text question_id, q.status, q.version, q.citation->>'locator' locator,
 s.id::text source_id,s.name,s.ingestion_version,c.chunk_text
 FROM question q LEFT JOIN source_resource s ON s.id::text=q.citation->>'source_resource_id'
 LEFT JOIN resource_chunk c ON c.source_resource_id=s.id AND c.locator=q.citation->>'locator'
"""


async def inventory():
    async with _session_maker() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        return [dict(row) for row in (await db.execute(text(INVENTORY))).mappings()]


def normalize(value):
    return "".join(unicodedata.normalize("NFC", value).split())


def audit(rows, root, aliases=None):
    pdfs = {
        f.relative_to(root).as_posix(): f
        for f in root.rglob("*")
        if f.suffix.lower() == ".pdf"
        and not f.name.startswith("._")
        and f.resolve().is_relative_to(root.resolve())
    }
    groups = defaultdict(list)
    for row in rows:
        groups[row["source_id"]].append(row)
    result = []
    for source_id, items in groups.items():
        name = ((aliases or {}).get(source_id) or items[0]["name"] or "").replace(chr(92), "/")
        title = re.sub(
            r"_[a-f0-9]{8}$", "", re.sub(r"\.pdf$", "", name.split("/")[-1], flags=re.I)
        ).strip()
        file = pdfs.get(name) or pdfs.get(name.replace("'", "_"))
        reader = None
        digest = ""
        if file:
            try:
                with file.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                reader = PdfReader(file)
                count = len(reader.pages)
            except Exception:
                reader = None
        for row in items:
            loc = row["locator"] or ""
            match = re.fullmatch(r"page ([1-9]\d*)(?:, part [1-9]\d*)?", loc)
            page = int(match[1]) if match else None
            passage = normalize(row["chunk_text"] or "")
            reason = (
                "Missing passage"
                if not passage
                else "No page locator" if not page else "PDF unavailable"
            )
            if reader and page and passage:
                try:
                    reason = (
                        "Matched"
                        if page <= count
                        and passage in normalize(reader.pages[page - 1].extract_text() or "")
                        else "Check page text"
                    )
                except Exception:
                    reason = "Unreadable page"
            result.append(
                dict(
                    question_id=row["question_id"],
                    status=row["status"],
                    title=title,
                    page=page or "",
                    result=reason,
                    source_id=source_id,
                    version=row["ingestion_version"],
                    locator=loc if match else "",
                    relative_pdf=file.relative_to(root).as_posix() if file else "",
                    sha256=digest,
                    pages=count if reader else "",
                    passage_hash=hashlib.sha256((row["chunk_text"] or "").encode()).hexdigest(),
                )
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--aliases", type=Path, help="JSON map of source UUID to reviewed relative PDF path"
    )
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--out", type=Path, default=Path("exports/presentations.csv"))
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    rows = json.loads(args.inventory.read_text()) if args.inventory else asyncio.run(inventory())
    report = audit(rows, args.root, json.loads(args.aliases.read_text()) if args.aliases else {})
    print(Counter((r["status"], r["result"]) for r in report))
    if report:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=report[0])
            writer.writeheader()
            writer.writerows(report)
