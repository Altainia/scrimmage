"""The field frame's edges (scrimmage/fieldframe.py): every place a field position crosses between the world (the
2026 corner frame) and a person or robot program (WPILib 2027's field frame) is listed here and converts through
the module. A new pose-taking MCP tool or live command fails until it is listed as an edge (and converts)."""
import importlib
import inspect
import re

import pytest

# (module, qualified name): each one's source must use scrimmage.fieldframe. tests/test_fieldframe_edges.py checks
# what each does.
EDGES = [
    ("scrimmage.parts.assemble", "_start"),                     # [robot] start_pose, in
    ("scrimmage.parts.partner", "parse_partner"),               # [partner] start, in
    ("scrimmage.world", "World.__init__"),                      # an MJCF robot's start_pose, in
    ("scrimmage.blocks.run_setup", "setup_partner"),            # the Test tab's partner, written as [partner] start
    ("scrimmage.assembler.app_code", "CodeMixin._start"),         # /api/robot/state start.pose, out
    ("scrimmage.session", "Session.set_pose"),                  # MCP and the web app's set_pose, in
    ("scrimmage.session", "Session.push_force"),                # MCP and the web app's push direction, in
    ("scrimmage.session", "Session.move_body"),                 # MCP and the web app's move_body, in
    ("scrimmage.session", "Session._field_pose"),               # get_state and the readouts, out
    ("scrimmage.bridge", "Bridge._log_row"),                    # NT truth and balls out, odometry in, run.csv out
    ("scrimmage.render", "Renderer._camera"),                   # a follow or free camera's lookat and azimuth, in
    ("scrimmage.checks", "PoseCheck.end"),                      # scenario pose checks, in and out
    ("scrimmage.checks", "OdometryErrorCheck._err"),            # the robot's odometry against the truth
    ("scrimmage.scenario_runner", "terrain_notes"),             # the tipped note, out
    ("scrimmage.scenario_runner", "_capture_range"),             # report.json balls, out
    ("scrimmage.blocks.run_notes", "piece_log"),               # a block test's pieces, out
    ("scrimmage.blocks.run_words", "_FailureWords._failure"),            # a zone check's robot position, out
    ("scrimmage.testrange.apriltags", "_read_tags"),            # a WPILib 2027 AprilTag layout file's tags, in
    ("scrimmage.testrange.apriltags", "parse_apriltags"),       # its tag outside the field, out (as the file says it)
]

# the MCP tools and live commands that take or give a field position: each is backed by an edge above
POSE_TOOLS = {"set_pose": "Session.set_pose", "push": "Session.push_force", "move_body": "Session.move_body",
              "get_state": "Session._field_pose", "screenshot": "Renderer._camera",
              "contact_sheet": "Renderer._camera", "run_scenario": "PoseCheck.end"}
POSE_PARAMS = re.compile(r"^(x|y|heading\w*|yaw\w*|direction\w*|camera|lookat)$")


def _obj(module: str, qualname: str):
    obj = importlib.import_module(module)
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return obj


@pytest.mark.parametrize("module,qualname", EDGES, ids=[q for _, q in EDGES])
def test_each_edge_converts_through_fieldframe(module, qualname):
    try:
        obj = _obj(module, qualname)
    except AttributeError:
        pytest.fail(f"{module}.{qualname} is listed as a field-frame edge but doesn't exist: update EDGES")
    src = inspect.getsource(obj)
    assert "fieldframe" in src, f"{module}.{qualname} takes or gives field positions without scrimmage.fieldframe"


def test_every_pose_taking_mcp_tool_is_an_edge():
    from scrimmage import mcp_server
    tools = {name: fn for name, fn in vars(mcp_server).items()
             if inspect.iscoroutinefunction(fn) and not name.startswith("_")}
    edges = {q for _, q in EDGES}
    for name, fn in tools.items():
        takes = [p for p in inspect.signature(fn).parameters if POSE_PARAMS.match(p)]
        if takes:
            assert name in POSE_TOOLS, (f"MCP tool {name} takes {takes}: list it in POSE_TOOLS with the edge that "
                                        "converts its field positions (scrimmage/fieldframe.py)")
    for name, edge in POSE_TOOLS.items():
        assert name in tools and edge in edges


def test_every_pose_taking_live_command_goes_through_the_session():
    """The web app's live commands with field positions call the Session's edges, never the world directly."""
    from scrimmage.assembler import live
    src = inspect.getsource(live)
    for cmd, call in (("set_pose", "session.set_pose("), ("push", "session.push_force("),
                      ("move_body", "session.move_body(")):
        assert call in src, f"the live command {cmd} must go through {call}...)"
    assert "world.set_robot_pose(" not in src and "world.move_object(" not in src
    assert not re.search(r"world\.set_robot_force\((?!0\.0, 0\.0\))", src), "a push must go through push_force"
