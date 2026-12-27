"""Test robot for scrimmage's several-CAN-bus test (tests/test_canbus_e2e.py, tests/canbus_probe_py.toml): two
flywheels whose SPARK MAXes share CAN ID 1, one on SystemCore's CAN bus 1 and one on bus 2, as a team putting each
swerve module on its own bus would number them.

In teleop, SPARK MAX 1 on CAN_S1 runs at duty cycle 0.3 and SPARK MAX 1 on CAN_S2 at 0.6. Prints one "canbus ..." line
every 25 loops with each SPARK's applied output, named by its bus ("CAN_S1=0.3000 CAN_S2=0.6000").
"""

import rev
import wpilib

BRUSHLESS = rev.SparkLowLevel.MotorType.BRUSHLESS


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.bus1 = rev.SparkMax(wpilib.CANPort.CAN_S1, 1, BRUSHLESS)
        self.bus2 = rev.SparkMax(wpilib.CANPort.CAN_S2, 1, BRUSHLESS)
        self.loops = 0

    def teleop_periodic(self) -> None:
        self.bus1.set_throttle(0.3)
        self.bus2.set_throttle(0.6)

    def robot_periodic(self) -> None:
        self.loops += 1
        if self.loops % 25 == 0:
            print(f"canbus loop={self.loops} CAN_S1={self.bus1.get_applied_output().get():.4f}"
                  f" CAN_S2={self.bus2.get_applied_output().get():.4f}", flush=True)
