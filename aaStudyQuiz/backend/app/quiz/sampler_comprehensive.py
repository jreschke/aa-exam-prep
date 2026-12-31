"""
Comprehensive quiz sampler (Constitution VI/IX, FR-009, FR-014, FR-015).
Defaults to an even split across sub-categories, then applies each
category's mastery-based sampling_weight (T051) on top, renormalizing so
shares still sum to 1.0. Falls back to even distribution if every category
ends up at zero weight (e.g., everything mastered and excluded) so a quiz
can still be generated rather than failing.
"""
import random

from app.mastery.retention import sampling_weight


def compute_sample_distribution(
    categories: list[str],
    mastery_by_category: dict[str, dict],
) -> dict[str, float]:
    if not categories:
        return {}

    even_share = 1.0 / len(categories)
    weights: dict[str, float] = {}

    for category in categories:
        record = mastery_by_category.get(category)
        if record is None:
            weights[category] = even_share  # no history -> treated as unmastered (edge case)
        else:
            w = sampling_weight(
                mastery_status=record["mastery_status"],
                retention_preference=record["retention_preference"],
            )
            weights[category] = even_share * w

    total = sum(weights.values())
    if total <= 0:
        # Every category weighted to zero - fall back to even distribution
        return {c: even_share for c in categories}

    return {c: w / total for c, w in weights.items()}


def select_comprehensive_pool(
    distribution: dict[str, float], pools: dict[str, list[str]], total_count: int
) -> list[str]:
    """
    Turns compute_sample_distribution's proportions into an actual flat
    list of question ids. Each category contributes round(share *
    total_count) questions, capped at what's actually available in that
    category's pool. Any shortfall from categories running out of
    questions is backfilled from other categories with remaining supply
    and a share above zero, so an excluded category stays excluded. Rounding
    can overshoot (20 questions over 39 categories rounds to 1 each), so the
    shuffled result is cut to total_count.
    """
    selected: list[str] = []
    remaining_pools: dict[str, list[str]] = {}

    for category, share in distribution.items():
        pool = list(pools.get(category, []))
        random.shuffle(pool)
        take = min(round(share * total_count), len(pool))
        selected.extend(pool[:take])
        if share > 0:
            remaining_pools[category] = pool[take:]

    # Backfill shortfall from any category with leftover supply
    shortfall = total_count - len(selected)
    if shortfall > 0:
        leftover = [q for pool in remaining_pools.values() for q in pool]
        random.shuffle(leftover)
        selected.extend(leftover[:shortfall])

    random.shuffle(selected)
    return selected[:total_count]
