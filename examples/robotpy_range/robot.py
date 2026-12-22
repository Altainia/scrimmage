"""A practice robot for the 2026 test range (configs/range_practice.toml): WPILib only, no vendor libraries, and
nothing in here knows it's being simulated.

Hardware, all on PWM motor controllers:
  PWM 0 / 1   left / right drive (right side inverted)
  PWM 2       launcher: two motors on one signal, fixed hood
  PWM 3       hopper floor: moves FUEL from the hopper to the feeder
  PWM 4       feeder: hands FUEL to the launcher
  PWM 5       intake roller

Teleop, an Xbox controller on port 0 (the Drive tab's keyboard plays one: W/S, A/D, the digit keys):
  left stick (W/S, A/D)   arcade drive; the right stick's X (J/L) turns too
  A (1), held             intake
  B (2), held             shoot: the launcher spins up, and after SPIN_UP_S the hopper floor and feeder feed it

Autonomous: shoot the preload from where the robot starts, the same way.
"""

import wpilib
from wpilib_drivers import PWMSparkMax

LAUNCHER_OUTPUT = 0.5   # open loop: 7.0 m/s off the wheel for the first shot, 6.3 m/s by the fourth pair (the wheel
                        # slows as it fires), for shots from 2 to 3 m from the HUB's center
FEED_OUTPUT = 0.2       # slow, so the launcher wheel gets back up to speed between balls
INTAKE_OUTPUT = 0.8
SPIN_UP_S = 1.0         # the launcher's time to reach speed before the first ball


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.left = PWMSparkMax(0)
        self.right = PWMSparkMax(1)
        self.right.set_inverted(True)
        self.drive = wpilib.DifferentialDrive(self.left, self.right)
        self.launcher = PWMSparkMax(2)
        self.hopper_floor = PWMSparkMax(3)
        self.feeder = PWMSparkMax(4)
        self.intake = PWMSparkMax(5)
        self.stick = wpilib.XboxController(0)
        self.shoot_timer = wpilib.Timer()

    def _shoot(self, on: bool) -> None:
        """Spin the launcher while `on`; feed once it has been spinning SPIN_UP_S."""
        if not on:
            self.shoot_timer.stop()
            self.shoot_timer.reset()
            self.launcher.set_throttle(0.0)
            self.hopper_floor.set_throttle(0.0)
            self.feeder.set_throttle(0.0)
            return
        self.shoot_timer.start()
        self.launcher.set_throttle(LAUNCHER_OUTPUT)
        feed = FEED_OUTPUT if self.shoot_timer.get() >= SPIN_UP_S else 0.0
        self.hopper_floor.set_throttle(feed)
        self.feeder.set_throttle(feed)

    # ------------------------------------------------------------------ autonomous
    def autonomous_start(self) -> None:
        self.shoot_timer.reset()

    def autonomous_periodic(self) -> None:
        self.drive.arcade_drive(0.0, 0.0)
        self.intake.set_throttle(0.0)
        self._shoot(True)

    def autonomous_end(self) -> None:
        self._shoot(False)

    # ------------------------------------------------------------------ teleop
    def teleop_periodic(self) -> None:
        turn = max(-1.0, min(1.0, self.stick.get_left_x() + self.stick.get_right_x()))
        self.drive.arcade_drive(-self.stick.get_left_y(), -turn)
        self.intake.set_throttle(INTAKE_OUTPUT if self.stick.get_a_button() else 0.0)
        self._shoot(self.stick.get_b_button())

    def disabled_start(self) -> None:
        self._shoot(False)
        self.intake.set_throttle(0.0)

