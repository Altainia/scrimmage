"""Test robot for scrimmage's several-CAN-bus Phoenix tests (tests/test_canbus_e2e.py,
tests/canbus_probe_phoenix_py.toml): Talon FXes that share a CAN ID on SystemCore's CAN buses 1 and 2.

In teleop, Talon FX 1 on CAN_S1 runs at duty cycle 0.3 and Talon FX 1 on CAN_S2 at 0.6; Talon FX 2 on CAN_S1 at 0.2
and on CAN_S2 at 0.8 (the config binds Talon FX 2 without a bus, so scrimmage can't tell which is meant). Talon FX 2
on CAN_S2 is made only after LATE_LOOPS robot loops, so scrimmage has bound the bus-less binding to the one on CAN_S1
by then and keeps it. Prints one "canbus ..." line every 25 loops: each Talon FX's velocity, as <id>@<bus number>.
"""

import phoenix6
import wpilib
from phoenix6.canbus import CANBus, CANPort
from phoenix6.controls import DutyCycleOut

BUS1, BUS2 = CANBus(CANPort.CAN_S1), CANBus(CANPort.CAN_S2)
LATE_LOOPS = 10     # 0.2 s of 20 ms loops: scrimmage looks Talon FX 2 up every physics step once it exists,
#                    and the flywheels take longer than this to settle (the test stops then)


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        # (motor, duty cycle); the CAN_S2 Talon FX 2 comes later (robot_periodic)
        self.talons = [(phoenix6.hardware.TalonFX(1, BUS1), 0.3), (phoenix6.hardware.TalonFX(1, BUS2), 0.6),
                       (phoenix6.hardware.TalonFX(2, BUS1), 0.2)]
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
        if self.loops == LATE_LOOPS:     # after the print: a just-made Talon FX's signals aren't in yet
            self.talons.append((phoenix6.hardware.TalonFX(2, BUS2), 0.8))
            self.requests.append(DutyCycleOut(0.8))
