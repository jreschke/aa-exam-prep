from scripts.bulk_ingest import _HASH_SUFFIX


def test_hash_suffix_stripped_from_display_title():
    assert _HASH_SUFFIX.sub("", "ACLS Key Concepts_52231680") == "ACLS Key Concepts"


def test_hash_suffix_pattern_ignores_names_without_a_hash():
    assert _HASH_SUFFIX.sub("", "ACLS Key Concepts") == "ACLS Key Concepts"
