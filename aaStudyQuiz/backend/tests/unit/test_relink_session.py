"""
scripts/relink_citations.py must hold its database session for the whole step and
close it afterwards. Dropping the reference let Python close the session mid-run.
"""
import gc

import pytest

from scripts import relink_citations as relink


def _tracking_get_db(events: list):
    async def get_db():
        events.append("opened")
        try:
            yield "session"
        finally:
            events.append("closed")

    return get_db


@pytest.mark.parametrize("fails", [False, True])
async def test_session_stays_open_for_the_whole_step_and_is_closed_after(monkeypatch, fails):
    events: list = []
    monkeypatch.setattr(relink, "get_db", _tracking_get_db(events))

    async def step(db):
        gc.collect()  # what happened mid-run in the real script
        events.append(f"step used {db}")
        if fails:
            raise RuntimeError("step failed")
        return "done"

    if fails:
        with pytest.raises(RuntimeError):
            await relink._with_db(step)
    else:
        assert await relink._with_db(step) == "done"

    assert events == ["opened", "step used session", "closed"]
