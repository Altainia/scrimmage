package frc.robot;

import com.revrobotics.ColorSensorV3;
import com.revrobotics.PersistMode;
import com.revrobotics.ResetMode;
import com.revrobotics.sim.SparkMaxSim;
import com.revrobotics.spark.FeedbackSensor;
import com.revrobotics.spark.SparkLowLevel.ControlType;
import com.revrobotics.spark.SparkLowLevel.MotorType;
import com.revrobotics.spark.SparkMax;
import com.revrobotics.spark.config.LimitSwitchConfig.Behavior;
import com.revrobotics.spark.config.SparkBaseConfig.IdleMode;
import com.revrobotics.spark.config.SparkMaxConfig;
import org.wpilib.driverstation.Joystick;
import org.wpilib.framework.TimedRobot;
import org.wpilib.hardware.bus.CANPort;
import org.wpilib.hardware.bus.I2C;
import org.wpilib.math.system.DCMotor;
import org.wpilib.system.RobotController;
import org.wpilib.util.Color;

import static org.wpilib.units.Units.RPM;

/**
 * Test robot for scrimmage's REV tests (tests/rev_probe.toml): an arm on SPARK MAX 1 (NEO, absolute encoder on its
 * data port, forward limit switch) with SPARK MAX 2 following it inverted, and a flywheel on SPARK MAX 3 (created
 * lazily in teleopStart) and SPARK MAX 4 (follows CAN id 9, which this program never creates). The Java twin of
 * tests/rev_probe_py.
 *
 * <p>Environment: PROBE_INVERT=1 configures SPARK 1 inverted, and its absolute encoder inverted; PROBE_FEEDBACK=abs
 * closes the arm's loop on the absolute encoder instead of the built-in encoder; PROBE_COLOR=1 adds a REV Color Sensor
 * V3 on I2C port 1 (the sensor's i2c = "mxp") and prints its readings on a "color ..." line every 5 loops;
 * PROBE_BUS=CAN_S2 (any CANPort name) puts every SPARK on that CAN bus instead of CAN_S0.
 *
 * <p>REVLib 2027 has no conversion factors, so the probe converts its readings itself: the built-in encoder's motor
 * rotations to arm degrees (60:1 gearbox) and the absolute encoder's rotations to degrees; its position PIDs and
 * MAXMotion work in those native units, with the gains and limits scaled to match.
 *
 * <p>Joystick 0 (WPILib 2027 numbers buttons from 0, as a scenario's buttons list does), in teleop and disabled alike
 * (a disabled SPARK ignores what it is sent): axis 0 is the arm's duty cycle; holding button 0 runs a position PID,
 * button 1 a MAXMotion move, both to axis 1 x 90 (degrees); pressing button 2 zeroes the arm's and the follower's
 * built-in encoders. Prints one "rev ..." line on each of the first 5 loops, then every 5 loops.
 */
public class Robot extends TimedRobot {
  static final double ARM_DEG_PER_ROT = 360.0 / 60.0;  // the built-in encoder: arm degrees per motor rotation

  static final CANPort BUS = CANPort.valueOf(System.getenv().getOrDefault("PROBE_BUS", "CAN_S0"));
  // created before the robot's first loop, in a static field
  static final SparkMax arm = new SparkMax(BUS, 1, MotorType.kBrushless);
  private final SparkMax follower = new SparkMax(BUS, 2, MotorType.kBrushless);
  private final SparkMax orphan = new SparkMax(BUS, 4, MotorType.kBrushless);
  private SparkMax shooter;  // created lazily, in teleopStart

  // A student-style physics sim, as in REV's examples. Under scrimmage the agent turns its iterate into a no-op.
  private final SparkMaxSim studentSim = new SparkMaxSim(arm, DCMotor.getNeo(2));

  private ColorSensorV3 eye;  // only with PROBE_COLOR=1: the other tests' devices stay as they were

  private final Joystick stick = new Joystick(0);
  private final boolean onAbs = "abs".equals(System.getenv("PROBE_FEEDBACK"));
  // WPILib 2027's robot clock is the monotonic clock, which scrimmage's lockstep pauses and steps but doesn't start
  // at 0: the probe prints its time since now, which lockstep holds at scrimmage's time 0
  private final long t0 = RobotController.getTime();
  private int loops = 0;

  public Robot() {
    boolean inverted = "1".equals(System.getenv("PROBE_INVERT"));
    if ("1".equals(System.getenv("PROBE_COLOR"))) {
      eye = new ColorSensorV3(I2C.Port.PORT_1);
    }
    // per native unit: per motor rotation (6 arm degrees), or per absolute-encoder rotation (360 degrees)
    double perUnit = onAbs ? 360.0 : ARM_DEG_PER_ROT;
    var cfg = new SparkMaxConfig();
    cfg.idleMode(IdleMode.kBrake).inverted(inverted);
    cfg.absoluteEncoder.inverted(inverted).zeroOffset(0.1);
    cfg.limitSwitch.forwardLimitSwitchTriggerBehavior(Behavior.kStopMovingMotor);
    cfg.closedLoop.feedbackSensor(onAbs ? FeedbackSensor.kAbsoluteEncoder : FeedbackSensor.kPrimaryEncoder)
        .pid(0.02 * perUnit, 0.0, 0.0).outputRange(-0.5, 0.5);
    if (onAbs) {  // the absolute encoder reads [0, 1): take the short way round, as MAXSwerve's turning does
      cfg.closedLoop.positionWrappingEnabled(true).positionWrappingInputRange(0, 1);
    }
    // 90 arm degrees/s and 180 /s^2, in native units per second (MAXMotion's velocity is per minute: rpm)
    cfg.closedLoop.maxMotion.cruiseVelocity(90.0 / perUnit * 60.0).maxAcceleration(180.0 / perUnit * 60.0);
    report("arm", arm.configure(cfg, ResetMode.kResetSafeParameters, PersistMode.kNoPersistParameters));

    var f = new SparkMaxConfig();
    f.idleMode(IdleMode.kBrake).follow(arm, true);
    report("follower", follower.configure(f, ResetMode.kResetSafeParameters, PersistMode.kNoPersistParameters));
    var o = new SparkMaxConfig();
    o.follow(9);
    report("orphan", orphan.configure(o, ResetMode.kResetSafeParameters, PersistMode.kNoPersistParameters));
  }

  private static void report(String name, Object status) {
    System.out.printf("cfg %s %s%n", name, status);
  }

  @Override
  public void teleopStart() {
    if (shooter == null) {
      shooter = new SparkMax(BUS, 3, MotorType.kBrushless);
      System.out.println("created SPARK MAX 3");
    }
  }

  @Override
  public void teleopPeriodic() {
    shooter.setThrottle(0.5);
    command();
  }

  @Override
  public void disabledPeriodic() {
    command();
  }

  private void command() {
    if (stick.getRawButtonPressed(2)) {
      arm.getEncoder().setPosition(0);
      follower.getEncoder().setPosition(0);
      System.out.printf("zeroed at loop=%d%n", loops);
    }
    double target = stick.getRawAxis(1) * 90.0;  // degrees: arm degrees, or the absolute encoder's reading
    double nativeTarget = onAbs ? target / 360.0 : target / ARM_DEG_PER_ROT;
    if (stick.getRawButton(0)) {
      arm.getClosedLoopController().setSetpoint(nativeTarget, ControlType.kPosition);
    } else if (stick.getRawButton(1)) {
      arm.getClosedLoopController().setSetpoint(nativeTarget, ControlType.kMAXMotionPositionControl);
    } else {
      arm.setThrottle(stick.getRawAxis(0));
    }
  }

  @Override
  public void simulationPeriodic() {
    studentSim.iterate(RPM.of(1000.0));
  }

  @Override
  public void robotPeriodic() {
    if (eye != null && loops % 5 == 0) {
      var raw = eye.getRawColor();
      Color color = eye.getColor();
      System.out.printf("color raw=%d,%d,%d ir=%d rgb=%.4f,%.4f,%.4f prox=%d%n", raw.red, raw.green, raw.blue,
          eye.getIR(), color.red, color.green, color.blue, eye.getProximity());
    }
    if (++loops <= 5 || loops % 5 == 0) {
      System.out.printf("rev loop=%d t=%.4f abs=%.4f rel=%.4f rel2=%.4f app1=%.4f app2=%.4f cur1=%.3f cur2=%.3f"
              + " fwd=%b app3=%.4f app4=%.4f%n",
          loops, (RobotController.getTime() - t0) / 1e9, arm.getAbsoluteEncoder().getPosition().get() * 360.0,
          arm.getEncoder().getPosition().get() * ARM_DEG_PER_ROT, follower.getEncoder().getPosition().get(),
          arm.getAppliedOutput().get(), follower.getAppliedOutput().get(), arm.getOutputCurrent().get(),
          follower.getOutputCurrent().get(), arm.getForwardLimitSwitch().isPressed().get(),
          shooter == null ? 0.0 : shooter.getAppliedOutput().get(), orphan.getAppliedOutput().get());
    }
  }
}
