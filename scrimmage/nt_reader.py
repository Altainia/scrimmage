"""The robot program's NetworkTables as scrimmage sees them: publish ground truth, read odometry, list and read topics.

The robot program is the NT server (port 5810, on its simulation's own loopback address: scrimmage.simslots); scrimmage
is a client. NT updates travel on the robot's
wall-clock flush timer (~100 ms), so at --speed max values lag the simulation; scenario checks hold for NT_SETTLE.
"""

from __future__ import annotations

import math
import os
import struct
from typing import Any

import numpy as np


class NTUnavailable(RuntimeError):
    pass


# The loopback address (127.0.0.k) a robot program scrimmage starts serves NetworkTables on, in place of every address,
# and where scrimmage reads it: each simulation takes one of its own (scrimmage.simslots, issue 204) and sets this in
# the robot program's environment; set in scrimmage's own, it is the address tried first (tools/test_local.py gives
# each of its shards one). The robot-side helpers start the robot's server there: scrimmage's RobotPy launch helper
# (scrimmage.robotpy_nt) and the lockstep package for RobotPy (scrimmage_lockstep.NT_HOST_ENV), the agent for Java.
NT_HOST_ENV = "SCRIMMAGE_NT_HOST"


def nt_host(default: str = "localhost") -> str:
    """Where the robot program serves NetworkTables: $SCRIMMAGE_NT_HOST, else `default`."""
    return os.environ.get(NT_HOST_ENV) or default


def no_ntcore() -> str:
    """Why NetworkTables can't run here: pyntcore is missing (the nt extra; in an installed copy, Robot code)."""
    from . import i18n, installed
    how = installed.how_to_get("robot code")
    if how is None:
        return i18n.t("NetworkTables needs pyntcore: {pip_install}", pip_install="pip install 'scrimmage[nt]'")
    return i18n.t("NetworkTables needs pyntcore: {how}", how=how)


def _pose_from(v, type_string: str = "") -> tuple[float, float, float] | None:
    """x, y (m) and heading (deg) from an odometry topic's value: WPILib 2027's Field2d robot (struct:Pose2d[], its
    first pose; a Pose2d struct is x, y and the rotation in radians, three little-endian doubles) or a double[3]
    of x, y and heading in degrees (the 2026 Field2d form, still what a hand-made topic often is). Another struct
    (a Pose3d, say) is None, never read as if it were a Pose2d."""
    if not v.is_valid():
        return None
    val = v.value()
    if isinstance(val, (bytes, bytearray)):
        if not type_string.startswith("struct:Pose2d") or len(val) < 24:
            return None
        x, y, rad = struct.unpack_from("<3d", val)
        return (x, y, math.degrees(rad))
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        try:
            return (float(val[0]), float(val[1]), float(val[2]))
        except (TypeError, ValueError):
            return None
    return None


class NetworkTablesLink:
    def __init__(self, odometry_topic: str | None, server: str | None = None, port: int = 5810):
        try:
            import ntcore
        except ImportError:
            raise NTUnavailable(no_ntcore()) from None
        self._ntcore = ntcore
        self.inst = ntcore.NetworkTableInstance.create()
        self._all = self._odo = self._truth = self._Pose2d = self._geometry = self._balls = self._last_balls = None
        self._cameras: dict = {}    # a camera's name -> its TagIds publisher (publish_camera_tags)
        self._last_tags: dict[str, list[int]] = {}      # a camera's name -> the IDs it last sent
        try:
            self.inst.add_connection_listener(False, self._on_connection)   # a new server gets the balls again
            self.inst.start_client("scrimmage")
            self.inst.set_server(server or nt_host(), port)
            self._all = ntcore.MultiSubscriber(self.inst, ["/"])  # every topic's values arrive, not just ones we ask for
            self._odo = self.inst.get_entry(odometry_topic) if odometry_topic else None  # any type; _all brings the value
            try:
                import wpimath as geometry   # WPILib 2027's flat wpimath: Pose2d, Pose3d, ...
            except ImportError:
                pass
            else:
                self._Pose2d = geometry.Pose2d
                self._geometry = geometry   # Pose3d for the test range's balls (publish_balls)
                self._truth = self.inst.get_struct_topic("/MuJoCo/GroundTruthPose", geometry.Pose2d).publish()
        except BaseException:
            self.close()
            raise

    @property
    def connected(self) -> bool:
        return self.inst.is_connected()

    def publish_truth(self, x: float, y: float, yaw: float) -> None:
        if self._truth is not None:
            self._truth.set(self._Pose2d(x, y, yaw))

    def reset_balls(self) -> None:
        """Send the next ball poses and camera tags even if they equal the last (a new or reconnected NT server)."""
        self._last_balls = None
        self._last_tags = {}

    def _on_connection(self, event) -> None:
        if event.is_(self._ntcore.EventFlags.CONNECTED):
            self.reset_balls()

    def publish_balls(self, poses) -> None:
        """The test range's balls in play as a Pose3d array on /MuJoCo/Balls; `poses` is (k, 7): x, y, z and the
        quaternion w, x, y, z. The topic appears with the first call, so a robot without a range never has it. Poses
        identical to the last ones aren't sent again (balls at rest sleep and keep their exact poses; building 360
        Pose3d takes about 0.45 ms, about 6% of the 20 world steps between log rows)."""
        g = self._geometry
        if g is None:
            return
        if self._balls is None:
            self._balls = self.inst.get_struct_array_topic("/MuJoCo/Balls", g.Pose3d).publish()
        if self._last_balls is not None and np.array_equal(poses, self._last_balls):
            return
        self._last_balls = poses.copy()
        self._balls.set([g.Pose3d(g.Translation3d(p[0], p[1], p[2]), g.Rotation3d(g.Quaternion(p[3], p[4], p[5], p[6])))
                         for p in poses.tolist()])

    def publish_camera_tags(self, name: str, ids: list[int]) -> None:
        """The IDs of the AprilTags camera [[sensor]] `name` sees, as an IntegerArray on /MuJoCo/Camera/<name>/TagIds.
        The topic appears with the first call, so a robot without a camera never has it. IDs equal to the last ones
        aren't sent again."""
        ids = list(ids)
        if self._last_tags.get(name) == ids:
            return
        pub = self._cameras.get(name)
        if pub is None:
            pub = self._cameras[name] = self.inst.get_integer_array_topic(f"/MuJoCo/Camera/{name}/TagIds").publish()
        self._last_tags[name] = ids
        pub.set(ids)

    def odometry(self) -> tuple[float, float, float] | None:
        if self._odo is None:
            return None
        return _pose_from(self._odo.get_value(), self._odo.get_topic().get_type_string())

    def topics(self, prefix: str = "/") -> list[dict]:
        return sorted(({"name": t.get_name(), "type": t.get_type_string()} for t in self.inst.get_topics(prefix)),
                      key=lambda d: d["name"])

    def get(self, topic: str) -> Any:
        v = self.inst.get_entry(topic).get_value()
        if not v.is_valid():
            raise KeyError(f"no NetworkTables topic {topic!r} (or it has no value yet)")
        val = v.value()
        if isinstance(val, (bytes, bytearray)):
            return val.hex()
        return list(val) if isinstance(val, (list, tuple)) else val

    def close(self) -> None:
        # Release every publisher and subscriber before the instance goes. ntcore reuses a destroyed instance's
        # number and handles, so a handle object left to the garbage collector would, when it is finally freed,
        # unpublish or unsubscribe whatever now has the same handle: another session's link, or a server in
        # this process (the tests' stand-in robot program lost its topics that way).
        for handle in (self._all, self._truth, self._balls, *self._cameras.values()):   # _odo, an entry, has none
            if handle is not None:
                handle.close()
        self._all = self._odo = self._truth = self._balls = None
        self._cameras = {}
        self.inst.stop_client()
        self._ntcore.NetworkTableInstance.destroy(self.inst)  # otherwise NT threads keep the process alive
