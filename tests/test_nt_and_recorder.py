import asyncio
import time

import pytest

from scrimmage.recorder import Recorder

ntcore = pytest.importorskip("ntcore")
from scrimmage.nt_reader import NetworkTablesLink  # noqa: E402

PORT = 5891


def test_recorder_paths_and_decimation():
    r = Recorder(max_points=10)
    for i in range(25):
        r.sample(i * 0.02, float(i), 0.0, (float(i), 1.0, 0.0) if i % 2 else None)
    p = r.paths()
    assert len(p["truth"]) <= 10 and p["truth"][0] == (0.0, 0.0) and p["truth"][-1][0] >= 20
    assert all(y == 1.0 for _, y in p["odometry"])
    r.reset()
    assert r.paths() == {"truth": [], "odometry": []}


def wait_for(pred, timeout=5.0, why=None):
    """Waits until pred() is true; past `timeout` s, fails with "timed out" and what why() says, when given."""
    t0 = time.monotonic()
    while not pred():
        assert time.monotonic() - t0 < timeout, "timed out" + (f": {why()}" if why else "")
        time.sleep(0.05)


def test_link_reads_topics_and_odometry(tmp_path):
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT)
    link = None
    pubs = []
    try:
        pubs += [srv.get_double_topic("/SmartDashboard/Gyro deg").publish(),
                srv.get_double_array_topic("/SmartDashboard/Field/Robot").publish()]  # a dropped publisher unpublishes
        pubs[0].set(12.5)
        pubs[1].set([1.0, 2.0, 30.0])
        link = NetworkTablesLink("/SmartDashboard/Field/Robot", port=PORT)
        wait_for(lambda: link.odometry() is not None)
        assert link.odometry() == (1.0, 2.0, 30.0)
        assert {"name": "/SmartDashboard/Gyro deg", "type": "double"} in link.topics("/SmartDashboard")
        assert link.get("/SmartDashboard/Gyro deg") == 12.5
        with pytest.raises(KeyError, match="no NetworkTables topic"):
            link.get("/nope")
    finally:
        if link is not None:
            link.close()
        for pub in pubs:    # before the instance goes: a freed stale handle would hit a later instance's (NetworkTablesLink.close)
            pub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_link_reads_a_2027_field2d_pose_array(tmp_path):
    """WPILib 2027's Field2d publishes its robot as struct:Pose2d[] on /Telemetry/<name>/Robot (rotation in
    radians); odometry() gives its first pose with the heading in degrees, like the double[3] form."""
    import math
    geometry = pytest.importorskip("wpimath")
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 7)
    link = pub = None
    try:
        pub = srv.get_struct_array_topic("/Telemetry/Field/Robot", geometry.Pose2d).publish()
        pub.set([geometry.Pose2d(1.0, 2.0, geometry.Rotation2d(math.radians(30.0)))])
        link = NetworkTablesLink("/Telemetry/Field/Robot", port=PORT + 7)
        wait_for(lambda: link.odometry() is not None)
        x, y, deg = link.odometry()
        assert (x, y) == (1.0, 2.0) and deg == pytest.approx(30.0)
    finally:
        if link is not None:
            link.close()
        if pub is not None:
            pub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_an_odometry_topic_of_another_struct_reads_as_none(tmp_path):
    """A Pose3d (or any struct but Pose2d) on the odometry topic isn't read as x, y and a heading."""
    geometry = pytest.importorskip("wpimath")
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 8)
    link = pub = None
    try:
        pub = srv.get_struct_topic("/Telemetry/Pose", geometry.Pose3d).publish()
        pub.set(geometry.Pose3d(1.0, 2.0, 0.5, geometry.Rotation3d()))
        link = NetworkTablesLink("/Telemetry/Pose", port=PORT + 8)
        wait_for(lambda: link.inst.get_entry("/Telemetry/Pose").get_value().is_valid())
        assert link.odometry() is None
    finally:
        if link is not None:
            link.close()
        if pub is not None:
            pub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_nt_publishes_ball_poses(tmp_path):
    """/MuJoCo/Balls: one Pose3d per ball on the field (the range's ball_poses()), published beside the ground truth."""
    geometry = pytest.importorskip("wpimath")
    import numpy as np
    from range_fixtures import range_cfg, spares_world
    from scrimmage.testrange.balls import BallState
    from scrimmage.testrange.build import BALL_BITS

    w = spares_world(range_cfg())
    balls = w.test_range.balls
    for k, i in enumerate(np.flatnonzero(balls.state == BallState.SPARE)[:3]):
        balls.place(int(i), np.array([2.0 + k, 1.0, 0.5 + k]), np.zeros(3), np.zeros(3), BALL_BITS)
    poses = w.test_range.ball_poses()
    assert poses.shape == (3, 7)
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 1)
    link = sub = None
    try:
        sub = srv.get_struct_array_topic("/MuJoCo/Balls", geometry.Pose3d).subscribe([])
        link = NetworkTablesLink(None, port=PORT + 1)
        wait_for(lambda: link.connected)
        assert not any(t.get_name() == "/MuJoCo/Balls" for t in srv.get_topics())   # no range, no topic
        link.publish_balls(poses)
        wait_for(lambda: len(sub.get()) == 3)
        got = sub.get()
        for p, want in zip(got, poses):
            assert (p.x, p.y, p.z) == pytest.approx(tuple(want[:3]))
            q = p.rotation().get_quaternion()
            assert (q.w, q.x, q.y, q.z) == pytest.approx(tuple(want[3:]))
        link.publish_balls(poses[:0])
        wait_for(lambda: len(sub.get()) == 0)
        # the same poses again (balls at rest) aren't rebuilt and sent
        sent = []
        real, link._balls = link._balls, type("P", (), {"set": lambda self, v: sent.append(v)})()
        link.publish_balls(poses[:0])
        assert sent == []
        link.publish_balls(poses)
        assert len(sent) == 1 and len(sent[0]) == 3
        link._balls = real
    finally:
        if link is not None:
            link.close()
        if sub is not None:
            sub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_ground_truth_pose_topic_is_a_pose2d_struct(tmp_path):
    """Spec D7: robot code (PhotonLib's VisionSystemSim, docs/guide/sensors.md's "Vision in robot code") reads the true pose
    from /MuJoCo/GroundTruthPose as a Pose2d struct."""
    geometry = pytest.importorskip("wpimath")
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 5)
    link = sub = None
    try:
        sub = srv.get_struct_topic("/MuJoCo/GroundTruthPose", geometry.Pose2d).subscribe(geometry.Pose2d())
        link = NetworkTablesLink(None, port=PORT + 5)
        wait_for(lambda: link.connected)
        link.publish_truth(1.5, 2.25, 0.5)
        wait_for(lambda: sub.get().x == 1.5)
        got = sub.get()
        assert (got.x, got.y, got.rotation().radians()) == pytest.approx((1.5, 2.25, 0.5))
        topic = next(t for t in srv.get_topics() if t.get_name() == "/MuJoCo/GroundTruthPose")
        assert topic.get_type_string() == "struct:Pose2d"
    finally:
        if link is not None:
            link.close()
        if sub is not None:
            sub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_camera_tag_ids_topic(tmp_path):
    """/MuJoCo/Camera/<name>/TagIds: the IDs a camera [[sensor]] sees, an int array; no camera, no topic."""
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 6)
    link = sub = None
    try:
        sub = srv.get_integer_array_topic("/MuJoCo/Camera/front_cam/TagIds").subscribe([])
        link = NetworkTablesLink(None, port=PORT + 6)
        wait_for(lambda: link.connected)
        assert link.topics("/MuJoCo/Camera/") == []          # no call, no topic
        link.publish_camera_tags("front_cam", [7, 8])
        wait_for(lambda: list(sub.get()) == [7, 8])
        assert link.topics("/MuJoCo/Camera/") == [{"name": "/MuJoCo/Camera/front_cam/TagIds", "type": "int[]"}]
        link.publish_camera_tags("front_cam", [])
        wait_for(lambda: list(sub.get()) == [])
        # the same IDs again aren't sent
        sent = []
        real, link._cameras["front_cam"] = link._cameras["front_cam"], type("P", (), {
            "set": lambda self, v: sent.append(v)})()
        link.publish_camera_tags("front_cam", [])
        assert sent == []
        link.publish_camera_tags("front_cam", [3])
        link.publish_camera_tags("front_cam", [3])
        assert sent == [[3]]
        link._cameras["front_cam"] = real
    finally:
        if link is not None:
            link.close()
        if sub is not None:
            sub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


def test_a_closed_link_freed_later_leaves_new_instances_alone(tmp_path):
    """ntcore reuses a destroyed instance's number and handles, so a closed link's publishers and subscribers, freed
    later by the garbage collector (a session's Bridge sits in reference cycles), would unpublish what now has their
    handles: here the server's own Battery V, as CI's in-process stand-in robot program lost it. close() releases
    them while the instance still exists."""
    import gc
    old = NetworkTablesLink("/SmartDashboard/Field/Robot", port=PORT + 4)   # nothing serves PORT + 4
    old.close()
    srv = ntcore.NetworkTableInstance.create()
    srv.start_server(str(tmp_path / "nt.json"), "", "", PORT + 3)
    pub = srv.get_double_topic("/SmartDashboard/Battery V").publish()
    link = None
    try:
        pub.set(12.1)
        link = NetworkTablesLink(None, port=PORT + 3)
        del old
        gc.collect()
        assert [t.get_name() for t in srv.get_topics()] == ["/SmartDashboard/Battery V"]
        wait_for(lambda: link.connected)
        wait_for(lambda: link.inst.get_entry("/SmartDashboard/Battery V").get_value().is_valid())
        assert link.get("/SmartDashboard/Battery V") == 12.1
    finally:
        if link is not None:
            link.close()
        pub.close()
        srv.stop_server()
        ntcore.NetworkTableInstance.destroy(srv)


# A robot program's NT server in a process of its own: prints "ready" once it listens, then how many ball poses it
# got, BALL_WAIT s after its first client connected (or 0 when no client came in CONNECT_WAIT s). The wait starts at
# the connection, not at "ready": a client's reconnect can come seconds later on a busy machine, and a server that
# gave up at a fixed time after "ready" closed that late connection (the shard 7 failure of 2026-12-29). Each
# connection event goes to stderr with its time since "ready", so a failure shows what the server saw.
NT_SERVER = """
import sys, time, ntcore
import wpimath as geometry
CONNECT_WAIT, BALL_WAIT = 60, 8
srv = ntcore.NetworkTableInstance.create()
t0 = None
def seen(e):
    kind = "connected" if e.is_(ntcore.EventFlags.CONNECTED) else "disconnected"
    print(f"server: {kind} at {time.monotonic() - (t0 or time.monotonic()):.2f} s", file=sys.stderr, flush=True)
srv.add_connection_listener(False, seen)
srv.start_server(sys.argv[2], "", "", int(sys.argv[1]))
sub = srv.get_struct_array_topic("/MuJoCo/Balls", geometry.Pose3d).subscribe([])
t0 = time.monotonic()
print("ready", flush=True)
while time.monotonic() - t0 < CONNECT_WAIT and not srv.get_connections():
    time.sleep(0.05)
t = time.monotonic()
while srv.get_connections() and time.monotonic() - t < BALL_WAIT and not sub.get():
    time.sleep(0.05)
print(len(sub.get()), flush=True)
"""


def test_ball_poses_reach_a_new_server(tmp_path):
    """Unchanged poses aren't re-sent, except to a server that (re)connected, as a restarted robot program's: it
    always gets the balls. (Each server is its own process, as a robot program is: a second server in this process
    on the same port never sees the client's topics.)"""
    pytest.importorskip("wpimath")
    import subprocess
    import sys
    import numpy as np
    poses = np.array([[1.0, 2.0, 0.1, 1.0, 0.0, 0.0, 0.0], [3.0, 4.0, 0.1, 1.0, 0.0, 0.0, 0.0]])
    link = NetworkTablesLink(None, port=PORT + 2)
    try:
        for k in range(2):
            srv = subprocess.Popen([sys.executable, "-c", NT_SERVER, str(PORT + 2), str(tmp_path / f"nt{k}.json")],
                                   stdout=subprocess.PIPE, text=True)
            try:
                # the connect wait starts once the server listens: starting Python and importing ntcore and wpimath
                # took over 10 s on a loaded Windows runner (2026-12-22), and then the wait timed out
                assert srv.stdout.readline().strip() == "ready", f"server {k} didn't start"
                wait_for(lambda: link.connected, timeout=30,
                         why=lambda: f"server {k}: the link's connections {link.inst.get_connections()}")
                wait_for(lambda: link._last_balls is None)     # the connection listener forgot the last poses
                link.publish_balls(poses)       # the same poses both times
                assert srv.stdout.readline().strip() == "2", f"server {k} didn't get the balls"
            finally:
                srv.kill()
                srv.wait()
            wait_for(lambda: not link.connected, timeout=10)
    finally:
        link.close()
