"""A plain WPILib differential-drive robot: nothing in here knows it's being simulated.

Hardware (same layout as WPILib's stock drive examples):
  PWM 0 / 1        left / right motor controllers (right side inverted)
  DIO 0,1 / 2,3    left / right quadrature encoders on the wheel shafts, 2048 counts per rev
  Systemcore       its onboard IMU, mounted flat

Autonomous: drive 2 m forward, turn 90 degrees left, drive 1 m forward, using only the encoders
and gyro for feedback. Teleop: arcade drive on an Xbox controller on port 0.
"""

import math

import telemetry
import wpilib
from wpilib_drivers import PWMSparkMax
from wpimath import DifferentialDriveOdometry, Pose2d, Rotation2d

WHEEL_RADIUS_M = 0.0762
ENCODER_CPR = 2048
START_POSE = Pose2d(6.27, 0.0, Rotation2d(math.pi))   # configs/kitbot.toml's start_pose: WPILib 2027 field coordinates


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.left = PWMSparkMax(0)
        self.right = PWMSparkMax(1)
        self.right.set_inverted(True)
        self.drive = wpilib.DifferentialDrive(self.left, self.right)

        self.left_enc = wpilib.QuadratureEncoder(0, 1)
        self.right_enc = wpilib.QuadratureEncoder(2, 3, True)  # mirrored side
        for enc in (self.left_enc, self.right_enc):
            enc.set_distance_per_pulse(2 * math.pi * WHEEL_RADIUS_M / ENCODER_CPR)

        self.imu = wpilib.OnboardIMU(wpilib.OnboardIMU.MountOrientation.FLAT)
        self.stick = wpilib.XboxController(0)

        self.odometry = DifferentialDriveOdometry(self.imu.get_rotation2d(), 0.0, 0.0, START_POSE)
        self.field = wpilib.Field2d()

    def robot_periodic(self) -> None:
        pose = self.odometry.update(self.imu.get_rotation2d(),
                                    self.left_enc.get_distance(), self.right_enc.get_distance())
        self.field.set_robot_pose(pose)
        telemetry.log("Field", self.field)
        telemetry.log("Gyro deg", math.degrees(self.imu.get_yaw()))
        telemetry.log("Left m", self.left_enc.get_distance())
        telemetry.log("Right m", self.right_enc.get_distance())
        telemetry.log("Battery V", wpilib.RobotController.get_battery_voltage())

    # ------------------------------------------------------------------ autonomous
    def autonomous_start(self) -> None:
        self.left_enc.reset()
        self.right_enc.reset()
        self.imu.reset_yaw()
        self.odometry.reset_position(self.imu.get_rotation2d(), 0.0, 0.0, START_POSE)
        self.steps = [("drive", 2.0, 0.0), ("turn", None, 90.0), ("drive", 1.0, 90.0), ("stop", None, 90.0)]
        self.step = 0
        self._start_step()

    def _start_step(self) -> None:
        self.step_start_dist = self._avg_distance()
        self.settled = 0
        kind, dist, hdg = self.steps[self.step]
        pose = self.odometry.get_pose()
        print(f"[auto t={wpilib.Timer.get_timestamp():6.2f}] step {self.step}: {kind} "
              f"dist={dist} heading={hdg}  odometry=({pose.x:.3f}, {pose.y:.3f}, {pose.rotation().degrees():.1f})",
              flush=True)

    def _avg_distance(self) -> float:
        return (self.left_enc.get_distance() + self.right_enc.get_distance()) / 2

    def _heading(self) -> float:
        return math.degrees(self.imu.get_yaw())  # CCW positive, like field coordinates

    def autonomous_periodic(self) -> None:
        kind, dist, hdg = self.steps[self.step]
        heading_err = hdg - self._heading()
        if kind == "drive":
            remaining = dist - (self._avg_distance() - self.step_start_dist)
            speed = max(-0.7, min(0.7, 1.2 * remaining))
            if abs(speed) < 0.12:
                speed = math.copysign(0.12, speed)
            self.drive.arcade_drive(speed, 0.03 * heading_err, False)
            done = abs(remaining) < 0.02
        elif kind == "turn":
            rot = max(-0.6, min(0.6, 0.02 * heading_err))
            if abs(rot) < 0.25:
                rot = math.copysign(0.25, rot)  # overcome skid-steer scrub
            self.drive.arcade_drive(0.0, rot, False)
            done = abs(heading_err) < 1.5
        else:
            self.drive.arcade_drive(0.0, 0.0)
            done = False

        self.settled = self.settled + 1 if done else 0
        if self.settled >= 3 and self.step < len(self.steps) - 1:
            self.step += 1
            self._start_step()

    # ------------------------------------------------------------------ teleop
    def teleop_periodic(self) -> None:
        self.drive.arcade_drive(-self.stick.get_left_y(), -self.stick.get_right_x())


if __name__ == "__main__":
    wpilib.run(MyRobot)
