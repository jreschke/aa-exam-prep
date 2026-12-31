"""
T035: offline/batch generation job. Runs the generation pipeline (T034)
repeatedly for a taxonomy category, drops any questions over the 5%
all/none-of-the-above cap (T033), and persists the rest as 'warned'
(Constitution III).

USAGE:
    python -m scripts.generate_batch --category-id <uuid> --category-name "Pharmacology" --count 20

Each candidate in the batch is grounded in a *different* retrieved chunk
(top_k=max(count * 4, 20), chunk_index=i) rather than always the top-ranked
one - retrieval's query is just the category name, which doesn't change
across the loop, so always taking chunks[0] meant every candidate in a
batch got the same source text and the LLM produced near-duplicate
questions from the same fact. top_k is intentionally wider than `count`:
chunks already used by a persisted question in this category (see
repository.used_chunk_keys) get filtered out before the chunk_index
rotation, so a second run over the same category grounds on fresh material
instead of re-covering the same top-ranked chunks. This only helps as much
as there's source material to rotate through - a category backed by only
one or two ingested chunks will still repeat once every chunk is used;
ingest more PDFs for that category to fix that at the source.

PrimeKG facts are turned off (2026-11-08): primekg.db isn't on the current
machine and only 1 of 1,677 questions ever used a fact. To turn them back on,
pass primekg_lookup_fn=lookup_primekg_facts and a get_primekg_db() session to
generate_question_candidate (app/generation/primekg_lookup.py).
"""
import argparse
import asyncio
import sys
import uuid

from openai import OpenAIError

from app.config import settings
from app.db import get_db
from app.generation.llm_client import generate as llm_generate
from app.generation.pipeline import GenerationError, generate_question_candidate
from app.generation.repository import persist_candidate, used_chunk_keys
from app.generation.retrieval import retrieve_relevant_chunks
from app.generation.validator import trim_to_cap
from app.models.orm import TaxonomyCategory
from app.models.schemas import QuestionCandidate


async def run_batch(category_id: uuid.UUID, category_name: str, count: int) -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    # Quizzes only draw from sub-categories, so a question tagged to a top-level
    # category would never be shown to anyone.
    category = await db.get(TaxonomyCategory, category_id)
    if category is None or category.parent_id is None:
        sys.exit(f"{category_id} is not a sub-category - questions there would never be served")

    def sync_llm_generate(prompt: str, prompt_template_id: str):
        return llm_generate(prompt, prompt_template_id)

    exclude_keys = frozenset(await used_chunk_keys(db, category_id))
    if exclude_keys:
        print(f"excluding {len(exclude_keys)} chunk(s) already used by existing questions in this category")

    candidates: list[QuestionCandidate] = []
    for i in range(count):
        try:
            candidate = await generate_question_candidate(
                db=db,
                taxonomy_category_id=category_id,
                taxonomy_category_name=category_name,
                retrieval_fn=retrieve_relevant_chunks,
                llm_generate_fn=sync_llm_generate,
                top_k=max(count * 4, 20),
                chunk_index=i,
                exclude_chunk_keys=exclude_keys,
            )
            candidates.append(candidate)
        except (GenerationError, OpenAIError) as exc:
            print(f"[{i+1}/{count}] skipped: {exc}", file=sys.stderr)

    kept = trim_to_cap(candidates, max_share=settings.all_none_of_above_max_share)
    if len(kept) < len(candidates):
        print(f"dropped {len(candidates) - len(kept)} all/none-of-the-above question(s) over the cap", file=sys.stderr)

    if not kept:
        print("no candidates generated - nothing to persist", file=sys.stderr)
        return

    for candidate in kept:
        question = await persist_candidate(db, candidate)
        print(f"persisted question {question.id} (status={question.status})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category-id", required=True, type=uuid.UUID)
    parser.add_argument("--category-name", required=True)
    parser.add_argument("--count", type=int, default=20)
    args = parser.parse_args()

    asyncio.run(run_batch(args.category_id, args.category_name, args.count))


if __name__ == "__main__":
    main()
