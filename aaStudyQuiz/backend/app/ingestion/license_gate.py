"""
License gate (Constitution VII / FR-018): a resource cannot enter the
ingestion pipeline while its license_status is anything other than
'cleared'. This is the app-level check that fails fast with a clear
message; migrations/001_source_resource.sql's trg_license_gate trigger is
the final DB-level backstop in case this check is ever bypassed.
"""


class LicenseGateError(Exception):
    pass


def ensure_ingestable(license_status: str) -> None:
    if license_status != "cleared":
        raise LicenseGateError(
            f"resource cannot be ingested: license_status is '{license_status}', "
            f"not 'cleared' (Constitution VII / FR-018)"
        )
