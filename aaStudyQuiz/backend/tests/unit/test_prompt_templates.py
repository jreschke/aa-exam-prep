"""
T031: the generation prompt template must encode Constitution V's
item-writing rules (single best answer, homogeneous distractors, sparing
negative stems) and must be identifiable by a stable prompt_template_id so
every generated item can be traced back to the exact prompt that produced
it (Constitution's Content Pipeline Constraints / FR-017).
"""
from app.generation.primekg_lookup import PrimeKGFact
from app.generation.prompt_templates import MCQ_GENERATION_TEMPLATE_ID, render_mcq_prompt


def test_render_includes_source_chunk_and_category():
    prompt = render_mcq_prompt(
        source_text="The recommended induction dose of propofol is 1.5-2.5 mg/kg IV.",
        taxonomy_category="Pharmacology",
    )
    assert "propofol" in prompt
    assert "Pharmacology" in prompt


def test_render_encodes_item_writing_rules():
    prompt = render_mcq_prompt(source_text="Some fact.", taxonomy_category="Airway")
    # Spot-check that the constitution's rules actually appear in the instructions,
    # not just that a prompt was produced
    assert "exactly one" in prompt.lower()
    assert "distractor" in prompt.lower()


def test_template_id_is_stable():
    # Same template version should always report the same id, since
    # generation_metadata.prompt_template_id depends on this being stable
    assert MCQ_GENERATION_TEMPLATE_ID == "mcq-gen-v4"


def test_render_omits_facts_section_when_no_primekg_facts():
    prompt = render_mcq_prompt(source_text="Some fact.", taxonomy_category="Airway")
    assert "Related facts" not in prompt


def test_render_includes_numbered_primekg_facts_when_present():
    facts = [
        PrimeKGFact(node_id="1", edge_id="e1", description="Propofol --[treats]--> Induction"),
        PrimeKGFact(node_id="2", edge_id="e2", description="Propofol --[interacts_with]--> Fentanyl"),
    ]
    prompt = render_mcq_prompt(source_text="Some fact.", taxonomy_category="Pharmacology", primekg_facts=facts)
    assert "1. Propofol --[treats]--> Induction" in prompt
    assert "2. Propofol --[interacts_with]--> Fentanyl" in prompt
