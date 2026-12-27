# Several CAN buses: design

Date: 2026-12-27. Owner's request; approach A chosen by the owner.

## Why

SystemCore has five CAN buses of its own (`CANPort.CAN_S0` to `CAN_S4` in WPILib 2027). The owner's team will put one
swerve module on each, so each module's chatty encoders stay off the other buses. Then every module can use the same
IDs (1 and 2 on each bus, for example). Scrimmage today matches a CAN device by its kind and ID whatever the bus, so
those IDs collide, and the README tells teams to keep IDs unique across buses.

Success: a robot whose four modules are each on their own bus, with the same IDs on each, binds every device to the
right part in Scrimmage, in a session and in the Robot tab, with Phoenix 6 and with REV SPARKs.

## Goals

- A device ID in a robot config can name its bus. The same kind and ID on two buses are two devices.
- An ID without a bus keeps working as it does today: it binds that kind and ID on whichever bus the robot code put it.
- When an ID without a bus is ambiguous (the robot code made that kind and ID on two buses), Scrimmage refuses to guess:
  it says which buses have it and how to name one.
- The Robot tab can set the bus of each CAN ID. Its checks and its ID picker treat each bus as its own ID space.
- Covered devices: Talon FX, CANcoder, Pigeon 2, CANrange (Phoenix 6), SPARK MAX and SPARK Flex (REV), and the
  SPARK's absolute encoder.
- `docs/future-work.md` (new, linked from the README's "Limits of this prototype") lists: CAN bus contention (bus load
  and latency), CAN bus faults (a bus unplugged or failing mid-match), and electrical faults (a breaker tripping, a
  loose power wire, brownout enforced).

## Non-goals

- Bus load, latency or contention: future work.
- Faults of any kind: future work. Scrimmage has no fault injection today.
- Pneumatics hubs on several buses. WPILib 2027's HAL takes a bus when a PH or PCM is made, but its simulation data
  (the `HALSIM_*REVPH*` and `CTREPCM` callbacks, and the `CTREPCM`/`Solenoid` types the WebSocket extension sends)
  is keyed by module number only. The same module number on two buses collides in WPILib itself. Documented as a
  limit, not built.
- LaserCAN on several buses: Grapple has no 2027 release yet, and today's stand-in has only an ID constructor. It
  follows when Grapple ships 2027; a line in future-work.md says so.
- Phoenix 6's `SwerveDrivetrain` takes one bus for all its modules (`SwerveDrivetrainConstants.network`, 27.0.0-beta-1,
  checked in the Python package). One module per bus needs per-module buses from CTRE, or the team's own swerve code.
  Scrimmage doesn't work around this; the docs say so.

## Anti-goals

- Existing configs must not change meaning or start failing. A config that binds `TalonFX:1` today binds the same
  device tomorrow, unless the robot code makes Talon FX 1 on two buses (which today silently binds one of them).
- No guessing between buses. An ambiguous binding is an error with a fix, never a silent pick.

## Approaches

- **A. The bus in each ID (chosen by the owner).** `"TalonFX:1@CAN_S1"` in part `ids` short forms, `ctre =
  "TalonFX:1@CAN_S1"` and `rev = "SparkMax:2@CAN_S3"` in bindings, and the same in `not_modeled`. It works however
  parts are split, and it reads like the `CANPort.CAN_S1` written in robot code.
- B. One bus per part (`can_bus = "CAN_S1"` on a `[[part]]`). Less typing, but one swerve drive part holds all four
  modules, so it can't put each module on its own bus. Rejected.

## The design

### Writing the bus

- Form: `<Kind>:<id>@<bus>`. For every kind, `<bus>` can be a WPILib 2027 `CANPort` name: `CAN_S0` to `CAN_S4`, and
  `CAN_D0` to `CAN_D19`. Case is ignored (`@can_s1` is read as `CAN_S1`); Scrimmage writes it upper case.
- Phoenix kinds (Talon FX, CANcoder, Pigeon 2, CANrange) also take any other bus name, as written in `new
  CANBus("canivore")`: a CANivore (`@canivore`), compared ignoring case. `@default` names Phoenix's default bus
  (`new CANBus()`). REV kinds take only `CANPort` names, as REVLib does. My call, from the builder check: a CANivore
  is a bus a SystemCore team may well use beside the five, and Phoenix already names it on the wire.
- Spaces around `@` are allowed when reading, as around `:` today.
- The bus is optional everywhere an ID is written: `ids` short forms and their table forms (a `bus` key beside the
  id, for the table form `{ ctre = ..., ... }`, if the table form carries ids today: builder checks), `ctre =`,
  `rev =`, `[robot_program] not_modeled`, `match_devices`, and the CANrange in `[[sensor]]`.
- A wrong bus is a load error: for a REV kind it names the allowed ports; a Phoenix kind accepts any name made of
  letters, digits, `_` and `-` (a CANivore's name).
- My call: no numeric form (`@1`). The port name is what the robot code says, and a bare number is ambiguous between
  the S and D ports.

### Matching

- Internally a CAN device key becomes (kind, bus, id). The bus is a lower-case string (`can_s1`, `canivore`, `""` for
  Phoenix's default bus), or `None` in a binding meaning "not said".
- Phoenix 6 2027 names carry the bus exactly as the robot code gave it (checked in RobotPy 2027.1.0b1, phoenix6
  27.0.0b1, by making devices and listing the SimDevices): `CANBus()` gives `Talon FX (v6)[][1]`,
  `CANBus(CANPort.CAN_S1)` gives `[can_s1]`, `CANBus("CAN_S2")` gives `[CAN_S2]`, `CANBus("canivore")` gives
  `[canivore]`, `CANBus(CANPort.CAN_D0)` gives `[can_d0]`. Scrimmage lower-cases the name, so `CAN_S2` and `can_s2`
  are one bus. In 2027 every Phoenix device constructor takes a bus, so a Phoenix device always says its bus.
- Phoenix's default bus (`[]`) is its own bus in simulation. My call: Scrimmage doesn't assume it is `CAN_S0` (not
  verifiable without hardware); it is named `@default`, and messages call it "the default bus (CANBus())".
- REVLib's own SPARK name carries the bus as `[0,3]`: WPILib's `CANPort` value, then the id. `CANPort` values are
  `CAN_S0`..`CAN_S4` = 0..4 and `CAN_D0`..`CAN_D19` = 5..24 (checked in RobotPy 2027.1.0b1); Scrimmage turns the
  number into the port name (`can_s0`). The builder confirms REVLib's number is the `CANPort` value.
- Scrimmage's REV helper SimDevice gains the bus: `ScrimmageREV:SparkMax[<bus>,<id>]`, mirroring REVLib's own name.
  The Java agent reads it with `getCanPort()` and the RobotPy helper with `get_can_port()`; both exist in REVLib
  2027.0.0-beta-1. The bridge still reads the old `ScrimmageREV:SparkMax[<id>]` as "bus not said", so a stale agent
  build keeps working on one bus; a fresh build is needed for several buses. My call: the Java agent version is
  bumped, and the existing "agent out of date" path names it. (Corrected during the build: a stale Java agent doesn't
  keep working, as the session refuses an agent jar of another version and asks for `scrimmage java build`; the
  old-name reading still covers a stale RobotPy helper.)
- SPARK followers find their leader by (the follower's bus, leader id), in both helpers. A follower and its leader
  are on one bus (CAN following happens on the wire), so the follower's own bus is the right one.
- A binding with a bus matches only that bus. A binding without one matches the kind and ID on any bus.
- If, when a binding without a bus first binds, the robot code has made that kind and ID on more than one bus, it is
  left unbound and the session warns, naming the buses and the fix (`add @CAN_S1 or @CAN_S2 to TalonFX:1 in part
  fl_module`).
- If a second copy appears after the binding has bound (devices arrive over time), the binding keeps the device it has,
  and the session warns the same way, saying which one it kept. My call, from the builder check: dropping a motor
  mid-run would make a moving mechanism go limp, which is worse than a warning.
- Both are warnings, on the channel the "nothing in the config binds it" warnings use, not errors: the session keeps
  running and existing scenarios don't start failing (the anti-goal). Today that case silently binds one device; now
  it says so.
- Writes back to Phoenix devices go to the wire name the robot gave (as `HalState._wire` does today), now kept per
  bus, so two Talon FX 1s get their own writes.
- The "nothing binds it" and "made but not bound" warnings, the device check, and inspection name the bus when the
  robot uses more than one bus, and leave it out otherwise, so single-bus robots read exactly as today.

### Checks and the editor

- Duplicate checks (`world._reject_duplicate_devices`, the sensor duplicate check) key on (kind, bus, id). Two IDs
  without a bus, or one with and one without, of the same kind and ID, still collide (they may be the same device).
- The free-ID picker (`free_motor_ids`) counts IDs per bus. My call: new motors go on the bus the robot's other CAN
  motors use most, and IDs without a bus count as one more bus of their own ("not said").
- Robot tab: beside each CAN ID box, a bus picker: "Any bus" (the default, writes no `@`), `CAN_S0` to `CAN_S4`, the
  D ports under a "more" group, and for Phoenix kinds "Default bus" and "Other…" (a typed name, for a CANivore). My
  call: the picker shows only for CAN kinds, and "Any bus" is first so a new robot reads as today.
- Match devices (the Robot tab's "match the IDs your code makes") fills in the bus when the robot code uses more
  than one bus, and leaves it out otherwise.

### Docs

- README "Things your robot code should know": the "CAN IDs must be unique across buses" bullet becomes how to name
  a bus, with the Phoenix swerve one-bus note and the pneumatics limit.
- docs/parts.md "Device IDs", docs/rev.md, docs/sensors.md: the `@<port>` form.
- docs/future-work.md (new): contention, CAN bus faults, electrical faults, LaserCAN buses, pneumatics buses.

## Left to the builder

- Exact file split, names, and test layout, following the codebase.
- Whether `examples/` gets a several-bus robot. My call: a scenario in the test suite with RobotPy MAXSwerve modules
  on four buses, since REV's template already takes a `CANPort` per SPARK; a Phoenix several-bus test uses plain
  TalonFX/CANcoder objects (not `SwerveDrivetrain`).
- Translations: new messages through `i18n.t`, en-GB entries where a spelling differs, typed forms in placeholders.
