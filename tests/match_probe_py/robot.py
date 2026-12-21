"""Test robot for scrimmage's match data test (tests/test_match_robot_e2e.py): it reads what the Driver Station sends.

Once a second in teleop it prints one line: "match data=<game data> alliance=<alliance> location=<n> fms=<bool>
time=<s>". Once a second in any mode it prints "ds mode=<disabled|auto|teleop|utility> axis0=<joystick 0's axis 0, or
none>" (the real Driver Station test, tests/test_real_ds_robot_e2e.py).
"""

import wpilib
from wpilib import DriverStationBackend, MatchState, RobotState


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.loops = 0
        self.robot_loops = 0

    def robot_periodic(self) -> None:
        self.robot_loops += 1
        if self.robot_loops % 50 == 1:
            mode = ("disabled" if RobotState.is_disabled() else "auto" if RobotState.is_autonomous()
                    else "utility" if RobotState.is_utility() else "teleop")
            axis0 = DriverStationBackend.get_stick_axis_if_available(0, 0)
            axis = f"{axis0:.2f}" if axis0 is not None else "none"
            print(f"ds mode={mode} axis0={axis}", flush=True)

    def teleop_periodic(self) -> None:
        self.loops += 1
        if self.loops % 50 == 1:
            alliance = MatchState.get_alliance()
            print(f"match data={MatchState.get_game_data()!r} "
                  f"alliance={alliance.name if alliance is not None else None} "
                  f"location={MatchState.get_location()} fms={RobotState.is_fms_attached()} "
                  f"time={MatchState.get_match_time():.3f}", flush=True)
