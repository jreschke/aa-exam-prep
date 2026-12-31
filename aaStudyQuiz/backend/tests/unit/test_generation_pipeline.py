"""
T034: pipeline orchestration - retrieve -> draft -> validate -> return as
'warned'. Uses fake retrieval and LLM functions via dependency injection
(retrieval.py and llm_client.py's real implementations aren't callable yet
- see their module docstrings), so this exercises the orchestration logic
itself without needing a live DB or LLM call.
"""
import json
import uuid

import pytest

from app.config import settings
from app.generation.pipeline import GenerationError, generate_question_candidate
from app.generation.primekg_lookup import PrimeKGFact
from app.generation.retrieval import RetrievedChunk


class _FakeLLMResult:
    def __init__(self, content: str):
        self.content = content
        self.model = "moonshotai/kimi-k2.6"
        self.prompt_template_id = "mcq-gen-v1"


VALID_LLM_JSON = json.dumps(
    {
        "stem": "What is the recommended induction dose of propofol?",
        "options": [
            {"id": "a", "text": "1.5-2.5 mg/kg IV", "is_correct": True},
            {"id": "b", "text": "5-10 mg/kg IV", "is_correct": False},
            {"id": "c", "text": "0.1-0.2 mg/kg IV", "is_correct": False},
            {"id": "d", "text": "10-20 mg/kg IV", "is_correct": False},
        ],
        "explanation": "Per the cited slide, induction dose is 1.5-2.5 mg/kg IV.",
        "citation_locator": "slide 12",
        "is_all_none_of_above": False,
    }
)


async def _fake_retrieval(db, taxonomy_category_id, top_k=5):
    return [
        RetrievedChunk(
            text="Propofol induction dose: 1.5-2.5 mg/kg IV.",
            source_resource_id=uuid.uuid4(),
            locator="slide 12",
        )
    ]


async def _fake_no_retrieval(db, taxonomy_category_id, top_k=5):
    return []


async def _fake_multi_chunk_retrieval(db, taxonomy_category_id, top_k=5):
    return [
        RetrievedChunk(text=f"Fact #{i}", source_resource_id=uuid.uuid4(), locator=f"slide {i}")
        for i in range(top_k)
    ]


def _fake_llm_generate(prompt, prompt_template_id):
    return _FakeLLMResult(VALID_LLM_JSON)


def _fake_llm_generate_malformed(prompt, prompt_template_id):
    return _FakeLLMResult("not valid json at all")


@pytest.mark.asyncio
async def test_pipeline_produces_grounded_candidate():
    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=_fake_llm_generate,
    )
    assert candidate.stem.startswith("What is the recommended induction dose")
    assert candidate.citation.locator == "slide 12"
    assert sum(1 for o in candidate.options if o.is_correct) == 1
    assert candidate.generation_metadata.embedding_model == settings.nvidia_embedding_model


@pytest.mark.asyncio
async def test_pipeline_rejects_when_nothing_retrieved():
    # No source material -> nothing to ground the question in (Constitution I)
    with pytest.raises(GenerationError, match="no source material"):
        await generate_question_candidate(
            db=None,
            taxonomy_category_id=uuid.uuid4(),
            taxonomy_category_name="Pharmacology",
            retrieval_fn=_fake_no_retrieval,
            llm_generate_fn=_fake_llm_generate,
        )


@pytest.mark.asyncio
async def test_chunk_index_selects_a_different_chunk_than_default():
    # Regression test: generate_batch.py calls this once per item in a
    # batch with an unchanging query (the category name), so before this
    # fix every candidate always got chunks[0] and the LLM saw the exact
    # same source text every time - producing near-duplicate questions.
    seen_prompts: list[str] = []

    def _capturing_llm_generate(prompt, prompt_template_id):
        seen_prompts.append(prompt)
        return _FakeLLMResult(VALID_LLM_JSON)

    await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_multi_chunk_retrieval,
        llm_generate_fn=_capturing_llm_generate,
        top_k=5,
        chunk_index=0,
    )
    await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_multi_chunk_retrieval,
        llm_generate_fn=_capturing_llm_generate,
        top_k=5,
        chunk_index=3,
    )

    assert "Fact #0" in seen_prompts[0]
    assert "Fact #3" in seen_prompts[1]
    assert seen_prompts[0] != seen_prompts[1]


@pytest.mark.asyncio
async def test_chunk_index_wraps_around_when_it_exceeds_chunk_count():
    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,  # only ever returns 1 chunk
        llm_generate_fn=_fake_llm_generate,
        top_k=5,
        chunk_index=7,  # would be out of range without the modulo
    )
    assert candidate.citation.locator == "slide 12"


@pytest.mark.asyncio
async def test_exclude_chunk_keys_skips_already_used_chunks():
    seen_prompts: list[str] = []

    def _capturing_llm_generate(prompt, prompt_template_id):
        seen_prompts.append(prompt)
        return _FakeLLMResult(VALID_LLM_JSON)

    resource_id = uuid.uuid4()

    async def _fixed_resource_retrieval(db, taxonomy_category_id, top_k=5):
        return [
            RetrievedChunk(text="Fact #0", source_resource_id=resource_id, locator="slide 0"),
            RetrievedChunk(text="Fact #1", source_resource_id=resource_id, locator="slide 1"),
        ]

    await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fixed_resource_retrieval,
        llm_generate_fn=_capturing_llm_generate,
        chunk_index=0,
        exclude_chunk_keys=frozenset({(str(resource_id), "slide 0")}),
    )

    assert "Fact #1" in seen_prompts[0]
    assert "Fact #0" not in seen_prompts[0]


@pytest.mark.asyncio
async def test_exclude_chunk_keys_falls_back_when_everything_is_excluded():
    # A thin corpus where every chunk has already been used: better to
    # ground on a possible repeat than to hard-fail the whole batch.
    resource_id = uuid.uuid4()

    async def _single_chunk_retrieval(db, taxonomy_category_id, top_k=5):
        return [RetrievedChunk(text="Fact #0", source_resource_id=resource_id, locator="slide 0")]

    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_single_chunk_retrieval,
        llm_generate_fn=_fake_llm_generate,
        exclude_chunk_keys=frozenset({(str(resource_id), "slide 0")}),
    )
    assert candidate.citation.locator == "slide 0"  # the one excluded chunk - proves it didn't just fail


@pytest.mark.asyncio
async def test_pipeline_rejects_malformed_llm_output():
    with pytest.raises(GenerationError, match="parse"):
        await generate_question_candidate(
            db=None,
            taxonomy_category_id=uuid.uuid4(),
            taxonomy_category_name="Pharmacology",
            retrieval_fn=_fake_retrieval,
            llm_generate_fn=_fake_llm_generate_malformed,
        )


@pytest.mark.asyncio
async def test_pipeline_rejects_llm_output_with_wrong_correct_option_count():
    # Regression test: a real production crash. The LLM occasionally marks
    # zero (or 2+) options as_correct, which QuestionCandidate's pydantic
    # validator rejects - that raised pydantic.ValidationError, which
    # generate_question_candidate wasn't catching, so it crashed the whole
    # batch run instead of skipping this one candidate and continuing.
    bad_json = json.dumps(
        {
            "stem": "Which of these is correct?",
            "options": [
                {"id": "a", "text": "Option A", "is_correct": False},
                {"id": "b", "text": "Option B", "is_correct": False},
            ],
            "explanation": "N/A",
            "citation_locator": "slide 1",
            "is_all_none_of_above": False,
        }
    )

    def _fake_llm_generate_no_correct_option(prompt, prompt_template_id):
        return _FakeLLMResult(bad_json)

    with pytest.raises(GenerationError, match="schema validation"):
        await generate_question_candidate(
            db=None,
            taxonomy_category_id=uuid.uuid4(),
            taxonomy_category_name="Pharmacology",
            retrieval_fn=_fake_retrieval,
            llm_generate_fn=_fake_llm_generate_no_correct_option,
        )


# --- PrimeKG wiring ---

_FAKE_FACTS = [
    PrimeKGFact(node_id="123", edge_id="e1", description="Propofol --[treats]--> Induction"),
    PrimeKGFact(node_id="456", edge_id="e2", description="Propofol --[interacts_with]--> Fentanyl"),
]


async def _fake_primekg_lookup(db, primekg_db, taxonomy_category_id, top_k=5):
    return _FAKE_FACTS


@pytest.mark.asyncio
async def test_primekg_facts_offered_in_prompt_when_wired():
    seen_prompts: list[str] = []

    def _capturing_llm_generate(prompt, prompt_template_id):
        seen_prompts.append(prompt)
        return _FakeLLMResult(VALID_LLM_JSON)

    await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=_capturing_llm_generate,
        primekg_lookup_fn=_fake_primekg_lookup,
        primekg_db=object(),  # any non-None sentinel - the fake lookup fn ignores it
    )

    assert "Propofol --[treats]--> Induction" in seen_prompts[0]


@pytest.mark.asyncio
async def test_primekg_facts_not_looked_up_when_not_wired():
    # Every other test in this file omits primekg_lookup_fn/primekg_db -
    # this is the explicit regression guard for that default behavior.
    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=_fake_llm_generate,
    )
    assert candidate.citation.primekg_node_ids == []


@pytest.mark.asyncio
async def test_primekg_node_ids_recorded_only_for_facts_the_model_reports_using():
    used_json = json.dumps(
        {
            **json.loads(VALID_LLM_JSON),
            "primekg_facts_used": [2],
        }
    )

    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=lambda prompt, tid: _FakeLLMResult(used_json),
        primekg_lookup_fn=_fake_primekg_lookup,
        primekg_db=object(),
    )
    assert candidate.citation.primekg_node_ids == ["456"]  # fact #2, 1-indexed


@pytest.mark.asyncio
async def test_primekg_out_of_range_fact_number_is_dropped_not_fatal():
    used_json = json.dumps(
        {
            **json.loads(VALID_LLM_JSON),
            "primekg_facts_used": [99, "not-a-number", 1],
        }
    )

    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=lambda prompt, tid: _FakeLLMResult(used_json),
        primekg_lookup_fn=_fake_primekg_lookup,
        primekg_db=object(),
    )
    assert candidate.citation.primekg_node_ids == ["123"]  # only the valid fact #1 survives


def _llm_returning(payload):
    return lambda prompt, prompt_template_id: _FakeLLMResult(json.dumps(payload))


@pytest.mark.asyncio
async def test_citation_always_comes_from_the_real_chunk_not_the_model():
    payload = {**json.loads(VALID_LLM_JSON), "citation_locator": "Slide 99: invented"}
    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=_llm_returning(payload),
    )
    assert candidate.citation.locator == "slide 12"


@pytest.mark.asyncio
async def test_non_object_reply_is_skippable_not_a_crash():
    with pytest.raises(GenerationError):
        await generate_question_candidate(
            db=None,
            taxonomy_category_id=uuid.uuid4(),
            taxonomy_category_name="Pharmacology",
            retrieval_fn=_fake_retrieval,
            llm_generate_fn=_llm_returning([1, 2, 3]),
        )


@pytest.mark.asyncio
async def test_malformed_facts_list_is_ignored_not_a_crash():
    payload = {**json.loads(VALID_LLM_JSON), "primekg_facts_used": 3}
    candidate = await generate_question_candidate(
        db=None,
        taxonomy_category_id=uuid.uuid4(),
        taxonomy_category_name="Pharmacology",
        retrieval_fn=_fake_retrieval,
        llm_generate_fn=_llm_returning(payload),
    )
    assert candidate.citation.primekg_node_ids == []
