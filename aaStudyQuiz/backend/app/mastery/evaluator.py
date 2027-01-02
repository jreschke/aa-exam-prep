"""
Mastery evaluation logic (Constitution IX / FR-014). Pure function over a
MasteryState so it's independently testable without a database; the
persistence layer (mastery_record table, T049) wraps this.
"""

from dataclasses import dataclass
from typing import Literal

MasteryStatus = Literal["unmastered", "mastered"]
REQUIRED_CONSECUTIVE_PASSES = 2


@dataclass
class MasteryState:
    consecutive_full_passes: int
    mastery_status: MasteryStatus


def evaluate_pass(state: MasteryState, pass_was_perfect: bool) -> MasteryState:
    """
    Called once per completed full pass through a sub-category's question
    pool. `pass_was_perfect` means every distinct question in the pool was
    answered correctly during that pass.

    Any non-perfect pass resets progress to zero and demotes an already-
    mastered category back to unmastered - the constitution requires the
    status to reflect current demonstrated understanding, not a one-time
    achievement.
    """
    if not pass_was_perfect:
        return MasteryState(consecutive_full_passes=0, mastery_status="unmastered")

    new_count = state.consecutive_full_passes + 1
    new_status: MasteryStatus = "mastered" if new_count >= REQUIRED_CONSECUTIVE_PASSES else "unmastered"
    return MasteryState(consecutive_full_passes=new_count, mastery_status=new_status)


def replay_topic(baseline, events):
    """Replay in submission order. A voided final item still marks the pass boundary."""
    streak = baseline["streak"]
    attempts, correct = baseline["attempts"], baseline["correct"]
    passes = {}
    last = baseline["last"]
    for event in events:
        pool = passes.setdefault(event.attempt_id, [])
        if event.valid:
            last = event.answered_at.isoformat()
            attempts += 1
            correct += int(event.original_correct)
            pool.append(event.original_correct)
            if not event.original_correct:
                streak = 0
        if event.full_pass and pool and all(pool):
            streak += 1
    return dict(
        attempts=attempts,
        correct=correct,
        streak=streak,
        last=last,
        status="mastered" if streak >= REQUIRED_CONSECUTIVE_PASSES else "unmastered",
    )
