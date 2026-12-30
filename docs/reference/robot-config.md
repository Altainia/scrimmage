# The robot config

A robot config is the TOML file that describes one robot: its parts, which device IDs your robot code uses, and how
Scrimmage starts the robot program. This page is for people who read or edit the file by hand.

**You don't have to write it by hand.** The app's **Robot** tab writes the `[[part]]` entries, their places and their
device IDs, and its **Robot code** panel writes `[robot_program]` and the start pose: see
[the Robot tab](../guide/assembler.md). To start a new robot, press **Open ▾**, then **New robot…**, and pick a
**Start from** (a swerve drive, a swerve drive with REV motors, or a tank drive).

The parts themselves (`part.toml`, every `[[part]]` key and the stock parts' parameters) are in
[Parts and the assembler](parts.md).

## Field coordinates

Every position you give Scrimmage or read from it is in WPILib 2027's field coordinates: `[robot] start_pose`,
`[partner] start`, a config's `[[range.source]]` and `[[range.sink]]` centers, scenario `pose` checks, the MCP tools,
`/MuJoCo/GroundTruthPose`, `run.csv`, reports and the app's numbers.

- Meters from the field's center.
- +x points toward the blue alliance wall, and +y to the left when facing +x.
- Headings are degrees counterclockwise from +x.

So `[6.27, 0.0, 180.0]` on the 16.54 m field is 2 m from the blue wall on the center line, facing the red wall. The app
draws the field with the blue wall on the left.

Range files (`[[element]]` centers, named starts, goals) keep the 2026 corner coordinates they were written in;
Scrimmage converts them. A hand-written `[model] mjcf` robot with no range is placed on a 16.54 × 8.07 m field whose
center is at MuJoCo (8.27, 4.035). The app takes the center from the floor plane, so center a hand-written floor there
too.

## Building a robot from parts

You list the robot's **parts**. Scrimmage assembles them into a MuJoCo model and binds your robot program's devices to
their joints, so there is no model file to write. A part is either a stock part that ships with Scrimmage (a chassis,
a swerve module, an elevator, an arm, a flywheel, a roller, a tank drive), or a folder with a `part.toml` (an intake
from your CAD, say).

Two words to know:

- A **slot** is a place on a part where a device plugs in. The elevator has a `lift` motor slot and an `encoder` slot.
- A **mount** is a named spot on a part that other parts bolt onto. The chassis has `front_left`, `center`, `top` and
  more.

The Robot tab's parts library lists the stock parts; **Details** on a part shows its parameters, defaults, slots and
mounts. (`scrimmage parts` and `scrimmage parts elevator` print the same from a terminal.)

This is a swerve robot, shortened from `configs/swerve.toml`:

```toml
[robot]
start_pose = [6.27, 0.0, 180.0]       # x (m), y (m), heading (degrees) on the field (the Robot code panel writes this)

[[part]]
name = "drive"                        # your name for it; joints and bodies get it as a prefix
stock = "chassis"                     # a stock part, with its parameters as keys
mass = 46.0                           # kg
ids = { gyro = "Pigeon2:13" }         # the device ID of the part's "gyro" slot

[[part]]
name = "fl"
stock = "swerve/MK4i"
ratio = "L2"                          # a named gear ratio, or your own number
attach = "drive.front_left"           # <part>.<mount>: a corner of the chassis
ids = { drive = "TalonFX:1", steer = "TalonFX:2", encoder = "CANcoder:9" }

[[part]]
name = "fr"
stock = "swerve/MK4i"
ratio = "L2"
attach = "drive.front_right"
drive_invert = true                   # right-side drive motors are inverted
ids = { drive = "TalonFX:3", steer = "TalonFX:4", encoder = "CANcoder:10" }
# ... the back left and back right modules are the same
```

- **`name`** is required and unique. It prefixes everything the part adds, so the joints above are `fl.steer` and
  `fl.drive`, and a scenario can check `joint.fl.steer.position` or `motor.fl.drive.current`.
- **`stock`** names a stock part, or **`path = "../parts/intake"`** names a folder with a `part.toml` (relative to the
  config file). Every other key that isn't listed here is a parameter of the stock part.
- **`attach = "<part>.<mount>"`** bolts the part to another part's mount. `pos = [x, y, z]` (meters) and
  `rot = [roll, pitch, yaw]` (degrees) offset it from that mount. Exactly one part, the root, has no `attach`;
  `[robot] start_pose` places it (default `[6.27, 0.0, 180.0]`, on the blue side facing the red wall). The chassis
  origin is on the floor and its corner mounts are at the module centers, so modules sit with their wheels on the
  carpet.
- **`ids`** gives each of the part's slots a device. The short forms are:
  - `"PWM:0"`, `"DIO:4"` (the first channel of an `Encoder(4, 5)`);
  - CTRE's `"TalonFX:3"`, `"CANcoder:9"`, `"Pigeon2:13"`;
  - REV's `"SparkMax:3"`, `"SparkFlex:3"`, `"SparkMaxAbs:3"`, `"SparkFlexAbs:3"` (see [REV robots](../guide/rev.md));
  - Studica's `"NavX3:3"` or `"NavX3:USB1"` (RobotPy; see [NavX3](parts.md#navx3));
  - for a cylinder's valve, `"PCM:3"` or `"PH:3,4"` (a single or a double solenoid; see [Valve IDs](parts.md#valve-ids));
  - fast-mode devices take a name, not a number: `"SimMotor:fl_drive"`, `"SimEncoder:fl_turn"` and `"SimGyro:imu"` (no
    spaces) become `scrimmage = "<name>"`.

  A slot with more than one motor takes a list, `["TalonFX:3", "TalonFX:4"]`. For anything else (the onboard IMU,
  `counts_per_rev`, `neutral = "brake"`) give a table of the binding keys from [Bindings](#bindings):
  `{ onboard = true }`, `{ can = "VictorSPX[3]" }`, `{ channel_a = 0, counts_per_rev = 2048 }`. A CAN ID can name its
  CAN bus, `"TalonFX:3@CAN_S1"` (see [Several CAN buses](#several-can-buses)).
- **Warnings.** A slot with no ID still works, but it's reported when the simulation starts, for example
  `dt.left has no device ID, so it won't move`. It shows up in the terminal log of `serve` and `run`
  (`WARNING scrimmage: dt.left has no device ID, so it won't move`), in an agent session's `session_status`, and as a
  note in the scenario report. A wrong ID, an unknown parameter or a slot that doesn't exist is an error that names
  the part and the key.
- Some slots drive more than one motor: the elevator's `lift` has `count = 2` motors by default, and the
  differential's `left` and `right` have 2 each. Give such a slot one ID (all its motors move together as one device)
  or a list with one ID per motor (`lift = ["TalonFX:5", "TalonFX:6"]`).
- Robot geoms collide with the field and the obstacle, never with each other. A stock mechanism (an elevator, an arm,
  a launcher...) touches nothing unless its part sets `collide = true`
  ([Stock parts that collide](parts.md#stock-parts-that-collide)).

Mechanisms attach the same way, to a chassis mount or to another mechanism. An elevator on the chassis with an arm on
its carriage:

```toml
[[part]]
name = "elevator"
stock = "elevator"
attach = "drive.center"               # the chassis's center mount
pos = [0.1, 0.0, 0.12]                # offset from it (m)
travel = 1.0
ids = { lift = ["TalonFX:5", "TalonFX:6"], encoder = "CANcoder:7" }

[[part]]
name = "arm"
stock = "arm"
attach = "elevator.carriage"          # the elevator's moving top stage
ids = { pivot = "TalonFX:8", encoder = "CANcoder:9" }
```

Two more examples: `configs/kitbot.toml` (chassis and tank drive) and `configs/elevator_arm.toml` (a two-stage
elevator with an arm on its carriage).

To make your own part, use the [Part tab](../guide/part-tab.md) on your CAD, or write a `part.toml` (bodies, joints,
motor and encoder slots, mounts): an intake is 18 lines, as in [Parts and the assembler](parts.md). For CAD, a
part's geoms can be meshes (STL/OBJ), which are best used for looks, with simple boxes for contact.

To see what the parts assemble to, `scrimmage model configs/kitbot.toml -o kitbot.xml` writes the MJCF (leave out
`-o` to print it). An agent session's `robot_parts` tool lists the parts, their slots, device IDs, mounts and joints.

To check the robot against a season's weight and size rules, see [Robot inspection](../guide/inspection.md).

## Bindings

Each slot of a part becomes one of the device bindings below. Parts write them for you; the keys are the same ones an
`ids` table accepts. `configs/kitbot.toml` is fully commented.

`[[analog]]` and `[[digital]]` entries still work next to `[[part]]`, because parts don't make potentiometers or limit
switches. Name a part's joint with its prefix: `joint = "elevator.carriage"`. `[[motor]]`, `[[encoder]]` and
`[[gyro]]` entries don't go with `[[part]]`: give the slot an ID instead.

| Binding | Robot side | World side |
|---|---|---|
| `[[motor]] pwm = 0` | `PWMSparkMax(0)` etc. (`wpilib_drivers`): the `PWMMotorController[0]` SimDevice's `<Throttle` | applies `Kt·I·gear_ratio·efficiency` to `joint` |
| `[[motor]] can = "TalonFX[3]"` | `CANMotor` SimDevice `<percentOutput`, `<brakeMode` | same, and reports `motorCurrent` and `busVoltage` |
| `[[encoder]] channel_a = 0` | `Encoder(0, 1)`: sets `>count` and signed `>period` | joint angle × `ratio` × `counts_per_rev` |
| `[[encoder]] can = "TalonFX[3]"` | `CANEncoder` `>position` (rot) and `>velocity` (rps) | joint angle × `ratio` |
| `[[gyro]] onboard = true` | `OnboardIMU`: the lockstep extension's `ScrimmageIMU` device (rad, rad/s, m/s²) | body yaw (unwrapped), roll, pitch, rates, gravity |
| `[[gyro]] device = "<name>"` | a `Gyro` SimDevice's angle/rate (CW+ by default) | body yaw, unwrapped |
| `[[gyro]] studica = "NavX3:3"` | robotpy-navx's `Navx(3)`: StudicaLib's `NavX3[3]` SimDevice ([NavX3](parts.md#navx3)) | body yaw (unwrapped and wrapped), roll, pitch, quaternions, rates, acceleration without gravity |
| `[[analog]] port = 0` | `AnalogInput` voltage | `offset + volts_per_unit · joint position` |
| `[[digital]] channel = 9` | `DigitalInput`, active-low by default | true while the joint is in `[min, max]` |
| a cylinder's `valve = "PCM:3"` (or `"PCM:4,5"`) | `Solenoid(bus, PneumaticsModuleType.CTRE_PCM, 3)` (WPILib 2027: the `CANPort` first; or a `DoubleSolenoid`) reads `<output`; the PCM's `<closed_loop` (on once the module is made; `Compressor.disable()` turns it off) runs the compressor | the cylinder's valve: extend, retract or hold; sends the PCM `>pressure_switch`, `>on` and `>current` |
| a cylinder's `valve = "PH:3"` (or `"PH:4,5"`) | the same on a REV Pneumatic Hub (`PneumaticsModuleType.REV_PH`), relayed by the lockstep extension; `getPressure()` reads 0 | the same, into the hub's switch, compressor and current |
| `[[sensor]] kind = "beam"`, `dio = 4` | `DigitalInput(4)`, active-low by default | false while a game piece breaks the beam from `from` to `to` |
| `[[sensor]] kind = "distance"`, `analog = 0` (or `dio`) | `AnalogInput(0)` voltage (or a `DigitalInput`) | `volts_per_m` × the distance to the first piece (or anything) it sees, 0 to 5 V (or on closer than `threshold`) |
| `[[sensor]] kind = "color"`, `i2c = "port1"` | REVLib's `ColorSensorV3(I2C.Port.PORT_1)` (`"port0"` is `PORT_0`; the 2026 names `"onboard"` and `"mxp"` still work): SimDevice `REV Color Sensor V3[1,82]` | the color, IR and proximity of the piece in front, within 10 cm |

`AnalogGyro` and `DutyCycleEncoder` have no binding
([#200](https://github.com/Altainia/scrimmage/issues/200)).

`[[sensor]]` tables (beam breaks, distance sensors and color sensors that see game pieces) go in the config next to the
`[[part]]`s, each on a robot body: see [Sensors](../guide/sensors.md).

**Motors.** Motor types include `CIM, MiniCIM, Bag, Vex775Pro, NEO, NEO550, NeoVortex, Falcon500(FOC),
KrakenX60(FOC)`. The constants come from WPILib's `DCMotor`. For anything else, pass a table:
`motor = {stall_torque=, stall_current=, free_current=, free_rpm=}`. Brake and coast at neutral are modeled: brake
shorts the motor for back-EMF braking, and coast opens it. Disabled robots output neutral, the same as on a real robot
controller.

## Vendor motor controllers (CTRE, REV, Studica)

Phoenix 6 devices (`ctre = "TalonFX:1"`, CANcoder, Pigeon 2), REV SPARKs (`rev = "SparkMax:1"`) and Studica's NavX3
(`studica = "NavX3:3"`) are bound directly. The short forms in `ids` (`"TalonFX:1"`, `"SparkMax:1"`) mean the same.

- `ctre = "<Kind>:<id>"` takes `TalonFX` in `[[motor]]`, `CANcoder` in `[[encoder]]` and `Pigeon2` in `[[gyro]]`, with
  a CAN ID from 0 to 62. `configs/swerve.toml` has eight motors, four CANcoders and a Pigeon 2.
- If your robot names a device differently from what `ctre` implies, add `device = "<SimDevice name>"` to that slot's
  `ids` table (`{ ctre = "TalonFX:1", device = "..." }`). A configured device the robot never creates is reported with
  the names it did create.
- Phoenix motors default to `neutral = "coast"`, Phoenix 6's factory NeutralMode. Set `neutral = "brake"` when your
  code configures Brake: Phoenix doesn't put its neutral mode on the wire, so Scrimmage can't read it from your code.
- `scrimmage = "<name>"` binds a fast-mode device (`ScrimmageMotor`, `ScrimmageEncoder` or `ScrimmageGyro`, made by the
  fast-mode robot library) in `[[motor]]`, `[[encoder]]` and `[[gyro]]`. It follows the same conventions as `ctre`
  (`gear_ratio`, `invert`, `neutral` is taken from the device, encoder `offset`). A bound device the robot never
  creates is reported as a fast-mode problem. See [Fast mode](../command-line/fast-mode.md).

REV robots are on [their own page](../guide/rev.md). What Phoenix 6 robots should know (they run in real time) is in
[Java robots set up by hand](../command-line/java.md#things-your-robot-code-should-know); it applies to RobotPy
Phoenix robots too.

`shims/python/ws_can_shim.py` republishes a vendor motor controller as the protocol's standard `CANMotor` and
`CANEncoder` devices, so Scrimmage can drive a controller it doesn't bind directly. The test suite covers its SimDevice
round trip; its Phoenix 6 example is untested. `shims/java/WsCanShim.java` is
the same design in Java, and is untested ([#320](https://github.com/Altainia/scrimmage/issues/320)).

### Several CAN buses

SystemCore has five CAN buses of its own, so the same kind and ID can be on more than one (four swerve modules with IDs
1 and 2 each, say). Write the bus after the ID: `ids = { drive = "TalonFX:1@CAN_S1" }`, `ctre = "TalonFX:1@CAN_S1"`,
`rev = "SparkMax:2@CAN_S3"`, `studica = "NavX3:7@CAN_S1"`. `not_modeled` entries and a `[[sensor]]`'s CANrange take it
too. In the Robot tab, a picker beside each CAN ID sets its bus
([Parameters and device IDs](../guide/assembler.md#parameters-and-device-ids)).

- The buses are WPILib 2027's `CANPort` names, `CAN_S0` to `CAN_S4` and `CAN_D0` to `CAN_D19`, in any case. A Phoenix
  device also takes `@default` (Phoenix's default bus, `new CANBus()`) or a CANivore's name (`@canivore`); a REV SPARK
  and a NavX3 take only the port names. A name that looks like a port and isn't one (`@CAN_S5`) is refused, and so is a
  number (`@1`). In simulation Phoenix's default bus is a bus of its own: Scrimmage doesn't assume it is `CAN_S0`.
- An ID without a bus binds that kind and ID on whichever bus your robot code puts it. If the code makes it on two
  buses, Scrimmage won't guess: it warns, naming the buses and the `@` to add, and leaves the binding unbound. If the
  second one appears after the first was bound, it keeps the first and warns. These are warnings, not errors. With
  Phoenix 6 (which runs in real time), which of the two happens depends on timing, so name the bus to be sure.
- The same kind and ID bound with and without a bus counts as one device twice, which is an error.
- A motor, encoder or gyro ID with the wrong bus gets a warning naming the bus your code used. On a robot that uses one
  bus, the other messages and the device table don't mention buses unless your config names one.
- A RobotPy config that names a SPARK's bus needs scrimmage-lockstep 0.11.0 or later ([RobotPy](../guide/rev.md#robotpy)).
  A Java robot needs Scrimmage's Java helper built by this Scrimmage: after an update the Robot code panel says it is out
  of date and offers **Build it (about 10 s)**.
- **Phoenix 6's `SwerveDrivetrain` takes one bus for all four modules** (`SwerveDrivetrainConstants`, 27.0.0-beta-1).
  One bus per module needs per-module buses from CTRE, or your team's own swerve code; Scrimmage doesn't work around it.
- **Pneumatics hubs are told apart by module number only**, because WPILib's simulation doesn't say which bus a PH or
  PCM is on ([#295](https://github.com/Altainia/scrimmage/issues/295)). A LaserCAN takes no bus: Grapple has no WPILib
  2027 release ([#291](https://github.com/Altainia/scrimmage/issues/291)).

## How Scrimmage runs the robot

Five more tables tell Scrimmage how to run the robot. All are optional, and the Robot code panel writes
`[robot_program]` for you. This example's values come from `configs/kitbot.toml`, plus optional keys with their
defaults (`start_timeout` 30, `nt_port` 5810, `[session] step_timeout` 10):

```toml
[robot_program]                  # how the Drive tab, `serve --launch`, scenarios and agents start the robot
command = ["{python}", "-m", "robotpy", "sim", "--nogui", "--ws-client", "--scrimmage-lockstep"]
cwd = "../examples/robotpy_kitbot"   # relative to the config file
env = { MY_FLAG = "1" }          # example only: extra environment variables
start_timeout = 30               # seconds to wait for the robot to connect
sim_mode = "phoenix"             # "fast" also sets SCRIMMAGE_MODE=fast in the robot's environment
not_modeled = ["SimMotor:intake", "elevator.encoder"]   # example only: left out on purpose (below)

[telemetry]
odometry = "/Telemetry/Field/Robot"   # NT topic with the robot's own pose estimate
nt_port = 5810                   # the robot's NetworkTables server port
nt = true                        # false: the robot program serves no NetworkTables (no NT client, no 5 s wait for one)

[session]
step_timeout = 10                # seconds the robot may take to finish one lockstep step before it is declared stuck

[match]                          # what scenarios, the Drive tab and agents send as the Driver Station (docs/guide/match.md)
station = "blue1"                # red1-red3 or blue1-blue3
timer = false                    # true: count the match time down; fms, auto_seconds and teleop_seconds can go here too

[driver_station]
real = false                     # true: the FRC Driver Station app drives the robot (docs/guide/driver-station.md)
```

- `"{python}"` in `command` is replaced by the Python running Scrimmage. For a Java robot the command is Gradle's: see
  [Java robots set up by hand](../command-line/java.md#a-config-for-your-own-robot).
- `sim_mode` (and `--sim-mode` on `serve` and `run`, which overrides it) only sets the robot's environment variable; it
  never changes the bindings. Fast mode needs robot code that checks `Scrimmage.fastMode()`, and a config that binds
  the fast-mode devices (`scrimmage = "<name>"`) expects such code.
- `[match]` and `[driver_station]` are explained in [Match data](../guide/match.md) and
  [the FRC Driver Station app](../guide/driver-station.md).

**`not_modeled`** lists what the config leaves out on purpose, so the warnings and report notes about it don't bury the
ones that matter.

- Devices the robot code makes for a mechanism the config doesn't model (`"SimMotor:<name>"`, `"SimEncoder:<name>"`,
  `"SimGyro:<name>"`, `"TalonFX:<id>"`, `"CANcoder:<id>"`, `"Pigeon2:<id>"`, `"SparkMax:<id>"`, `"SparkFlex:<id>"`,
  `"NavX3:<id>"`, `"NavX3:USB1"`) get no "nothing in the config binds it" warning or note.
- A part's slot left unbound (`"<part>.<slot>"`, say an encoder slot when the robot reads the motor's own sensor) gets
  no "has no device ID" warning.
- Everything not listed is still reported. An entry that leaves nothing out (a part or slot the robot doesn't have, a
  slot that has a device ID, a device the config binds) is a warning itself.

`configs/fastmode.toml` uses it for the shooter its robot code always builds.

**Team folders.** `{cad}` and `{code}` in a path (a `cwd`, a part `path`, a `[range] file`, a scenario's `config`) mean
the team's CAD folder and robot-code folder. Each computer sets them once: **Settings**, then **Where the CAD and code
folders are…**. The same file then works on every computer. (`SCRIMMAGE_CAD` and `SCRIMMAGE_CODE` set them from the
environment and win over the app.) See [the Robot code panel](../guide/assembler.md#the-robot-code-panel).

**Ground truth on NetworkTables.** Scrimmage publishes the robot's true pose to NetworkTables as
`/MuJoCo/GroundTruthPose` (a `Pose2d` struct). In AdvantageScope's 3D field you can show it next to your odometry pose
to watch them drift apart.

## A hand-written MJCF model

If the parts can't build your robot, write MuJoCo XML yourself and point the config at it with
`[model] mjcf = "my_robot.xml"` (relative to the config). `[[part]]` entries can't be mixed with it, and the Robot tab
opens such a config read-only.

- Bind devices by hand with `[[motor]]`, `[[encoder]]`, `[[gyro]]`, `[[analog]]` and `[[digital]]` entries that name
  the model's joints and bodies (`joint = "arm"`, `body = "chassis"`); [Bindings](#bindings) lists the keys.
- `[robot] body` is the robot's main body (default `chassis`).
- Include the `carpet` and `obstacle` geoms if scenarios refer to them.

`tests/models/kitbot.xml` is a complete working model; the tests use it for exactly this. For Onshape assemblies,
[onshape-to-robot](https://github.com/Rhoban/onshape-to-robot) produces MJCF directly.
