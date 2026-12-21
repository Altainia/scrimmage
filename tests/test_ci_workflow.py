"""The CI workflow's jobs that take pictures give them OpenGL: a runner has no GPU, so without Mesa a scenario's
screenshots are skipped."""

from pathlib import Path

import yaml

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
MESA_STEP = "Install Mesa's software OpenGL for Python"


def jobs() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]


def test_windows_java_installs_mesa_as_the_windows_shards_do():
    """windows-java runs the Java kitbot's scenario, whose screenshots need OpenGL 1.5."""
    windows, java = jobs()["windows"], jobs()["windows-java"]
    want = next(s for s in windows["steps"] if s.get("name") == MESA_STEP)
    names = [s.get("name") for s in java["steps"]]
    assert MESA_STEP in names, names
    assert java["steps"][names.index(MESA_STEP)] == want
    assert names.index(MESA_STEP) < names.index("Java lockstep test")
    for key in ("MESA_VERSION", "GALLIUM_DRIVER"):
        assert java["env"].get(key) == windows["env"][key], key
