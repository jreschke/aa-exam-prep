"""
T018 (Constitution III / FR-004): a dispute submission must include both
what the user believes is wrong AND their own supporting source. Neither
field may be blank/whitespace-only.
"""
import pytest
from pydantic import ValidationError

from app.models.schemas import DisputeCreate


def test_valid_dispute_accepted():
    d = DisputeCreate(
        question_id="q-1",
        claimed_error="The dosage listed doesn't match the cited slide.",
        user_source="Slide 12 of Pharmacology deck states 0.5mg/kg, not 5mg/kg.",
    )
    assert d.question_id == "q-1"


def test_missing_claimed_error_rejected():
    with pytest.raises(ValidationError):
        DisputeCreate(question_id="q-1", claimed_error="", user_source="my textbook p.4")


def test_missing_user_source_rejected():
    with pytest.raises(ValidationError):
        DisputeCreate(question_id="q-1", claimed_error="answer seems wrong", user_source="")


def test_whitespace_only_fields_rejected():
    with pytest.raises(ValidationError):
        DisputeCreate(question_id="q-1", claimed_error="   ", user_source="   ")
