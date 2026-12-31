"""
T022 (Constitution IX / FR-015, FR-015a): mastered sub-categories sample at
1/4 the rate of unmastered ones by default; a user setting can exclude them
entirely instead.
"""
from app.mastery.retention import sampling_weight


def test_unmastered_gets_full_weight():
    assert sampling_weight(mastery_status="unmastered", retention_preference="reduced_rate") == 1.0


def test_mastered_reduced_rate_gets_quarter_weight():
    assert sampling_weight(mastery_status="mastered", retention_preference="reduced_rate") == 0.25


def test_mastered_excluded_gets_zero_weight():
    assert sampling_weight(mastery_status="mastered", retention_preference="excluded") == 0.0


def test_unmastered_ignores_retention_preference():
    # retention_preference only matters once mastered; unmastered is always full weight
    assert sampling_weight(mastery_status="unmastered", retention_preference="excluded") == 1.0
