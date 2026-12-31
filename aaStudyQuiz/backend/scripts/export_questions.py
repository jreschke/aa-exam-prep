"""
One-off backup: dumps every `question` row to a timestamped JSON file.

IMPORTANT: run this BEFORE repointing .env's DATABASE_URL at any other
database (e.g. a local experiment stack) - it backs up whatever DB is
currently configured, so pointing it at an empty local DB would silently
produce an empty backup instead of protecting the real data.

USAGE:
    python -m scripts.export_questions
"""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from app.config import settings
from app.db import get_db
from app.models.orm import Question

_COLUMNS = [c.name for c in Question.__table__.columns]


async def main() -> None:
    host = urlsplit(settings.database_url.replace("postgresql+asyncpg://", "postgresql://")).hostname
    print(f"Exporting questions from: {host}")

    db_gen = get_db()
    db = await anext(db_gen)
    result = await db.execute(select(Question))
    rows = result.scalars().all()

    data = [{col: getattr(row, col) for col in _COLUMNS} for row in rows]

    out_dir = Path(__file__).resolve().parent.parent / "exports"
    out_dir.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = out_dir / f"questions_backup_{timestamp}.json"
    out_path.write_text(json.dumps(data, default=str, indent=2), encoding="utf-8")

    print(f"Wrote {len(data)} questions to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
