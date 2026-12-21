package first.robot;

import org.wpilib.drive.DifferentialDrive;
import org.wpilib.driverstation.XboxController;
import org.wpilib.drivers.motor.PWMSparkMax;
import org.wpilib.framework.TimedRobot;
import org.wpilib.hardware.imu.OnboardIMU;
import org.wpilib.hardware.rotation.QuadratureEncoder;
import org.wpilib.math.geometry.Pose2d;
import org.wpilib.math.geometry.Rotation2d;
import org.wpilib.math.kinematics.DifferentialDriveOdometry;
import org.wpilib.smartdashboard.Field2d;
import org.wpilib.system.RobotController;
import org.wpilib.system.Timer;
import org.wpilib.telemetry.Telemetry;

/**
 * A plain WPILib differential-drive robot: nothing in here knows it's being simulated. The Java twin of
 * examples/robotpy_kitbot.
 *
 * <p>Hardware (same layout as WPILib's stock drive examples):
 *
 * <ul>
 *   <li>PWM 0 / 1: left / right motor controllers (right side inverted)
 *   <li>DIO 0,1 / 2,3: left / right quadrature encoders on the wheel shafts, 2048 counts per rev
 *   <li>Systemcore: its onboard IMU, mounted flat
 * </ul>
 *
 * <p>Autonomous: drive 2 m forward, turn 90 degrees left, drive 1 m forward, using only the encoders and
 * gyro for feedback. Teleop: arcade drive on an Xbox controller on port 0.
 */
public class Robot extends TimedRobot {
  private static final double WHEEL_RADIUS_M = 0.0762;
  private static final int ENCODER_CPR = 2048;
  private static final Pose2d START_POSE = new Pose2d(6.27, 0.0, new Rotation2d(Math.PI));

  private enum Kind { DRIVE, TURN, STOP }

  private record Step(Kind kind, Double dist, double heading) {}

  private static final Step[] STEPS = {
    new Step(Kind.DRIVE, 2.0, 0.0),
    new Step(Kind.TURN, null, 90.0),
    new Step(Kind.DRIVE, 1.0, 90.0),
    new Step(Kind.STOP, null, 90.0),
  };

  private final PWMSparkMax left = new PWMSparkMax(0);
  private final PWMSparkMax right = new PWMSparkMax(1);
  private final DifferentialDrive drive;
  private final QuadratureEncoder leftEnc = new QuadratureEncoder(0, 1);
  private final QuadratureEncoder rightEnc = new QuadratureEncoder(2, 3, true); // mirrored side
  private final OnboardIMU imu = new OnboardIMU(OnboardIMU.MountOrientation.FLAT);
  private final XboxController stick = new XboxController(0);
  private final DifferentialDriveOdometry odometry;
  private final Field2d field = new Field2d();

  private int step;
  private double stepStartDist;
  private int settled;

  public Robot() {
    right.setInverted(true);
    drive = new DifferentialDrive(left, right);
    for (QuadratureEncoder enc : new QuadratureEncoder[] {leftEnc, rightEnc}) {
      enc.setDistancePerPulse(2 * Math.PI * WHEEL_RADIUS_M / ENCODER_CPR);
    }
    odometry = new DifferentialDriveOdometry(imu.getRotation2d(), 0.0, 0.0, START_POSE);
  }

  @Override
  public void robotPeriodic() {
    Pose2d pose = odometry.update(imu.getRotation2d(), leftEnc.getDistance(), rightEnc.getDistance());
    field.setRobotPose(pose);
    Telemetry.log("Field", field);
    Telemetry.log("Gyro deg", Math.toDegrees(imu.getYawRadians()));
    Telemetry.log("Left m", leftEnc.getDistance());
    Telemetry.log("Right m", rightEnc.getDistance());
    Telemetry.log("Battery V", RobotController.getBatteryVoltage());
  }

  // ------------------------------------------------------------------ autonomous
  @Override
  public void autonomousStart() {
    leftEnc.reset();
    rightEnc.reset();
    imu.resetYaw();
    odometry.resetPosition(imu.getRotation2d(), 0.0, 0.0, START_POSE);
    step = 0;
    startStep();
  }

  private void startStep() {
    stepStartDist = avgDistance();
    settled = 0;
    Step s = STEPS[step];
    Pose2d pose = odometry.getPose();
    System.out.printf(
        "[auto t=%6.2f] step %d: %s dist=%s heading=%s  odometry=(%.3f, %.3f, %.1f)%n",
        Timer.getTimestamp(), step, s.kind().name().toLowerCase(), s.dist(), s.heading(),
        pose.getX(), pose.getY(), pose.getRotation().getDegrees());
  }

  private double avgDistance() {
    return (leftEnc.getDistance() + rightEnc.getDistance()) / 2;
  }

  private double heading() {
    return Math.toDegrees(imu.getYawRadians()); // CCW positive, like field coordinates
  }

  @Override
  public void autonomousPeriodic() {
    Step s = STEPS[step];
    double headingErr = s.heading() - heading();
    boolean done;
    switch (s.kind()) {
      case DRIVE -> {
        double remaining = s.dist() - (avgDistance() - stepStartDist);
        double speed = Math.max(-0.7, Math.min(0.7, 1.2 * remaining));
        if (Math.abs(speed) < 0.12) {
          speed = Math.copySign(0.12, speed);
        }
        drive.arcadeDrive(speed, 0.03 * headingErr, false);
        done = Math.abs(remaining) < 0.02;
      }
      case TURN -> {
        double rot = Math.max(-0.6, Math.min(0.6, 0.02 * headingErr));
        if (Math.abs(rot) < 0.25) {
          rot = Math.copySign(0.25, rot); // overcome skid-steer scrub
        }
        drive.arcadeDrive(0.0, rot, false);
        done = Math.abs(headingErr) < 1.5;
      }
      default -> {
        drive.arcadeDrive(0.0, 0.0);
        done = false;
      }
    }
    settled = done ? settled + 1 : 0;
    if (settled >= 3 && step < STEPS.length - 1) {
      step++;
      startStep();
    }
  }

  // ------------------------------------------------------------------ teleop
  @Override
  public void teleopPeriodic() {
    drive.arcadeDrive(-stick.getLeftY(), -stick.getRightX());
  }
}
