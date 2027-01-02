"""
select_comprehensive_pool turns compute_sample_distribution's proportions
into an actual flat list of question ids to serve, respecting each
category's real available-question count (can't select more than exist).
"""

import pytest

from app.quiz.sampler_comprehensive import select_comprehensive_pool


def test_select_pool_distributes_by_proportion():
    distribution = {"airway": 0.5, "pharmacology": 0.5}
    pools = {
        "airway": [f"a{i}" for i in range(10)],
        "pharmacology": [f"p{i}" for i in range(10)],
    }

    selected = select_comprehensive_pool(distribution, pools, total_count=10)

    assert len(selected) == 10
    airway_count = sum(1 for q in selected if q.startswith("a"))
    pharm_count = sum(1 for q in selected if q.startswith("p"))
    assert airway_count + pharm_count == 10
    assert len(set(selected)) == len(selected)  # no duplicates


def test_select_pool_never_exceeds_available_questions_in_a_category():
    # airway only has 2 questions even though distribution wants more
    distribution = {"airway": 0.8, "pharmacology": 0.2}
    pools = {"airway": ["a1", "a2"], "pharmacology": [f"p{i}" for i in range(20)]}

    selected = select_comprehensive_pool(distribution, pools, total_count=10)

    airway_count = sum(1 for q in selected if q.startswith("a"))
    assert airway_count <= 2
    assert len(set(selected)) == len(selected)


def test_select_pool_handles_empty_pools_gracefully():
    distribution = {"airway": 1.0}
    pools = {"airway": []}

    selected = select_comprehensive_pool(distribution, pools, total_count=10)
    assert selected == []


def test_select_pool_backfills_shortfall_from_other_categories():
    # airway wants 8 (0.8 * 10) but only has 2 -> the other 6 slots should
    # be backfilled from pharmacology rather than just returning fewer
    # than total_count when enough questions exist overall.
    distribution = {"airway": 0.8, "pharmacology": 0.2}
    pools = {"airway": ["a1", "a2"], "pharmacology": [f"p{i}" for i in range(20)]}

    selected = select_comprehensive_pool(distribution, pools, total_count=10)

    assert len(selected) == 10


def _even_39_categories():
    # The real seeded taxonomy has 39 sub-categories - see scripts/seed_taxonomy.py.
    categories = [f"c{i}" for i in range(39)]
    return {c: 1 / 39 for c in categories}, {c: [f"{c}-q{i}" for i in range(50)] for c in categories}


@pytest.mark.parametrize("asked", [1, 19, 20, 39, 40, 60, 200])
def test_returns_exactly_the_number_asked_for(asked):
    distribution, pools = _even_39_categories()
    assert len(select_comprehensive_pool(distribution, pools, total_count=asked)) == asked


def test_excluded_category_never_supplies_backfill():
    # 'a' has zero share because the student excluded it, and 'b' runs out.
    pools = {"a": [f"a{i}" for i in range(30)], "b": ["b1", "b2"]}
    selected = select_comprehensive_pool({"a": 0.0, "b": 1.0}, pools, total_count=10)
    assert sorted(selected) == ["b1", "b2"]


def test_questions_are_mixed_rather_than_grouped_by_category():
    distribution, pools = _even_39_categories()
    orders = {
        tuple(q.split("-")[0] for q in select_comprehensive_pool(distribution, pools, total_count=39))
        for _ in range(5)
    }
    assert len(orders) > 1


def test_small_draws_respect_topic_weights_independent_of_supply():
    import random
    from collections import Counter

    rng = random.getstate()
    try:
        random.seed(341)
        pools = {c: [c + str(i) for i in range(n)] for c, n in zip("abc", [100, 10, 10])}
        for weights, expected in [([1, 1, 1], 1 / 3), ([0.25, 1, 1], 1 / 9)]:
            distribution = dict(zip("abc", weights))
            counts = Counter(select_comprehensive_pool(distribution, pools, 1)[0][0] for _ in range(10000))
            assert abs(counts["a"] / 10000 - expected) < 0.02
            assert abs(counts["b"] / 10000 - (1 - expected) / 2) < 0.02
    finally:
        random.setstate(rng)


def test_cap_after_supply_runs_short():
    assert select_comprehensive_pool({"t": 1}, {"t": ["a", "b"]}, 20, special={"a"}) == ["b"]
