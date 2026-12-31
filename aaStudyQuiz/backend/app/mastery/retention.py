"""
Retention sampling weight (Constitution IX / FR-015, FR-015a). Returns a
multiplier applied to a sub-category's base sampling probability.
"""
from app.config import settings


def sampling_weight(mastery_status: str, retention_preference: str) -> float:
    """
    Unmastered sub-categories always sample at full weight (1.0), regardless
    of the user's retention preference - that preference only governs
    behavior once a sub-category is mastered.
    """
    if mastery_status != "mastered":
        return 1.0

    if retention_preference == "excluded":
        return 0.0

    return settings.mastered_retention_sample_rate  # default 0.25 (FR-015)
