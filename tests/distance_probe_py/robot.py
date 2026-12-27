"""Test robot for scrimmage's RobotPy CANrange test (tests/test_distance_py_e2e.py), the RobotPy twin of
tests/java_probe's "range" mode: CANranges 5 and 8 (phoenix6) on SystemCore's CAN bus 0.

Every 5 loops it prints "range cr5=<m>,<detected> cr8=<m>,<detected> loop=<n>".

The LaserCANs (libgrapplefrc-py) left for WPILib 2027: libgrapplefrc has no 2027 release yet (see the test's
test_robotpy_reads_lasercans).
"""

import phoenix6
import wpilib
from phoenix6.canbus import CANBus, CANPort

BUS = CANBus(CANPort.CAN_S0)


def flag(b) -> str:
    return "true" if b else "false"


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.range5 = phoenix6.hardware.CANrange(5, BUS)
        self.range8 = phoenix6.hardware.CANrange(8, BUS)
        self.loops = 0

    def robot_periodic(self) -> None:
        self.loops += 1
        if self.loops % 5 == 0:  # every 100 ms of robot time
            print(f"range cr5={self.range5.get_distance().value:.4f},{flag(self.range5.get_is_detected().value)} "
                  f"cr8={self.range8.get_distance().value:.4f},{flag(self.range8.get_is_detected().value)} "
                  f"loop={self.loops}", flush=True)
