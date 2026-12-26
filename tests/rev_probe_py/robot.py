"""Test robot for scrimmage's RobotPy REV tests (tests/rev_probe_py.toml), the RobotPy twin of tests/rev_probe: an arm
on SPARK MAX 1 (NEO, absolute encoder on its data port, forward limit switch) with SPARK MAX 2 following it inverted,
and a flywheel on SPARK MAX 3 (created lazily in teleopInit) and SPARK MAX 4 (follows CAN id 9, which this program
never creates).

Environment: PROBE_INVERT=1 configures SPARK 1 inverted, and its absolute encoder inverted; PROBE_FEEDBACK=abs closes
the arm's loop on the absolute encoder instead of the built-in encoder; PROBE_SHOOTER=velocity runs the flywheel on a
velocity PID (3000 rpm), which acts on REV's simulated velocity, instead of duty cycle 0.5; PROBE_SHOOTER_AT=start
creates the flywheel's SPARK in __init__ instead of teleop_start.

REVLib 2027 has no conversion factors, so the probe converts its readings itself: the built-in encoder's motor
rotations to arm degrees (60:1 gearbox) and the absolute encoder's rotations to degrees; its position PIDs work in
those native units, with the gains scaled to match.

Joystick 0 (WPILib 2027 numbers buttons from 0, as a scenario's buttons list does), in teleop and disabled alike (a disabled SPARK ignores what it is sent): axis 0 is the arm's duty cycle;
holding button 0 runs a position PID to axis 1 x 90 (degrees); pressing button 2 zeroes the arm's and the follower's
built-in encoders. Prints one "rev ..." line on each of the first 5 loops, then every 5 loops.
"""

import os

import rev
import wpilib
from wpimath import DCMotor

BRUSHLESS = rev.SparkLowLevel.MotorType.BRUSHLESS
CAN = wpilib.CANPort.CAN_S0
RESET, NO_PERSIST = rev.ResetMode.RESET_SAFE_PARAMETERS, rev.PersistMode.NO_PERSIST_PARAMETERS
ARM_DEG_PER_ROT = 360.0 / 60.0   # the built-in encoder: arm degrees per motor rotation (60:1 gearbox)


def report(name: str, status) -> None:
    print(f"cfg {name} {status}", flush=True)


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        # WPILib 2027's robot clock is the monotonic clock, which scrimmage's lockstep pauses and steps but doesn't
        # start at 0: the probe prints its time since now, which lockstep holds at scrimmage's time 0
        self.t0 = wpilib.RobotController.get_time()
        self.arm = rev.SparkMax(CAN, 1, BRUSHLESS)
        self.follower = rev.SparkMax(CAN, 2, BRUSHLESS)
        self.orphan = rev.SparkMax(CAN, 4, BRUSHLESS)
        self.shooter = None  # created lazily, in teleop_start, unless PROBE_SHOOTER_AT=start
        if os.environ.get("PROBE_SHOOTER_AT") == "start":
            self._make_shooter()
        # A student-style physics sim, as in REV's examples. Under scrimmage the helper turns its iterate into a no-op.
        self.student_sim = rev.SparkMaxSim(self.arm, DCMotor.neo(2))
        self.stick = wpilib.Joystick(0)
        self.loops = 0

        inverted = os.environ.get("PROBE_INVERT") == "1"
        self.on_abs = os.environ.get("PROBE_FEEDBACK") == "abs"
        cfg = rev.SparkMaxConfig()
        cfg.set_idle_mode(rev.SparkMaxConfig.IdleMode.BRAKE).inverted(inverted)
        cfg.absolute_encoder.inverted(inverted).zero_offset(0.1)
        cfg.limit_switch.forward_limit_switch_trigger_behavior(rev.LimitSwitchConfig.Behavior.STOP_MOVING_MOTOR)
        sensor = rev.FeedbackSensor.ABSOLUTE_ENCODER if self.on_abs else rev.FeedbackSensor.PRIMARY_ENCODER
        # 0.02 per arm degree: per motor rotation (6 arm degrees), or per absolute-encoder rotation (360 degrees)
        cfg.closed_loop.set_feedback_sensor(sensor).pid(0.02 * (360.0 if self.on_abs else ARM_DEG_PER_ROT), 0.0, 0.0) \
            .output_range(-0.5, 0.5)
        if self.on_abs:  # the absolute encoder reads [0, 1): take the short way round, as MAXSwerve's turning does
            cfg.closed_loop.position_wrapping_enabled(True).position_wrapping_input_range(0, 1)
        report("arm", self.arm.configure(cfg, RESET, NO_PERSIST))

        f = rev.SparkMaxConfig()
        f.set_idle_mode(rev.SparkMaxConfig.IdleMode.BRAKE).follow(self.arm, True)
        report("follower", self.follower.configure(f, RESET, NO_PERSIST))
        o = rev.SparkMaxConfig()
        o.follow(9)
        report("orphan", self.orphan.configure(o, RESET, NO_PERSIST))

    def _make_shooter(self) -> None:
        self.shooter = rev.SparkMax(CAN, 3, BRUSHLESS)
        print("created SPARK MAX 3", flush=True)
        if os.environ.get("PROBE_SHOOTER") == "velocity":
            c = rev.SparkMaxConfig()
            c.closed_loop.pid(0.0005, 0.0, 0.0)
            report("shooter", self.shooter.configure(c, RESET, NO_PERSIST))

    def teleop_start(self) -> None:
        if self.shooter is None:
            self._make_shooter()

    def teleop_periodic(self) -> None:
        if os.environ.get("PROBE_SHOOTER") == "velocity":
            self.shooter.get_closed_loop_controller().set_setpoint(3000.0, rev.SparkBase.ControlType.VELOCITY)
        else:
            self.shooter.set_throttle(0.5)
        self.command()

    def disabled_periodic(self) -> None:
        self.command()

    def command(self) -> None:
        if self.stick.get_raw_button_pressed(2):
            self.arm.get_encoder().set_position(0)
            self.follower.get_encoder().set_position(0)
            print(f"zeroed at loop={self.loops}", flush=True)
        target = self.stick.get_raw_axis(1) * 90.0   # degrees: arm degrees, or the absolute encoder's reading
        if self.stick.get_raw_button(0):
            native = target / 360.0 if self.on_abs else target / ARM_DEG_PER_ROT
            self.arm.get_closed_loop_controller().set_setpoint(native, rev.SparkBase.ControlType.POSITION)
        else:
            self.arm.set_throttle(self.stick.get_raw_axis(0))

    def simulation_periodic(self) -> None:
        self.student_sim.iterate(1000.0)

    def robot_periodic(self) -> None:
        self.loops += 1
        if self.loops <= 5 or self.loops % 5 == 0:
            a = self.arm
            print(f"rev loop={self.loops} t={(wpilib.RobotController.get_time() - self.t0) / 1e9:.4f}"
                  f" abs={a.get_absolute_encoder().get_position().get() * 360.0:.4f}"
                  f" rel={a.get_encoder().get_position().get() * ARM_DEG_PER_ROT:.4f}"
                  f" rel2={self.follower.get_encoder().get_position().get():.4f}"
                  f" app1={a.get_applied_output().get():.4f}"
                  f" app2={self.follower.get_applied_output().get():.4f} cur1={a.get_output_current().get():.3f}"
                  f" cur2={self.follower.get_output_current().get():.3f}"
                  f" fwd={'true' if a.get_forward_limit_switch().get() else 'false'}"
                  f" app3={0.0 if self.shooter is None else self.shooter.get_applied_output().get():.4f}"
                  f" app4={self.orphan.get_applied_output().get():.4f}", flush=True)
