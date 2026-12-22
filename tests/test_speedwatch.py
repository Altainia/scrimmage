"""SpeedWatch: what a slow session with Bench ideas spends its time on (decisions 8-10)."""
from __future__ import annotations

from types import SimpleNamespace

from scrimmage.speedwatch import SLOW, WINDOW, SpeedWatch


def stub_world():
    return SimpleNamespace(timed=True, step_cost_s=0.0, idle_s=0.0,
                           test_range=SimpleNamespace(ideas=[SimpleNamespace(name="intake", cost_s=0.0),
                                                             SimpleNamespace(name="belt", cost_s=0.0)]))


def watched(wall=1.0, sim=0.6, step=0.8, intake=0.5, belt=0.1, skipped=0.0, idle=0.0):
    """A watch with two samples `wall` s apart, the world's counters advanced by the rest between them."""
    w = stub_world()
    watch = SpeedWatch.for_world(w)
    watch.sample(10.0, 3.0, 0.0)
    w.step_cost_s += step
    w.idle_s += idle
    w.test_range.ideas[0].cost_s += intake
    w.test_range.ideas[1].cost_s += belt
    watch.sample(10.0 + wall, 3.0 + sim, skipped)
    return watch


def test_the_constants():
    assert WINDOW == 1.0 and SLOW == 0.95


def test_no_watch_without_ideas():
    assert SpeedWatch.for_world(SimpleNamespace(timed=False)) is None


def test_the_costliest_idea_is_named():
    assert watched().slow(1.0, realtime=False) == {"what": "contacts", "part": "intake"}


def test_the_rest_of_the_physics_can_be_costliest():
    watch = watched(step=0.9, intake=0.05, belt=0.05)
    assert watch.slow(1.0, realtime=False) == {"what": "physics", "part": None}


def test_the_robot_program_can_be_costliest():
    watch = watched(sim=0.5, step=0.2, intake=0.05, belt=0.05)
    assert watch.slow(None, realtime=False) == {"what": "rest", "part": None}


def test_waiting_is_not_the_robot_program():
    # a real-time session idles most of the window (the pacing sleeps), then falls behind on a burst of contacts
    watch = watched(sim=0.9, step=0.3, intake=0.25, belt=0.0, idle=0.65, skipped=0.1)
    assert watch.slow(1.0, realtime=True) == {"what": "contacts", "part": "intake"}


def test_time_neither_stepping_nor_waiting_is_the_rest():
    watch = watched(sim=0.5, step=0.3, intake=0.25, belt=0.0, idle=0.0)
    assert watch.slow(1.0, realtime=False) == {"what": "rest", "part": None}


def test_at_speed_is_not_slow():
    assert watched(sim=0.97).slow(1.0, realtime=False) is None


def test_a_chosen_slow_speed_is_not_slow():
    assert watched(sim=0.5).slow(0.5, realtime=False) is None


def test_a_skip_in_the_window_is_behind():
    watch = watched(sim=1.0, skipped=0.1)
    assert watch.slow(1.0, realtime=True) == {"what": "contacts", "part": "intake"}


def test_a_skip_counts_only_in_real_time():
    assert watched(sim=1.0, skipped=0.1).slow(1.0, realtime=False) is None


def test_paused_samples_never_read_slow():
    watch = watched()
    watch.reset()
    watch.sample(20.0, 5.0, 0.0)
    assert watch.slow(1.0, realtime=False) is None


def test_a_short_window_never_reads_slow():
    assert watched(wall=0.4, sim=0.1).slow(1.0, realtime=False) is None


def test_old_samples_leave_the_window():
    w = stub_world()
    watch = SpeedWatch.for_world(w)
    watch.sample(0.0, 0.0, 0.0)
    w.step_cost_s += 0.8
    w.test_range.ideas[0].cost_s += 0.5
    watch.sample(1.0, 0.5, 0.0)        # slow: half speed
    assert watch.slow(1.0, realtime=False) == {"what": "contacts", "part": "intake"}
    w.step_cost_s += 0.3
    watch.sample(2.0, 1.5, 0.0)        # at speed for the last 1 s
    assert watch.slow(1.0, realtime=False) is None
