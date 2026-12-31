"""
T038: validates the seed taxonomy data against the constitution's
requirement for an exam-blueprint-aligned taxonomy (Principle IV), sourced
from NCCAA's official Certification Exam Content Outline (Rev. 2021) -
see scripts/seed_taxonomy.py's SEED_DATA for the citation.
"""
from scripts.seed_taxonomy import SEED_DATA


def test_top_level_weights_sum_to_one():
    total = sum(category["weight"] for category in SEED_DATA)
    assert abs(total - 1.0) < 1e-9


def test_top_level_names_are_unique():
    names = [c["name"] for c in SEED_DATA]
    assert len(names) == len(set(names))


def test_every_top_level_category_has_subcategories():
    for category in SEED_DATA:
        assert len(category["subcategories"]) > 0, f"{category['name']} has no subcategories"


def test_subcategory_names_unique_within_parent():
    for category in SEED_DATA:
        subs = category["subcategories"]
        assert len(subs) == len(set(subs)), f"duplicate subcategory in {category['name']}"


def test_six_major_content_areas_matches_nccaa_outline():
    # Sanity check against the real NCCAA outline - if this fails, the seed
    # data has drifted from the official source and needs re-checking.
    names = {c["name"] for c in SEED_DATA}
    assert names == {
        "Principles of Anesthesia",
        "Physiology, Pathophysiology, & Management",
        "Instrumentation, Monitoring, & Anesthetic Delivery Systems",
        "Subspecialty Care",
        "Pharmacology",
        "Regional Anesthesia & Pain Management",
    }
