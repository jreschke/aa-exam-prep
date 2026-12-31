"""
Generation pipeline orchestration (T034): retrieve -> draft -> validate.
Persisting the result as `warned` (the last step per plan.md's Phase 2
task ordering) is intentionally NOT done here - that's the ingestion/
generation route's job (not yet built) once T025-style repository patterns
exist for Question. This function's job stops at "produced and validated
a QuestionCandidate, ready to persist."

retrieval_fn and llm_generate_fn are injected rather than imported directly
from retrieval.py/llm_client.py, so this orchestration logic is fully
testable today with fakes, independent of whether the real retrieval query
or a live LLM call is available yet.
"""
import json
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import pydantic

from app.config import settings
from app.generation.primekg_lookup import PrimeKGFact, PrimeKGLookupFn
from app.generation.prompt_templates import MCQ_GENERATION_TEMPLATE_ID, render_mcq_prompt
from app.generation.retrieval import RetrievedChunk
from app.generation.validator import ValidationError, validate_single
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption


class GenerationError(Exception):
    pass


RetrievalFnType = Callable[..., Coroutine[Any, Any, list[RetrievedChunk]]]
LLMGenerateFnType = Callable[[str, str], Any]  # (prompt, prompt_template_id) -> LLMCallResult-like


async def generate_question_candidate(
    db,
    taxonomy_category_id: uuid.UUID,
    taxonomy_category_name: str,
    retrieval_fn: RetrievalFnType,
    llm_generate_fn: LLMGenerateFnType,
    prompt_template_id: str = MCQ_GENERATION_TEMPLATE_ID,
    top_k: int = 5,
    chunk_index: int = 0,
    exclude_chunk_keys: frozenset[tuple[str, str]] = frozenset(),
    primekg_lookup_fn: PrimeKGLookupFn | None = None,
    primekg_db=None,
    primekg_top_k: int = 5,
) -> QuestionCandidate:
    """
    `chunk_index` selects which retrieved chunk grounds this candidate
    (mod the number of chunks actually returned). Always defaulting to
    chunks[0] here caused a real bug: scripts/generate_batch.py called this
    once per item in a batch with the same query (the category name) every
    time, so every candidate got the exact same top-ranked chunk and the
    LLM produced near-duplicate questions from the same fact. Batch callers
    should pass a different chunk_index per item (see generate_batch.py).

    `exclude_chunk_keys` (source_resource_id, locator) pairs already used
    by a persisted question - see repository.used_chunk_keys. Filtered out
    before chunk_index indexes into the list, so a second generate_batch
    run for the same category grounds on different material instead of
    re-mining the same top-ranked chunks into more near-duplicates. Falls
    back to the unfiltered list if filtering would leave nothing - a
    possible duplicate beats a hard failure when the corpus is thin.
    """
    # 1. Retrieve - Constitution I requires a grounding source before anything else happens
    chunks = await retrieval_fn(db, taxonomy_category_id, top_k=top_k)
    if not chunks:
        raise GenerationError(
            f"no source material retrieved for category {taxonomy_category_id}; "
            f"refusing to generate an ungrounded item (Constitution I)"
        )
    if exclude_chunk_keys:
        unused_chunks = [c for c in chunks if (str(c.source_resource_id), c.locator) not in exclude_chunk_keys]
        chunks = unused_chunks or chunks
    primary_chunk = chunks[chunk_index % len(chunks)]

    # 1b. PrimeKG facts are supplementary, not a substitute for the chunk
    # above - Constitution I's grounding requirement is still satisfied by
    # primary_chunk alone. Skipped whenever the caller doesn't wire in a
    # lookup fn + primekg_db (e.g. every existing unit test), not just when
    # the lookup itself finds nothing.
    primekg_facts: list[PrimeKGFact] = []
    if primekg_lookup_fn is not None and primekg_db is not None:
        primekg_facts = await primekg_lookup_fn(db, primekg_db, taxonomy_category_id, top_k=primekg_top_k)

    # 2. Draft - call the LLM with the item-writing rules baked into the prompt
    prompt = render_mcq_prompt(
        source_text=primary_chunk.text, taxonomy_category=taxonomy_category_name, primekg_facts=primekg_facts
    )
    llm_result = llm_generate_fn(prompt, prompt_template_id)

    # 3. Parse the model's JSON response into our schema
    try:
        parsed = json.loads(llm_result.content)
    except json.JSONDecodeError as exc:
        raise GenerationError(f"failed to parse LLM output as JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise GenerationError(f"LLM output was not a JSON object: {type(parsed).__name__}")

    # The model reports which numbered facts (1-indexed, per the prompt) it
    # actually drew on - only those become citation provenance, not every
    # fact merely offered as context. Malformed/out-of-range entries are
    # dropped rather than failing the whole candidate: this is provenance
    # metadata, not a grounding requirement.
    used_fact_numbers = parsed.get("primekg_facts_used")
    if not isinstance(used_fact_numbers, list):
        used_fact_numbers = []
    primekg_node_ids = [
        primekg_facts[n - 1].node_id
        for n in used_fact_numbers
        if isinstance(n, int) and 1 <= n <= len(primekg_facts)
    ]

    try:
        candidate = QuestionCandidate(
            stem=parsed["stem"],
            options=[QuestionOption(**opt) for opt in parsed["options"]],
            explanation=parsed["explanation"],
            citation=Citation(
                source_resource_id=str(primary_chunk.source_resource_id),
                # Always the real chunk's location, never anything the model says (Constitution II).
                locator=primary_chunk.locator,
                primekg_node_ids=primekg_node_ids,
            ),
            taxonomy_category_id=str(taxonomy_category_id),
            generation_metadata=GenerationMetadata(
                model=llm_result.model,
                model_version=llm_result.model,  # NVIDIA's model string doubles as the version tag
                prompt_template_id=llm_result.prompt_template_id,
                embedding_model=settings.nvidia_embedding_model,
            ),
            is_all_none_of_above=parsed.get("is_all_none_of_above", False),
        )
    except (KeyError, TypeError) as exc:
        raise GenerationError(f"LLM output missing expected fields: {exc}") from exc
    except pydantic.ValidationError as exc:
        # e.g. the LLM marked zero (or more than one) option as correct -
        # a real, expected-to-happen-sometimes LLM output-quality failure,
        # not a bug. Must be skippable like the other GenerationErrors
        # above, not an uncaught crash that kills the whole batch run.
        raise GenerationError(f"LLM output failed schema validation: {exc}") from exc

    # 4. Validate against Constitution V rules (T033)
    try:
        validate_single(candidate)
    except ValidationError as exc:
        raise GenerationError(f"generated candidate failed validation: {exc}") from exc

    return candidate
