"""Test robot for scrimmage's pneumatics tests (tests/test_pneumatics_robot_e2e.py): a single solenoid on a CTRE PCM's
channel 3, a double solenoid on a REV Pneumatic Hub's channels 4 and 5 (hub 1), and a compressor on the PCM. The hub
runs its compressor on its digital pressure switch (closed loop).

teleop_start turns the single solenoid on and the double solenoid forward. 1 s later the robot prints one line with
what it reads back: "pneumatics pcm_switch=<bool> ph_switch=<bool> ph_on=<bool> ph_amps=<A>".
"""

import wpilib

PCM = wpilib.PneumaticsModuleType.CTRE_PCM
PH = wpilib.PneumaticsModuleType.REV_PH
BUS = wpilib.CANPort.CAN_S0      # Systemcore's first CAN bus


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.single = wpilib.Solenoid(BUS, PCM, 3)
        self.double = wpilib.DoubleSolenoid(BUS, PH, 4, 5)
        self.compressor = wpilib.Compressor(BUS, PCM)
        self.hub = wpilib.PneumaticHub(BUS, 1)
        self.hub.enable_compressor_digital()
        self.start = None
        self.printed = False

    def teleop_start(self) -> None:
        self.single.set(True)
        self.double.set(wpilib.DoubleSolenoid.Value.FORWARD)
        self.start = wpilib.Timer.get_timestamp()

    def teleop_periodic(self) -> None:
        if not self.printed and wpilib.Timer.get_timestamp() - self.start >= 1.0:
            self.printed = True
            print(f"pneumatics pcm_switch={self.compressor.get_pressure_switch_value()} "
                  f"ph_switch={self.hub.get_pressure_switch()} ph_on={self.hub.get_compressor()} "
                  f"ph_amps={self.hub.get_compressor_current():.2f}", flush=True)
