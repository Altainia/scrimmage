"""Probe robot for the lockstep extension tests: reports its loop count and clock over a SimDevice."""

import os
import time

import hal
import wpilib

_D = hal.SimDevice.Direction


def _now_us() -> int:
    return wpilib.RobotController.get_time() // 1000   # the robot clock, in nanoseconds on 2027


class MyRobot(wpilib.TimedRobot):
    def __init__(self):
        # PROBE_INIT_DELAY: slow constructor work before TimedRobot creates its notifier
        time.sleep(float(os.environ.get("PROBE_INIT_DELAY", "0")))
        super().__init__()
        # "Probe" has no "Type:" prefix, so the ws client relays it as {"type": "SimDevice", "device": "Probe"}
        self.dev = hal.SimDevice("Probe")
        self.init_us = self.dev.create_long("init_us", _D.OUTPUT, _now_us())
        self.loop_us = self.dev.create_long("loop_us", _D.OUTPUT, 0)
        self.loops = self.dev.create_long("loops", _D.OUTPUT, 0)
        self.fast = self.dev.create_long("fast", _D.OUTPUT, 0)
        # PROBE_IMU=1: read the onboard IMU every loop and report what robot code sees
        self.imu = wpilib.OnboardIMU(wpilib.OnboardIMU.MountOrientation.FLAT) if os.environ.get("PROBE_IMU") else None
        if self.imu is not None:
            self.imu_yaw = self.dev.create_double("imu_yaw", _D.OUTPUT, 0.0)
            self.imu_rate_z = self.dev.create_double("imu_rate_z", _D.OUTPUT, 0.0)
            self.imu_accel_z = self.dev.create_double("imu_accel_z", _D.OUTPUT, 0.0)
        self.add_periodic(self._fast, 0.005)

    def _fast(self):
        self.fast.set(self.fast.get() + 1)

    def robot_periodic(self):
        if self.loops.get() + 1 == int(os.environ.get("PROBE_CRASH_AT_LOOP", "0")):
            raise RuntimeError("probe robot crashed on purpose")
        if self.imu is not None:
            self.imu_yaw.set(self.imu.get_yaw())
            self.imu_rate_z.set(self.imu.get_gyro_rate_z())
            self.imu_accel_z.set(self.imu.get_accel_z())
        # loop_us first: by the time scrimmage sees `loops` change, this loop's clock reading is already there
        self.loop_us.set(_now_us())
        self.loops.set(self.loops.get() + 1)
