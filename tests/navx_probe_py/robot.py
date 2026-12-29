"""Test robot for scrimmage's NavX3 tests (tests/test_navx_py_e2e.py, tests/navx_probe_py.toml): it opens three Studica
NavX3s, as a team's code would, and reports what each says every loop.

  s0:  navx.Navx(3)                          CAN id 3 on CAN_S0 (the constructor's default bus)
  s1:  navx.Navx(7, wpilib.CANPort.CAN_S1)   CAN id 7 on CAN_S1
  usb: navx.Navx.usb(navx.UsbPort.USB1)      in SystemCore's USB port 1

The test binds the robot's gyro slot to one of them; the other two are never written (StudicaLib's simulation reads 0
for them). Each loop
prints one "navx <name> ..." line per NavX3: getYaw(), getAngle(), getRotation2d() in degrees, getAngularVelocity()'s
z (rad/s), getLinearAcceleration()'s x (m/s^2) and isConnected().
"""

import navx
import wpilib


def _num(v) -> str:
    return "None" if v is None else f"{v:.4f}"


class MyRobot(wpilib.TimedRobot):
    def __init__(self) -> None:
        super().__init__()
        self.navxes = {"s0": navx.Navx(3), "s1": navx.Navx(7, wpilib.CANPort.CAN_S1),
                       "usb": navx.Navx.usb(navx.UsbPort.USB1)}

    def robot_periodic(self) -> None:
        for name, n in self.navxes.items():
            rot, rate, accel = n.getRotation2d(), n.getAngularVelocity(), n.getLinearAcceleration()
            print(f"navx {name} yaw={_num(n.getYaw())} angle={_num(n.getAngle())} "
                  f"rot={_num(None if rot is None else rot.degrees())} avz={_num(None if rate is None else rate.z)} "
                  f"ax={_num(None if accel is None else accel.x)} conn={n.isConnected()}", flush=True)
