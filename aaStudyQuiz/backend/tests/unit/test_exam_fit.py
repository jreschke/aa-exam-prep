from types import SimpleNamespace

from scripts.audit_exam_fit import assess


def test_screen_distinguishes_course_logistics_from_clinical_language():
    q = SimpleNamespace(
        options=[dict(text=c, is_correct=c == "A") for c in "ABCD"],
        explanation="This rationale has sufficient length for this screen.",
        citation=dict(source_resource_id="fixture", locator="1"),
    )
    for stem, expected in [
        ("Which topics are discussed in today's lecture?", "replace"),
        ("According to the source material, which block is indicated?", "rewrite"),
        ("What is the best course of action?", "routine"),
        ("Which drug class is indicated for this presentation?", "routine"),
        ("Which drug class is indicated?", "routine"),
        ("Which is NOT associated with this condition?", "check"),
    ]:
        q.stem = stem
        assert assess(q, 1)[0] == expected
    assert assess(q, 2)[0] == "rewrite"
