"""Test robot for scrimmage's opmode tests (tests/test_opmodes_e2e.py): a WPILib 2027 OpModeRobot with two
autonomous opmodes and one teleop opmode. Once a second while enabled, the running opmode prints
"opmode=<name> periodic"; with no opmode selected, the robot prints "opmode=none"."""

import wpilib
from wpilib.opmodes import autonomous, teleop


class _Printing(wpilib.PeriodicOpMode):
    NAME = ""

    def __init__(self) -> None:
        super().__init__()
        self.loops = 0

    def periodic(self) -> None:
        self.loops += 1
        if self.loops % 50 == 1:
            print(f"opmode={self.NAME} periodic", flush=True)


@autonomous(name="Left side", group="Auto", description="starts on the left")
class LeftAuto(_Printing):
    NAME = "Left side"


@autonomous(name="Right side", group="Auto", description="starts on the right")
class RightAuto(_Printing):
    NAME = "Right side"


@teleop(name="Drive", group="Teleop", description="drives")
class Drive(_Printing):
    NAME = "Drive"


class MyRobot(wpilib.OpModeRobot):
    def __init__(self) -> None:
        super().__init__()   # registers the decorated opmodes above
        self.none_loops = 0

    def none_periodic(self) -> None:
        self.none_loops += 1
        if self.none_loops % 50 == 1:
            print("opmode=none", flush=True)
