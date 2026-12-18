"""Test environment of Phase 2, Section 10.1: seeded data, simulated gateway/SSO/University DB,
a controllable clock, Spring semester 1 Feb - 31 May."""
import os
import sys
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parking.app_context import build_context, seed  # noqa: E402
from parking.models import Direction  # noqa: E402
from parking.services import FixedClock  # noqa: E402


@pytest.fixture
def clock():
    return FixedClock(datetime(2027, 2, 10, 9, 0))


@pytest.fixture
def ctx(clock):
    context = build_context(None, clock)
    seed(context, with_permits=False)
    return context


@pytest.fixture
def users(ctx):
    by_uni = {getattr(u, "university_id", None): u for u in ctx.store.users.all()}
    find = ctx.auth.find_by_email
    return {"S1001": by_uni["S1001"], "S1002": by_uni["S1002"], "F2001": by_uni["F2001"],
            "V5001": by_uni["V5001"], "O3001": find("o3001@univ.edu"), "A4001": find("a4001@univ.edu")}


def give_permit(ctx, member, admin, semester="current"):
    """Apply + approve, as in UC-03 and UC-05."""
    app = ctx.permits.apply(member, semester, "registration.pdf", 1_000_000, "uploads/registration.pdf")
    return ctx.permits.review(admin, app.id, approve=True)


@pytest.fixture
def s1001_permit(ctx, users):
    return give_permit(ctx, users["S1001"], users["A4001"])


@pytest.fixture
def gate(ctx):
    def request(plate, direction=Direction.ENTRY, kind="PLATE", gate_id="G1"):
        return ctx.access.request_access(gate_id, plate, direction, kind)
    return request


def fill_zone(ctx, zone_id, free_left=0):
    zone = ctx.access.get_zone(zone_id)
    while zone.get_free_spaces() > free_left:
        ctx.access.counter_event(zone_id, Direction.ENTRY)
    return zone
