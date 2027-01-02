"""Sample by topic weight independently of question supply."""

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
        return weights
    return {c: w / total for c, w in weights.items()}


def select_comprehensive_pool(distribution, pools, total_count, *, special=None, cap=0.05):
    """Weighted draws without replacement. Keep the cap even when supply runs short."""
    special = special or set()
    remaining = {c: list(pool) for c, pool in pools.items() if distribution.get(c, 0) > 0 and pool}
    for pool in remaining.values():
        random.shuffle(pool)
    selected = []
    flagged = 0
    while remaining and len(selected) < total_count:
        topics = list(remaining)
        topic = random.choices(topics, weights=[distribution[c] for c in topics])[0]
        qid = remaining[topic].pop()
        if not remaining[topic]:
            del remaining[topic]
        if qid in special:
            if flagged + 1 > total_count * cap:
                continue
            flagged += 1
        selected.append(qid)
    while flagged > len(selected) * cap:
        selected.remove(next(q for q in selected if q in special))
        flagged -= 1
    return selected
