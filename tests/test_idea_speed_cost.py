"""What a robot with Bench ideas spends its step on: IdeaContacts.cost_s and World.step_cost_s (task 2)."""
from __future__ import annotations

import pytest

from handoff_fixtures import TRAY_OUT, handoff_world
from range_fixtures import drive, range_cfg
from test_bench_part_physics import R, ball_at
from scrimmage.world import World


def test_an_ideas_contacts_are_timed(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    ball_at(w, 0, (0.0, 0.0, 0.005 + R + 0.002), vel=(1.5, 0, 0))
    drive(w, 0.2)
    idea = w.test_range.ideas[0]
    assert w.timed and idea.cost_s > 0.0 and w.step_cost_s > idea.cost_s


def test_an_idea_with_no_ball_near_costs_no_contact_time(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    drive(w, 0.1)
    assert w.test_range.ideas[0].cost_s == 0.0 and w.step_cost_s > 0.0


def test_a_robot_without_ideas_never_reads_the_clock(monkeypatch, tmp_path):
    w = World(range_cfg(), tmp_path)
    import scrimmage.world as world_mod
    monkeypatch.setattr(world_mod.time, "perf_counter", lambda: pytest.fail("timed a robot with no idea"))
    drive(w, 0.05)
    assert not w.timed and w.step_cost_s == 0.0
