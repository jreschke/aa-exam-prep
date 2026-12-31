"""
Unit test for the license gate (Constitution VII / FR-018). This is the
app-level check that gives a clear error *before* attempting an insert,
complementing the DB-level trigger tested in test_license_gate.py.
"""
import pytest

from app.ingestion.license_gate import LicenseGateError, ensure_ingestable


def test_cleared_resource_passes():
    ensure_ingestable(license_status="cleared")  # should not raise


def test_unresolved_resource_rejected():
    with pytest.raises(LicenseGateError, match="unresolved"):
        ensure_ingestable(license_status="unresolved")


def test_excluded_resource_rejected():
    with pytest.raises(LicenseGateError, match="excluded"):
        ensure_ingestable(license_status="excluded")
