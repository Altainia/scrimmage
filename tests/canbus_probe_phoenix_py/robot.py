"""Test robot for scrimmage's several-CAN-bus Phoenix tests (tests/test_canbus_e2e.py,
tests/canbus_probe_phoenix_py.toml): Talon FXes that share a CAN ID on SystemCore's CAN buses 1 and 2.

In teleop, Talon FX 1 on CAN_S1 runs at duty cycle 0.3 and Talon FX 1 on CAN_S2 at 0.6; Talon FX 2 on CAN_S1 at 0.2
and on CAN_S2 at 0.8 (the config binds Talon FX 2 without a bus, so scrimmage can't tell which is meant). Prints one
"canbus ..." line every 25 loops.
"""

import phoenix6
import wpilib
from phoenix6.canbus import CANBus, CANPort
from phoenix6.controls import DutyCycleOut

BUS1, BUS2 = CANBus(CANPort.CAN_S1), CANBus(CANPort.CAN_S2)


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        # (motor, duty cycle); the CAN_S1 Talon FX 2 first, so a lookup between the two keeps that one
        self.talons = [(phoenix6.hardware.TalonFX(1, BUS1), 0.3), (phoenix6.hardware.TalonFX(1, BUS2), 0.6),
                       (phoenix6.hardware.TalonFX(2, BUS1), 0.2), (phoenix6.hardware.TalonFX(2, BUS2), 0.8)]
        self.requests = [DutyCycleOut(duty) for _, duty in self.talons]
        self.loops = 0

    def teleop_periodic(self) -> None:
        for (talon, _), request in zip(self.talons, self.requests):
            talon.set_control(request)

    def robot_periodic(self) -> None:
        self.loops += 1
        if self.loops % 25 == 0:
            speeds = " ".join(f"{t.device_id}@{i % 2 + 1}={t.get_velocity().value:.2f}"
                              for i, (t, _) in enumerate(self.talons))
            print(f"canbus loop={self.loops} {speeds}", flush=True)
