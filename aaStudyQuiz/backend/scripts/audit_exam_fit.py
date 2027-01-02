"""Offline, deterministic triage. Never changes a question or issues a clinical verdict."""

import asyncio
import re
from collections import Counter
from sys import argv

from sqlalchemy import select, text

from app.db import _session_maker
from app.models.orm import Question
from app.quiz.repository import eligible

COURSE = re.compile(
    r"\b(?:MSAN\s*\d+|syllabus|title slide|course (?:outline|objectives?|requirements?|focused|description)|"
    r"title of this presentation|what textbook|which topic is|recommended readings for this topic|key topic for review|discussion topics?|future slides?|today.s lecture|lecture title|"
    r"topics? (?:is|are|will be) (?:covered|included|discussed|addressed)|"
    r"(?:instructor|lecturer|presenter|professor|curriculum|homework|grading|tuition)|"
    r"objectives? (?:of|for) (?:this|the|a) (?:lecture|presentation|course|session))\b",
    re.I,
)
REFERENCE = re.compile(
    r"\b(?:topics?|study material|assigned reading|recommended readings?|learning objectives?|slides?|lectures?|handouts?|powerpoint|textbook|course material|presented by|presentation on|"
    r"(?:the|this|given|provided|above|following|a) (?:passage|excerpt|document|text|source material|material|table|diagram|figure|chart|image|video|notes|reading|chapter|module|review content)|"
    r"(?:table|figure|chapter) [0-9]+)\b",
    re.I,
)
COMBINED = re.compile(
    r"\b(?:all|none) of (?:the )?(?:above|these)|^(?:both )?[a-d] (?:and|&|or) [a-d]$", re.I
)


def assess(q, duplicates):
    stem = q.stem
    opts = [o["text"].strip().lower() for o in q.options]
    replace, rewrite, check = [], [], []
    if COURSE.search(stem):
        replace.append("Course or lecture detail. Replace with a decision or concept from the CAA outline.")
    if REFERENCE.search(stem):
        rewrite.append(
            "Source-dependent wording. Include necessary findings in the stem and move attribution to the citation."
        )
    if duplicates > 1:
        rewrite.append("Repeated stem. Compare answers and retain the strongest question.")
    if len(set(opts)) != len(opts) or not all(opts) or sum(o["is_correct"] for o in q.options) != 1:
        rewrite.append("Check for missing or duplicate choices and require one defensible answer.")
    if any(COMBINED.search(o) for o in opts):
        rewrite.append("Replace combination choices with independent, plausible alternatives.")
    if re.search(
        r"\b(?:except|false|incorrect|not (?:a|an|true|typically|usually|associated|recommended|indicated|included))\b",
        stem,
        re.I,
    ):
        check.append("Negative wording. Prefer a positive lead-in unless the exception is the point.")
    if re.search(
        r"\b(?:what (?:does .+ stand for|is (?:the )?(?:definition|meaning|abbreviation|acronym))|defined as|stands for)\b",
        stem,
        re.I,
    ):
        check.append("Definition recall. Consider testing application or interpretation.")
    if not q.explanation.strip() or len(q.explanation.split()) < 8:
        check.append("Brief rationale. Explain the key and the closest distractor.")
    if not q.citation.get("locator") or not q.citation.get("source_resource_id"):
        check.append("Missing citation detail. Verify the source and page.")
    if max(map(len, opts), default=0) > 3 * max(20, sorted(map(len, opts))[-2] if len(opts) > 1 else 0):
        check.append("One choice is much longer. Check for answer cues.")
    return (
        "replace" if replace else "rewrite" if rewrite else "check" if check else "routine"
    ), replace + rewrite + check


async def audit(save=False, inspect=False):
    async with _session_maker() as db:
        rows = (await db.execute(select(Question, eligible().label("available")).order_by(Question.id))).all()

        def normalize(q):
            return " ".join(q.stem.lower().split())

        counts = Counter(normalize(q) for q, _ in rows)
        report, totals = [], Counter()
        for q, available in rows:
            priority, reasons = assess(q, counts[normalize(q)])
            totals[
                priority, "available" if available else q.status if q.status == "excluded" else "held back"
            ] += 1
            report.append(dict(qid=q.id, v=q.version, p=priority, r=reasons))
            if inspect and (
                priority == "replace"
                or re.search(
                    r"\b(?:objectives?|presentations?|course|topic|topics|authors?|chapter|lectures?|syllabus|readings?|slides?|instructor|MSAN|students?)\b",
                    q.stem,
                    re.I,
                )
            ):
                print(priority, q.stem[:110])
        print(len(report), totals)
        print(Counter(reason.split(".")[0] for row in report for reason in row["r"]))
        if save and report:
            await db.execute(
                text("""
                INSERT INTO exam_screen(question_id,version,priority,reasons)
                VALUES (:qid,:v,:p,:r) ON CONFLICT(question_id,version)
                DO UPDATE SET priority=excluded.priority,reasons=excluded.reasons
            """),
                report,
            )
            await db.commit()


if __name__ == "__main__":
    asyncio.run(audit("--save" in argv, "--inspect" in argv))
