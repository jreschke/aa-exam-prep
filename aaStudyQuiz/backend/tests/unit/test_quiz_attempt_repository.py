"""
build_category_label is the one branchy piece of app.quiz_attempts's write
path (comprehensive vs. single-category vs. multi-category label) - covered
directly here since it's a pure function, no DB needed.
"""
from app.quiz_attempts.repository import build_category_label


def test_no_categories_labels_as_comprehensive():
    assert build_category_label([], {}) == "Comprehensive quiz"


def test_single_category_uses_its_name():
    assert build_category_label(["c1"], {"c1": "Airway Management"}) == "Airway Management"


def test_multiple_categories_uses_first_plus_count():
    label = build_category_label(["c1", "c2", "c3"], {"c1": "Airway Management", "c2": "Pharmacology", "c3": "Monitoring"})
    assert label == "Airway Management + 2 more"
