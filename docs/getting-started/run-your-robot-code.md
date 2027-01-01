# Run your robot code in the sim

For programmers who want their team's real robot code (Java or Python) to drive a simulated robot, with motors,
wheels, friction and a sagging battery, before the real robot exists.

[← All guides](README.md) · Needs: [the install](install.md) with robot code (the Windows installer's **Robot code**
part, or the robot-code line of the source install's step 3); for Java, WPILib 2027 too

Your robot code doesn't change. Scrimmage pretends to be the robot's hardware: it reads your motor commands and
sends back encoder counts, gyro angles and battery voltage from the physics.

Scrimmage runs WPILib 2027 robot code (Java 25, GradleRIO 2027). A WPILib 2026 Java project is refused with a message
that says so, naming its vendor libraries that are for 2026 too: update it to WPILib 2027 first, and each vendor
library to its 2027 release.

## 1. Run an example first

Before your own code, make sure an example runs on your computer.

1. Open Scrimmage (on Windows, **Scrimmage** in the Start menu; from the source code, `scrimmage edit` as in
   [the install](install.md#4-start-scrimmage-and-check-that-it-works)).
2. Press **Open ▾** at the top right, then **Browse…**. Go into `scenarios` and open `java_kitbot_auto.toml` (Java)
   or `kitbot_auto.toml` (Python). The page opens on the **Scenario** tab: a short script that runs the example
   robot's autonomous routine.
3. **Java teams, the first time:** click the **Robot** tab, then **Robot code** above the 3D view. Under **Ready to
   start?**, press **Build it** (Scrimmage's Java helper, about 10 s) and then **Build now** (the robot project; the
   first build downloads libraries for a few minutes). Then go back to the **Scenario** tab. (On Windows,
   **Build Scrimmage's Java support** in the Start menu also builds the helper.)
4. Press **▶ Run** on the right. A Python robot takes a few seconds, the Java one about 10 s. The run ends
   **Passed**, with each check and its message, such as
   `pose within 0.67 ft and 1.6° of target (x=14.288 ft, y=-2.672 ft, heading=-91.6°)`, and a picture of the path
   the robot drove from above.

The other example robots that run on WPILib 2027 are in the `configs` folder: `elevator_arm.toml`,
`range_practice.toml`, the REV MAXSwerve robots (`maxswerve.toml`, Java, and `maxswerve_py.toml`, RobotPy), the
Phoenix 6 swerve (`swerve.toml`) and `examples/robotpy_hubshift/hubshift.toml`. The `configs/fastmode*.toml` robots
need PathPlanner, which has no WPILib 2027 release ([#290](https://github.com/Altainia/scrimmage/issues/290)).

## 2. Drive it yourself

Open `configs/java_kitbot.toml` (or `configs/kitbot.toml`) with **Open ▾** › **Browse…**. Click the **Drive** tab,
then **Start**. Pick **Teleop**, press **Enter** to enable, and drive with the keyboard (WASD and IJKL act as an Xbox
controller's two sticks) or a plugged-in gamepad. **Space** disables. You can drag the robot around, pause, and record
a drive. [The Drive tab guide](../guide/drive.md) has every control.

## 3. Your own robot

You need a robot file (a "robot config"): a text file that says what the robot is made of (a chassis, swerve modules,
an arm...) and which CAN ID each part has. Where it lives depends on your team:

- **Your team uses team folders** (the usual way when CAD and programming share files): robot files live in the
  team's **CAD folder**, and robot projects in its **code folder**. Set both once on each computer
  ([team folders](install.md#team-folders-optional)). The robot file then says "the code folder" instead of this
  laptop's path, so it works on every computer.
- **On your own**: keep it in a `sim` folder inside your robot project, so it's saved with your code.

**Make one from a template.** Press **Open ▾**, then **New robot…**. Under **Start from**, pick **Swerve drive (four
modules)** (CTRE: SDS MK4i, Krakens), **Swerve drive with REV motors** (REV MAXSwerve) or **Tank drive (two sides)**.

Say where to keep it. The form shows the **Folder** it will be made in: press **Change…** and click through to your
robot project (or your team's CAD folder), then press **Use the folder shown**. In **File name**, type `sim/robot`
to make `robot.toml` in a `sim` folder of your project (the folder is made if it isn't there), or just `robot` to put
it in the folder shown. Press **Create**. The Robot tab opens on the new robot in 3D.

**Point it at your code.** On the page, click **Robot code** above the 3D view (the switch beside **3D view**).
It has three numbered parts (a picture is in [the assembler guide](../guide/assembler.md#the-robot-code-panel)):

1. **Your robot code.** Click **Browse…** (it reads **Change…** once a folder is set), click through to your robot project's folder (the one with `build.gradle`
   for Java, or `robot.py` for Python) and press **Use this folder**. It answers in plain words, such as
   `Java (GradleRIO) · Phoenix 6`. A folder that isn't a robot project is refused and nothing is written.
2. **Ready to start?** A checklist. A tick means ready, a warning means something is missing, and an "i" is good to know.
   A missing item has a button that fixes it: **Build it** (Scrimmage's Java helper), **Build now** (your project,
   the first time takes a few minutes) or **Install it** (the lockstep add-on). The CTRE real-time note is the same
   one as in "Things that surprise people" below.
3. **Where it starts.** There is no default, so you choose: press **Pick on the field**, choose **2026 field (REBUILT)** or
   **Plain field (red / blue)**, then click where the robot starts and hold the button down and drag to turn it. A 2026 field
   also has named starts to click, and a **No balls on the floor** switch (the field is quicker without 360 balls).
   **Exact position** has the numbers. **Cancel** takes back what you changed in the picker.

Then press **Start and check devices** (or **Drive**). Both ask for a start first if you haven't picked one. A Java
project that hasn't been built on this computer yet (or whose last build failed) doesn't start: the panel says so,
with **Build now** beside it (a scenario's **Run** says the same, with **Go to Robot code**). While the robot runs, **Stop the robot** stops it (it has to stop before you open
another file or run a scenario).

**Do the devices match?** After a few seconds a table appears: one row per motor, encoder or gyro in the model, with
**Model part**, **Model expects**, **Your code made** and a status: matches, nothing with this ID, not in the model, or
another type. Only Phoenix 6 (Talon FX, CANcoder, Pigeon 2), REV SPARK and Studica NavX3 devices are matched. PWM
motors, DIO and analog encoders and sensors show **Not checked yet** (the kitbot's motors are PWM, for example), so
check their ports in your code by hand ([#209](https://github.com/Altainia/scrimmage/issues/209)). Wrong CAN IDs are the first thing
a team gets wrong, so look here. On a row that has no match, a
**Use TalonFX 13**-style button picks the device your code made instead. Press **Apply the matches and restart** (it reads **Apply the matches** while the robot isn't running) to
write them all to the robot file (one **Undo** takes them back). The **Drive** tab also says how many devices don't
match.

**Brake or coast, and invert.** Scrimmage doesn't read those from your code
([#208](https://github.com/Altainia/scrimmage/issues/208)). Select a part: each motor in the inspector has **When
stopped** (Default, Brake or Coast) and **Invert (turn the other way)**. Set them the way your code does.

**Battery.** At the foot of the Robot code panel, **More settings** has the battery's voltage and resistance.

**Match your CAN IDs and parts.** Select each part in the **Robot** list on the right. The inspector shows its
**Device IDs** (for a CTRE swerve made with Tuner X, the numbers are in `TunerConstants.java`) and its settings, such as
the modules' gear ratio. If your robot has an arm, an elevator or a shooter, add it from the **Parts library** on the
left with **Add**. More in [the assembler guide](../guide/assembler.md).

The panel writes a `[robot_program]` section in the robot file. To write it by hand instead, see
[Java robots set up by hand](../command-line/java.md).

**Drive it.** Press **Drive** on the Robot code panel, or open the **Drive** tab as in step 2.

To check your robot automatically every time the code changes, go on to
[Test your robot code](test-your-robot-code.md).

## Things that surprise people

- **"Phoenix 6 simulation runs on the wall clock, so this robot runs in real time."** Normal for CTRE robots. CTRE's
  simulation only runs in real time, so a 15 s auto takes 15 s. REV and Python robots run faster than real time. If
  your CTRE team wants faster, exactly repeatable runs (for example in CI), read [fast mode](../command-line/fast-mode.md).
- **"As expected, the scrimmage agent ignored the robot code's own simulation (1187 sim writes:
  SwerveDrivetrain.updateSimState ...)".** Also normal. Code made by Tuner X has its own small simulation that would fight Scrimmage's physics, so Scrimmage
  turns it off while the robot runs. Nothing in your files changes.
- **The robot drives but odometry is off by a few centimeters.** That's real: wheels slip and scrub. Scrimmage
  shows the difference between where the robot thinks it is and where it really is.

## If something goes wrong

- **"the robot program didn't connect within 180 s"** on a Java robot: the first Gradle build can take minutes.
  Press **Build now** in the Robot code panel, then try again.
- **A motor doesn't move, or a check fails for no clear reason**: a CAN ID or device type in the robot file
  probably doesn't match your code. The device table on the Robot code panel shows which, and a scenario's report
  lists it as a note, with the devices your code did create.
- **"... runs alone ...: wait for it to finish first"**: a simulation that must run by itself (one the FRC Driver
  Station app drives, or a robot with Phoenix 6 devices) and another one can't run together. Wait for the other, or
  stop it: **Stop the robot** on its page, or close the agent session or terminal that started it. Other simulations
  run side by side ([Several simulations at once](../guide/drive.md#several-simulations-at-once)).
- **"port 3300 is in use"**: another attached session (one whose robot program you start yourself) is still running.
- **The robot program crashed**: the error is in the run's `robot.log`, or shown in the Drive tab. Fix the code and
  run again.
- **Windows** (x64): runs are faster than real time and repeat, as on Linux. On Windows on ARM and on macOS, runs
  are real time only ([#206](https://github.com/Altainia/scrimmage/issues/206)), and macOS is untested
  ([#312](https://github.com/Altainia/scrimmage/issues/312)).
- More: [Java robots set up by hand](../command-line/java.md),
  [REV robots](../guide/rev.md) and [troubleshooting](../command-line/sessions.md#troubleshooting).
