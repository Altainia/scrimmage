"""The sim-write guard agent: against stand-in vendor classes, and against the real Phoenix 6 jar (via
tests/java_probe, which waits for Phoenix 6's 2027 release)."""

import os
import re
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest

from fs_helpers import gradlew, kill_tree

from scrimmage import java_tools
from scrimmage.robot_process import kill_by_token

PROBE = Path(__file__).resolve().parent / "java_probe"
KITBOT = Path(__file__).resolve().parent.parent / "examples" / "java_kitbot"
pytestmark = pytest.mark.java


def probe_env(mode: str = "read") -> dict:
    return dict(os.environ, JAVA_HOME=str(java_tools.find_jdk()), PROBE_MODE=mode)


def run_probe(tmp_path: Path, mode: str, agent: bool, extra_jvm: str = "", ceiling: float = 120.0) -> str:
    """Run the probe with plain ./gradlew (no scrimmage); return its output once it has printed enough."""
    init = tmp_path / "agent-only.init.gradle"
    agent_arg = f't.jvmArgs("-javaagent:{java_tools.agent_jar_path().as_posix()}")' if agent else ""
    extra_arg = f't.jvmArgs("{extra_jvm}")' if extra_jvm else ""
    init.write_text(
        "allprojects { p -> p.plugins.withId('org.wpilib.GradleRIO') { p.afterEvaluate {\n"
        "  p.extensions.getByName('wpi').sim.halExtensions.all { it.defaultEnabled.set(false) }\n"
        "  p.tasks.matching { it.name in ['run'] }.configureEach { t ->\n"
        f"    {agent_arg}\n"
        f"    {extra_arg}\n"
        "  } } } }\n")
    token = uuid.uuid4().hex
    env = dict(probe_env(mode), SCRIMMAGE_RUN_TOKEN=token)
    p = subprocess.Popen([gradlew(PROBE), "-I", str(init), "run"], cwd=PROBE, env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    lines: list[str] = []
    threading.Thread(target=lambda: lines.extend(iter(p.stdout.readline, "")), daemon=True).start()

    def enough() -> bool:
        text = "".join(lines)
        if text.count("probe pos=") < 4:
            return False
        return not (agent and mode == "write" and not extra_jvm) or "robot-side sim writes" in text

    try:
        deadline = time.monotonic() + ceiling
        while time.monotonic() < deadline and not enough() and p.poll() is None:
            time.sleep(0.2)
    finally:
        try:
            kill_tree(p.pid)
        except OSError:
            pass
        kill_by_token(token)
    time.sleep(0.2)
    return "".join(lines)


@pytest.fixture(scope="module", autouse=True)
def built_agent():
    java_tools.build_agent()


@pytest.fixture(scope="module")
def warm_gradle(built_agent):
    """Download the probe's dependencies and compile it once, so the timed runs below don't race a cold Gradle
    cache."""
    r = subprocess.run([gradlew(PROBE), "build"], cwd=PROBE, env=probe_env(), capture_output=True, text=True,
                       timeout=900)
    assert r.returncode == 0, "gradlew build failed:\n" + (r.stdout + r.stderr)[-3000:]


def last_probe(out: str) -> dict:
    m = re.findall(r"probe pos=([-\d.]+) inv=([-\d.]+) cc=([-\d.]+) yaw=([-\d.]+)", out)
    assert m, out[-3000:]
    return dict(zip(["pos", "inv", "cc", "yaw"], map(float, m[-1])))


@pytest.mark.nt_any_address   # no agent: the probe serves NetworkTables on every address
@pytest.mark.usefixtures("warm_gradle")
def test_without_agent_robot_side_writes_take_effect(tmp_path):
    p = last_probe(run_probe(tmp_path, "write", agent=False))
    assert p["pos"] == pytest.approx(5.0) and p["yaw"] == pytest.approx(33.0)


@pytest.mark.usefixtures("warm_gradle")
def test_agent_blocks_robot_side_writes_and_reports_them(tmp_path):
    out = run_probe(tmp_path, "write", agent=True)
    p = last_probe(out)
    assert p["pos"] == pytest.approx(0.0) and p["yaw"] == pytest.approx(0.0)
    assert re.search(r"scrimmage agent: ignored \d+ robot-side sim writes \(.*?TalonFXSimState\.setRawRotorPosition "
                     r"from frc\.robot\.Robot\.robotPeriodic", out), out[-3000:]
    assert "Limit" not in "".join(re.findall(r"scrimmage agent: ignored.*", out))  # limit setters aren't blocked


@pytest.mark.usefixtures("warm_gradle")
def test_agent_can_be_disabled(tmp_path):
    p = last_probe(run_probe(tmp_path, "write", agent=True, extra_jvm="-Dscrimmage.agent.disable=true"))
    assert p["pos"] == pytest.approx(5.0)


def gradle_init_output(tmp_path: Path, cache: Path, **env_extra) -> str:
    """`gradlew help` in the Java kitbot through the init script, with the agent looked for in `cache`."""
    env = {k: v for k, v in os.environ.items() if k not in ("SCRIMMAGE_AGENT_JAR", "SCRIMMAGE_CACHE")}
    env.update(JAVA_HOME=str(java_tools.find_jdk()), SCRIMMAGE_CACHE=str(cache), **env_extra)
    r = subprocess.run([gradlew(KITBOT), "-I", str(java_tools.init_script_path()), "help"], cwd=KITBOT, env=env,
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    return r.stdout + r.stderr


def test_init_script_warns_without_an_agent_jar_and_finds_it_in_the_cache(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    out = gradle_init_output(tmp_path, empty)
    assert "scrimmage: WARNING" in out and "scrimmage java build" in out
    full = tmp_path / "full"
    full.mkdir()
    (full / "scrimmage-agent.jar").write_bytes(java_tools.agent_jar_path().read_bytes())
    assert "scrimmage: WARNING" not in gradle_init_output(tmp_path, full)



# Run before the scrimmage init script's own taskGraph hook (registered first, at the top level): make the `run`
# task's exec action unfindable by name, as a future Gradle or GradleRIO might. "doLast": a stand-in exec where the
# exec was, then a doLast after it; "empty": no actions at all. Then print the actions once scrimmage has added its.
FALLBACK_INIT = """def mode = System.getenv("FALLBACK_MODE")
gradle.taskGraph.whenReady { g -> g.allTasks.findAll { it.name == "run" }.each { t ->
  if (mode == "empty") { t.actions.clear(); return }
  int i = t.actions.findIndexOf { it.displayName == "Execute exec" }
  t.actions.remove(i)
  t.doLast("stand-in exec") {}
  t.actions.add(i, t.actions.remove(t.actions.size() - 1))
  t.doLast("after exec") {}
} }
allprojects { p -> p.plugins.withId("org.wpilib.GradleRIO") { p.afterEvaluate {
  p.gradle.taskGraph.whenReady { g -> g.allTasks.findAll { it.project == p && it.name == "run" }.each { t ->
    println "ACTIONS " + t.actions.collect { it.displayName }.join("|") } } } } }
"""


@pytest.mark.parametrize("mode", ["doLast", "empty"])
def test_init_script_without_the_exec_action_puts_lockstep_before_it_and_never_throws(tmp_path, mode):
    init = tmp_path / "fallback.init.gradle"
    init.write_text(FALLBACK_INIT)
    env = {k: v for k, v in os.environ.items() if k not in ("SCRIMMAGE_AGENT_JAR",)}
    env.update(JAVA_HOME=str(java_tools.find_jdk()), SCRIMMAGE_LOCKSTEP_SO=str(tmp_path / "lockstep.so"),
               FALLBACK_MODE=mode)
    r = subprocess.run([gradlew(KITBOT), "-I", str(java_tools.init_script_path()), "-I", str(init), "run",
                        "--dry-run"], cwd=KITBOT, env=env, capture_output=True, text=True, timeout=600)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out[-3000:]
    assert "couldn't find the simulation's exec action" in out
    actions = re.search(r"^ACTIONS (.*)$", out, re.M).group(1).split("|")
    if mode == "empty":
        assert actions == ["Execute unnamed action"]   # scrimmage's alone
    else:
        assert actions[-3:] == ["Execute unnamed action", "Execute stand-in exec", "Execute after exec"], actions


# Stand-in WPILib units, shaped as 2027's: a unit's of(magnitude) gives a Measure, whose in(unit) reads it back.
FAKE_UNITS = {
    "org/wpilib/units/Unit.java": "package org.wpilib.units;\npublic class Unit {}",
    "org/wpilib/units/Measure.java": """package org.wpilib.units;
public interface Measure { double magnitude(); default double in(Unit u) { return magnitude(); } }""",
    **{f"org/wpilib/units/measure/{m}.java": f"""package org.wpilib.units.measure;
public class {m} implements org.wpilib.units.Measure {{
  final double v;
  public {m}(double v) {{ this.v = v; }}
  public double magnitude() {{ return v; }}
}}""" for m in ("Voltage", "AngularVelocity", "Angle")},
    **{f"org/wpilib/units/{u}Unit.java": f"""package org.wpilib.units;
public class {u}Unit extends Unit {{
  public org.wpilib.units.measure.{m} of(double v) {{ return new org.wpilib.units.measure.{m}(v); }}
}}""" for u, m in (("Voltage", "Voltage"), ("AngularVelocity", "AngularVelocity"), ("Angle", "Angle"))},
    "org/wpilib/units/Units.java": """package org.wpilib.units;
public class Units {
  public static final AngularVelocityUnit RPM = new AngularVelocityUnit();
  public static final AngleUnit Rotations = new AngleUnit();
  public static final VoltageUnit Volts = new VoltageUnit();
}""",
}

FAKE_REV = {
    **FAKE_UNITS,
    "com/revrobotics/spark/SparkBase.java": """package com.revrobotics.spark;
public abstract class SparkBase {
  public SparkBase(int id) {
    if (id < 0) return;               // a second RETURN in the constructor: the hook runs before each
    System.out.println("fake SparkBase " + id);
  }
}""",
    "com/revrobotics/spark/SparkMax.java": """package com.revrobotics.spark;
public class SparkMax extends SparkBase { public SparkMax(int id) { super(id); } }""",
    "com/revrobotics/spark/SparkSim.java": """package com.revrobotics.spark;
import org.wpilib.units.measure.Voltage;
public class SparkSim {
  public static int iterations;
  public Voltage iterate(double velocity, double vbus, double dt) {
    if (vbus == 0) return null;
    iterations++;
    return new Voltage(12.0);
  }
}""",
    "Main.java": """public class Main {
  public static void main(String[] a) throws Exception {
    // before the helper: scrimmage's to drive, so ignored, giving 0 V
    System.out.println("ignored gives " + new com.revrobotics.spark.SparkSim().iterate(100, 12, 0.02).magnitude());
    new com.revrobotics.spark.SparkMax(-1);
    new com.revrobotics.spark.SparkMax(4);
    // REV unavailable: the robot's own sim runs
    System.out.println("own gives " + new com.revrobotics.spark.SparkSim().iterate(100, 12, 0.02).magnitude());
    System.out.println("iterations=" + com.revrobotics.spark.SparkSim.iterations);
    Thread.sleep(500);
  }
}""",
}


def run_fake_rev(tmp_path, files: dict) -> str:
    """Compile stand-in REV/WPILib classes and Main, run Main with the agent; return its output."""
    src = tmp_path / "src"
    for name, text in files.items():
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_text(text)
    jdk = java_tools.find_jdk()
    classes = tmp_path / "classes"
    subprocess.run([str(jdk / "bin" / "javac"), "-d", str(classes), *map(str, src.rglob("*.java"))], check=True)
    r = subprocess.run([str(jdk / "bin" / "java"), f"-javaagent:{java_tools.agent_jar_path()}", "-cp", str(classes),
                        "Main"], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    return out


FAKE_CTRE = {
    "com/ctre/phoenix6/StatusCode.java": "package com.ctre.phoenix6;\npublic enum StatusCode { OK, NotImplemented }",
    # The real setters' result is NotImplemented here, so an OK can only come from the agent.
    "com/ctre/phoenix6/sim/TalonFXSimState.java": """package com.ctre.phoenix6.sim;
import com.ctre.phoenix6.StatusCode;
public final class TalonFXSimState {
  public static double pos;
  public static boolean fwd;
  public StatusCode setRawRotorPosition(double v) { pos = v; return StatusCode.NotImplemented; }
  public StatusCode setForwardLimit(boolean v) { fwd = v; return StatusCode.NotImplemented; }
}""",
    "com/ctre/phoenix6/swerve/SwerveDrivetrain.java": """package com.ctre.phoenix6.swerve;
import com.ctre.phoenix6.sim.TalonFXSimState;
public class SwerveDrivetrain {
  final TalonFXSimState sim = new TalonFXSimState();
  public void updateSimState(double dt, double volts) { sim.setRawRotorPosition(42.0); }
  public void internalWrite() { sim.setRawRotorPosition(7.0); }  // CTRE's own code: never rewritten
}""",
    "Drivetrain.java": """public class Drivetrain extends com.ctre.phoenix6.swerve.SwerveDrivetrain {
  void tick() { super.updateSimState(0.02, 12.0); }
}""",
    "Other.java": """public class Other {
  public void updateSimState(double dt, double volts) { System.out.println("other ran " + dt + " " + volts); }
}""",
    "Throws.java": """public class Throws {
  public void updateSimState(double dt, double volts) { throw new IllegalStateException("boom"); }
}""",
    "Main.java": """import com.ctre.phoenix6.sim.TalonFXSimState;
public class Main {
  public static void main(String[] a) throws Exception {
    TalonFXSimState s = new TalonFXSimState();
    System.out.println("set=" + s.setRawRotorPosition(5.0) + " pos=" + TalonFXSimState.pos);
    s.setForwardLimit(true);
    System.out.println("fwd=" + TalonFXSimState.fwd);
    Drivetrain d = new Drivetrain();
    d.updateSimState(0.02, 12.0);
    Runnable r = () -> d.updateSimState(0.02, 12.0);
    r.run();
    d.tick();
    System.out.println("after swerve pos=" + TalonFXSimState.pos);
    d.internalWrite();
    System.out.println("after internal pos=" + TalonFXSimState.pos);
    new Other().updateSimState(0.5, 11.0);
    try { new Throws().updateSimState(0.02, 12.0); } catch (IllegalStateException e) {
      System.out.println("caught " + e.getMessage());
    }
    Thread.sleep(500);
  }
}""",
}


def test_agent_rewrites_robot_calls_and_leaves_phoenix_classes_alone(tmp_path):
    """Against stand-in Phoenix classes: the robot's calls to *SimState setters are counted no-ops giving OK (limit
    setters run), its calls to a CTRE SwerveDrivetrain's updateSimState (direct, in a lambda, or super.) are skipped,
    another class's updateSimState runs (exceptions and all), and Phoenix's own code, never modified, still writes."""
    out = run_fake_rev(tmp_path, FAKE_CTRE)
    assert "set=OK pos=0.0" in out, out
    assert "fwd=true" in out, out
    assert "after swerve pos=0.0" in out, out
    assert "after internal pos=7.0" in out, out
    assert "other ran 0.5 11.0" in out and "caught boom" in out, out
    m = re.search(r"scrimmage agent: ignored (\d+) robot-side sim writes \((.*)\)", out)
    assert m and m.group(1) == "4", out
    assert "SwerveDrivetrain.updateSimState from Main.main" in m.group(2), out
    assert "TalonFXSimState.setRawRotorPosition from Main.main" in m.group(2), out


def test_agent_hooks_rev_classes(tmp_path):
    """Against stand-in REV classes: the SparkBase constructor hook runs (and, with no REVLib sim classes, the
    helper says REV is unavailable, once), a robot-side SparkSim.iterate is a counted no-op giving 0 V until then, and
    runs once the helper can't (the robot's own physics keeps working)."""
    out = run_fake_rev(tmp_path, FAKE_REV)
    unavailable = re.findall(r"scrimmage agent: REV sim unavailable: (.+)", out)
    assert len(unavailable) == 1 and ("com.revrobotics" in unavailable[0] or "org.wpilib" in unavailable[0]), out
    assert out.index("REV sim unavailable") < out.index("fake SparkBase 4"), out   # hooked at the early return
    assert "ignored gives 0.0" in out and "own gives 12.0" in out, out
    assert "iterations=1" in out, out
    assert re.search(r"scrimmage agent: ignored 1 robot-side sim writes \(SparkSim\.iterate from Main\.main\)",
                     out), out


FULL_REV = {
    **FAKE_REV,
    # WPILib 2027's CANPort: its number in a public int field, as REVLib's own SimDevice name uses it
    "org/wpilib/hardware/bus/CANPort.java": """package org.wpilib.hardware.bus;
public enum CANPort {
  CAN_S0(0), CAN_S1(1), CAN_S2(2), CAN_S3(3), CAN_S4(4), CAN_D0(5);
  public final int value;
  CANPort(int value) { this.value = value; }
}""",
    # getCanPort is SparkLowLevel's in REVLib 2027 (SparkBase's superclass): inherited here as there
    "com/revrobotics/spark/SparkLowLevel.java": """package com.revrobotics.spark;
public abstract class SparkLowLevel {
  final org.wpilib.hardware.bus.CANPort port;
  SparkLowLevel(org.wpilib.hardware.bus.CANPort port) { this.port = port; }
  public org.wpilib.hardware.bus.CANPort getCanPort() { return port; }
}""",
    "com/revrobotics/spark/SparkBase.java": """package com.revrobotics.spark;
public abstract class SparkBase extends SparkLowLevel {
  final int id;
  // no constructor calls another: the agent hooks each one's end, as REVLib's single constructor
  public SparkBase(org.wpilib.hardware.bus.CANPort port, int id) {
    super(port);
    this.id = id;
    System.out.println("fake SparkBase " + id);
  }
  public SparkBase(int id) {
    super(org.wpilib.hardware.bus.CANPort.CAN_S0);
    this.id = id;
    System.out.println("fake SparkBase " + id);
  }
  public int getDeviceId() { return id; }
}""",
    "com/revrobotics/spark/SparkMax.java": """package com.revrobotics.spark;
public class SparkMax extends SparkBase { public Object configAccessor; public SparkMax(int id) { super(id); } }""",
    "com/revrobotics/spark/SparkFlex.java": """package com.revrobotics.spark;
public class SparkFlex extends SparkBase { public Object configAccessor; public SparkFlex(int id) { super(id); } }""",
    "com/revrobotics/spark/config/SparkBaseConfigAccessor.java": """package com.revrobotics.spark.config;
public class SparkBaseConfigAccessor {
  public boolean inverted;
  public boolean getInverted() { return inverted; }
  public int getFollowerModeLeaderId() { return 0; }
  public boolean getFollowerModeInverted() { return false; }
}""",
    "org/wpilib/math/system/DCMotor.java": """package org.wpilib.math.system;
public class DCMotor {
  public final String name;
  DCMotor(String name) { this.name = name; }
  public static DCMotor getNeo(int n) { return new DCMotor("NEO"); }
  public static DCMotor getNeo550(int n) { return new DCMotor("NEO550"); }
  public static DCMotor getNeoVortex(int n) { return new DCMotor("NeoVortex"); }
}""",
    # iterate records what it was handed and gives 6 V, in the SPARK's frame
    "com/revrobotics/spark/SparkSim.java": """package com.revrobotics.spark;
import org.wpilib.units.measure.*;
public class SparkSim {
  public static int iterations;
  public static java.util.List<String> calls = new java.util.ArrayList<>();
  public Voltage iterate(double velocity, double vbus, double dt) { iterations++; return new Voltage(0); }
  public Voltage iterate(AngularVelocity v) { iterations++; calls.add("v=" + v.magnitude()); return new Voltage(6); }
  public Voltage iterate(AngularVelocity v, Angle p) {
    iterations++;
    calls.add("v=" + v.magnitude() + " p=" + p.magnitude());
    return new Voltage(6);
  }
  public Object getAbsoluteEncoderSim() { return new com.revrobotics.sim.SparkAbsoluteEncoderSim(); }
  public Object getForwardLimitSwitchSim() { return new com.revrobotics.sim.SparkLimitSwitchSim(); }
  public Object getReverseLimitSwitchSim() { return new com.revrobotics.sim.SparkLimitSwitchSim(); }
}""",
    "com/revrobotics/sim/SparkMaxSim.java": """package com.revrobotics.sim;
public class SparkMaxSim extends com.revrobotics.spark.SparkSim {
  public static int built;
  public SparkMaxSim(com.revrobotics.spark.SparkMax s, org.wpilib.math.system.DCMotor m) {
    built++;
    System.out.println("built SparkMaxSim " + built + " " + m.name);
  }
}""",
    "com/revrobotics/sim/SparkFlexSim.java": """package com.revrobotics.sim;
public class SparkFlexSim extends com.revrobotics.spark.SparkSim {
  public SparkFlexSim(com.revrobotics.spark.SparkFlex s, org.wpilib.math.system.DCMotor m) {}
}""",
    "com/revrobotics/sim/SparkAbsoluteEncoderSim.java": """package com.revrobotics.sim;
public class SparkAbsoluteEncoderSim {
  public static double position = -1;
  public void setPosition(double v) { position = v; }
  public void setVelocity(double v) {}
}""",
    "com/revrobotics/sim/SparkLimitSwitchSim.java": """package com.revrobotics.sim;
public class SparkLimitSwitchSim { public void setPressed(boolean b) {} }""",
    "com/revrobotics/sim/REVSim.java": """package com.revrobotics.sim;
public final class REVSim {
  public static Boolean autoWrite;
  public static final class Noise { public static Long seed; public void setSeed(long s) { seed = s; } }
  public static void autoWriteRobotControllerVoltage(boolean on) { autoWrite = on; }
  public static Noise noise() { return new Noise(); }
}""",
    "org/wpilib/hardware/hal/SimDevice.java": """package org.wpilib.hardware.hal;
public class SimDevice {
  public enum Direction { INPUT, OUTPUT }
  public static SimDevice create(String name) { return new SimDevice(); }
  public SimDouble createDouble(String n, Direction d, double v) { return new SimDouble(n, v); }
  public SimBoolean createBoolean(String n, Direction d, boolean v) { return new SimBoolean(); }
  public void close() {}
}""",
    # a SimDouble input reads SimDouble.VALUES (by name, else its initial value); set() records into SET
    "org/wpilib/hardware/hal/SimDouble.java": """package org.wpilib.hardware.hal;
public class SimDouble {
  public static final java.util.Map<String, Double> VALUES = new java.util.HashMap<>();
  public static final java.util.Map<String, Double> SET = new java.util.HashMap<>();
  final String name;
  final double initial;
  SimDouble(String name, double initial) { this.name = name; this.initial = initial; }
  public double get() { return VALUES.getOrDefault(name, initial); }
  public void set(double v) { SET.put(name, v); }
}""",
    "org/wpilib/hardware/hal/SimBoolean.java": """package org.wpilib.hardware.hal;
public class SimBoolean { public boolean get() { return false; } }""",
    "org/wpilib/system/RobotController.java": """package org.wpilib.system;
public class RobotController { public static long time; public static long getTime() { return time; } }""",
    "org/wpilib/hardware/hal/HAL.java": """package org.wpilib.hardware.hal;
public class HAL {
  public static Object registerSimPeriodicBeforeCallback(Runnable r) { throw new IllegalStateException("boom"); }
}""",
    "Main.java": """public class Main {
  public static void main(String[] a) throws Exception {
    new com.revrobotics.spark.SparkMax(1);
    new com.revrobotics.spark.SparkMax(2);
    System.out.println("constructed");
    new com.revrobotics.spark.SparkSim().iterate(1, 12, 0.02);
    System.out.println("iterations=" + com.revrobotics.spark.SparkSim.iterations);
  }
}""",
}


def test_a_failure_while_starting_the_rev_helper_is_reported_as_unavailable(tmp_path):
    """Every REV/WPILib member resolves, but registering the robot-loop callback throws: one REV-unavailable line
    giving the cause (so scrimmage reports it), nothing more for later SPARKs, and the robot carries on, its own
    SparkSim.iterate included."""
    out = run_fake_rev(tmp_path, FULL_REV)
    lines = re.findall(r"scrimmage agent: REV.*", out)
    assert lines == ["scrimmage agent: REV sim unavailable: IllegalStateException: boom"], out
    assert "constructed" in out and "fake SparkBase 2" in out
    assert "iterations=1" in out and "ignored" not in out, out    # the robot's own SparkSim physics still runs


# FULL_REV with a working robot loop: HAL keeps the callback for Main to run.
LOOP_REV = {
    **FULL_REV,
    "com/revrobotics/spark/SparkMax.java": """package com.revrobotics.spark;
public class SparkMax extends SparkBase {
  public com.revrobotics.spark.config.SparkBaseConfigAccessor configAccessor =
      new com.revrobotics.spark.config.SparkBaseConfigAccessor();
  public SparkMax(int id) { super(id); }
}""",
    "org/wpilib/hardware/hal/HAL.java": """package org.wpilib.hardware.hal;
public class HAL {
  public static Runnable loop;
  public static Object registerSimPeriodicBeforeCallback(Runnable r) { loop = r; return new Object(); }
}""",
}


def test_rev_helper_seeds_rev_and_drives_a_spark_in_its_own_frame(tmp_path):
    """The helper seeds REV's noise and leaves the robot controller's voltage to scrimmage; an inverted SPARK gets
    the motor's velocity and position negated (REV's firmware works before inversion), and scrimmage gets the
    voltage it applied negated back, on the physical motor; the raw absolute-encoder position goes to REV as is."""
    files = dict(LOOP_REV)
    files["Main.java"] = """import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.SimDouble;
public class Main {
  public static void main(String[] a) throws Exception {
    com.revrobotics.spark.SparkMax m = new com.revrobotics.spark.SparkMax(1);
    m.configAccessor.inverted = true;
    HAL.loop.run();   // no position from scrimmage yet: the velocity alone
    SimDouble.VALUES.put("velocity", 100.0);
    SimDouble.VALUES.put("position", 2.5);
    SimDouble.VALUES.put("absRotations", 3.25);
    HAL.loop.run();
    System.out.println("calls=" + com.revrobotics.spark.SparkSim.calls);
    System.out.println("motorVoltage=" + SimDouble.SET.get("motorVoltage"));
    System.out.println("abs=" + com.revrobotics.sim.SparkAbsoluteEncoderSim.position);
    System.out.println("seed=" + com.revrobotics.sim.REVSim.Noise.seed + " autoWrite=" + com.revrobotics.sim.REVSim.autoWrite);
  }
}"""
    out = run_fake_rev(tmp_path, files)
    assert "REV helper failed" not in out and "unavailable" not in out, out
    assert "calls=[v=-0.0, v=-100.0 p=-2.5]" in out, out
    assert "motorVoltage=-6.0" in out and "abs=0.25" in out, out
    assert "seed=5098 autoWrite=false" in out, out


def test_rev_helper_rebuilds_the_spark_sim_only_when_its_motor_changes(tmp_path):
    """scrimmage's motor code arrives after the helper's first loop (0 = the SPARK's usual motor): a NEO code for a
    SPARK MAX keeps the SparkSim it built (rebuilding it mid-run resets REV's velocity filter); a NEO 550 rebuilds it."""
    files = dict(LOOP_REV)
    files["Main.java"] = """import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.SimDouble;
public class Main {
  public static void main(String[] a) throws Exception {
    new com.revrobotics.spark.SparkMax(1);
    HAL.loop.run();
    SimDouble.VALUES.put("motor", 1.0);
    HAL.loop.run();
    HAL.loop.run();
    System.out.println("after NEO built=" + com.revrobotics.sim.SparkMaxSim.built);
    SimDouble.VALUES.put("motor", 2.0);
    HAL.loop.run();
    HAL.loop.run();
    System.out.println("after NEO550 built=" + com.revrobotics.sim.SparkMaxSim.built);
  }
}"""
    out = run_fake_rev(tmp_path, files)
    assert "REV helper failed" not in out and "unavailable" not in out, out
    assert "built SparkMaxSim 1 NEO" in out and "after NEO built=1" in out, out
    assert "built SparkMaxSim 2 NEO550" in out and "after NEO550 built=2" in out, out


# LOOP_REV with SPARKs on several buses: each SimDevice's values are its own ("<device>.<name>" in SimDouble.VALUES
# and SET), its name is printed when made, a second of one name is null; a SPARK's follower settings are its own.
BUS_REV = {
    **LOOP_REV,
    "com/revrobotics/spark/SparkMax.java": """package com.revrobotics.spark;
public class SparkMax extends SparkBase {
  public com.revrobotics.spark.config.SparkBaseConfigAccessor configAccessor =
      new com.revrobotics.spark.config.SparkBaseConfigAccessor();
  public SparkMax(int id) { super(id); }
  public SparkMax(org.wpilib.hardware.bus.CANPort port, int id) { super(port, id); }
}""",
    "com/revrobotics/spark/config/SparkBaseConfigAccessor.java": """package com.revrobotics.spark.config;
public class SparkBaseConfigAccessor {
  public boolean inverted, followInverted;
  public int leader;
  public boolean getInverted() { return inverted; }
  public int getFollowerModeLeaderId() { return leader; }
  public boolean getFollowerModeInverted() { return followInverted; }
}""",
    "org/wpilib/hardware/hal/SimDevice.java": """package org.wpilib.hardware.hal;
public class SimDevice {
  public enum Direction { INPUT, OUTPUT }
  static final java.util.Set<String> NAMES = new java.util.HashSet<>();
  final String name;
  SimDevice(String name) { this.name = name; }
  public static SimDevice create(String name) {
    System.out.println("created " + name);
    return NAMES.add(name) ? new SimDevice(name) : null;
  }
  public SimDouble createDouble(String n, Direction d, double v) { return new SimDouble(name + "." + n, v); }
  public SimBoolean createBoolean(String n, Direction d, boolean v) { return new SimBoolean(); }
  public void close() {}
}""",
}


def test_rev_helper_names_each_sparks_bus_and_follows_the_leader_on_its_own_bus(tmp_path):
    """Two SPARK MAX 3s on two buses get helpers named for their bus (WPILib's CANPort value, as REVLib names its own
    SimDevice); a follower of 3 on CAN_S2 takes CAN_S2's leader's frame (inverted there), not CAN_S1's."""
    files = dict(BUS_REV)
    files["Main.java"] = """import org.wpilib.hardware.bus.CANPort;
import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.SimDouble;
import com.revrobotics.spark.SparkMax;
public class Main {
  public static void main(String[] a) throws Exception {
    SparkMax one = new SparkMax(CANPort.CAN_S1, 3);
    SparkMax two = new SparkMax(CANPort.CAN_S2, 3);
    two.configAccessor.inverted = true;
    SparkMax follower = new SparkMax(CANPort.CAN_S2, 4);
    follower.configAccessor.leader = 3;
    SparkMax d = new SparkMax(CANPort.CAN_D0, 7);
    HAL.loop.run();
    for (String n : new String[] {"SparkMax[1,3]", "SparkMax[2,3]", "SparkMax[2,4]", "SparkMax[5,7]"}) {
      System.out.println(n + " motorVoltage=" + SimDouble.SET.get("ScrimmageREV:" + n + ".motorVoltage"));
    }
  }
}"""
    out = run_fake_rev(tmp_path, files)
    assert "REV helper failed" not in out and "unavailable" not in out and "follows CAN id" not in out, out
    created = re.findall(r"^created (.+)$", out, re.M)
    assert created == ["ScrimmageREV:SparkMax[1,3]", "ScrimmageREV:SparkMax[2,3]", "ScrimmageREV:SparkMax[2,4]",
                       "ScrimmageREV:SparkMax[5,7]"], out
    assert "SparkMax[1,3] motorVoltage=6.0" in out and "SparkMax[2,3] motorVoltage=-6.0" in out, out
    assert "SparkMax[2,4] motorVoltage=-6.0" in out, out    # CAN_S2's leader (inverted), not CAN_S1's
    assert "SparkMax[5,7] motorVoltage=6.0" in out, out


def test_rev_helper_does_not_follow_a_leader_on_another_bus(tmp_path):
    files = dict(BUS_REV)
    files["Main.java"] = """import org.wpilib.hardware.bus.CANPort;
import org.wpilib.hardware.hal.HAL;
import com.revrobotics.spark.SparkMax;
public class Main {
  public static void main(String[] a) throws Exception {
    new SparkMax(CANPort.CAN_S1, 9);
    new SparkMax(CANPort.CAN_S2, 4).configAccessor.leader = 9;
    HAL.loop.run();
  }
}"""
    out = run_fake_rev(tmp_path, files)
    assert ("scrimmage agent: SPARK MAX 4 follows CAN id 9, but the robot program has no SPARK with that id; its "
            "output stays 0") in out, out


def test_rev_helper_keeps_the_old_name_when_the_spark_cant_say_its_bus(tmp_path):
    """A REVLib without getCanPort (as before 2027): the helper is named "SparkMax[<id>]", as agent version 6 named
    it, and still drives the SPARK."""
    files = dict(BUS_REV)
    files["com/revrobotics/spark/SparkBase.java"] = """package com.revrobotics.spark;
public abstract class SparkBase {
  final int id;
  public SparkBase(int id) { this.id = id; }
  public SparkBase(org.wpilib.hardware.bus.CANPort port, int id) { this.id = id; }
  public int getDeviceId() { return id; }
}"""
    files["Main.java"] = """import org.wpilib.hardware.bus.CANPort;
import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.SimDouble;
public class Main {
  public static void main(String[] a) throws Exception {
    new com.revrobotics.spark.SparkMax(CANPort.CAN_S1, 3);
    HAL.loop.run();
    System.out.println("motorVoltage=" + SimDouble.SET.get("ScrimmageREV:SparkMax[3].motorVoltage"));
  }
}"""
    out = run_fake_rev(tmp_path, files)
    assert "REV helper failed" not in out and "unavailable" not in out, out
    assert re.findall(r"^created (.+)$", out, re.M) == ["ScrimmageREV:SparkMax[3]"], out
    assert "motorVoltage=6.0" in out, out


# Stand-in libgrapplefrc, shaped as 2026.0.0's: LaserCan's setters fail as the real ones do in simulation (a CAN
# request that times out), and getMeasurement() has no frames to give. HAL keeps the callback for Main to run; a
# SimInt input reads SimInt.VALUES["<device>.<name>"], else its initial value; a second SimDevice of one name is null.
FAKE_GRAPPLE = {
    "au/grapplerobotics/ConfigurationFailedException.java": """package au.grapplerobotics;
public class ConfigurationFailedException extends Exception {
  public ConfigurationFailedException(String m) { super(m); }
}""",
    "au/grapplerobotics/interfaces/LaserCanInterface.java": """package au.grapplerobotics.interfaces;
import au.grapplerobotics.ConfigurationFailedException;
public interface LaserCanInterface {
  class RegionOfInterest {
    public int x, y, w, h;
    public RegionOfInterest(int x, int y, int w, int h) { this.x = x; this.y = y; this.w = w; this.h = h; }
  }
  class Measurement {
    public int status, distance_mm, ambient, budget_ms;
    public boolean is_long;
    public RegionOfInterest roi;
    public Measurement(int status, int distance_mm, int ambient, boolean is_long, int budget_ms, RegionOfInterest roi) {
      this.status = status; this.distance_mm = distance_mm; this.ambient = ambient; this.is_long = is_long;
      this.budget_ms = budget_ms; this.roi = roi;
    }
    public String toString() {
      return "status=" + status + " mm=" + distance_mm + " long=" + is_long + " budget=" + budget_ms
          + " roi=" + roi.x + "," + roi.y + "," + roi.w + "," + roi.h;
    }
  }
  enum RangingMode { LONG, SHORT }
  enum TimingBudget {
    TIMING_BUDGET_20MS, TIMING_BUDGET_33MS, TIMING_BUDGET_50MS, TIMING_BUDGET_100MS;
    public int asMilliseconds() { return new int[] {20, 33, 50, 100}[ordinal()]; }
  }
  Measurement getMeasurement();
  void setRangingMode(RangingMode mode) throws ConfigurationFailedException;
  void setTimingBudget(TimingBudget budget) throws ConfigurationFailedException;
  void setRegionOfInterest(RegionOfInterest roi) throws ConfigurationFailedException;
}""",
    "au/grapplerobotics/LaserCan.java": """package au.grapplerobotics;
import au.grapplerobotics.interfaces.LaserCanInterface;
public class LaserCan implements LaserCanInterface {
  public LaserCan(int can_id) { System.out.println("fake LaserCan " + can_id); }
  public Measurement getMeasurement() { return null; }
  public void setRangingMode(RangingMode mode) throws ConfigurationFailedException { timedOut(); }
  public void setTimingBudget(TimingBudget budget) throws ConfigurationFailedException { timedOut(); }
  public void setRegionOfInterest(RegionOfInterest roi) throws ConfigurationFailedException { timedOut(); }
  void timedOut() throws ConfigurationFailedException { throw new ConfigurationFailedException("timed out"); }
}""",
    "org/wpilib/hardware/hal/SimDevice.java": """package org.wpilib.hardware.hal;
public class SimDevice {
  public enum Direction { INPUT, OUTPUT }
  static final java.util.Set<String> NAMES = new java.util.HashSet<>();
  final String name;
  SimDevice(String name) { this.name = name; }
  public static SimDevice create(String name) { return NAMES.add(name) ? new SimDevice(name) : null; }
  public SimInt createInt(String n, Direction d, int v) { return new SimInt(name + "." + n, v); }
}""",
    "org/wpilib/hardware/hal/SimInt.java": """package org.wpilib.hardware.hal;
public class SimInt {
  public static final java.util.Map<String, Integer> VALUES = new java.util.HashMap<>();
  final String key;
  final int initial;
  SimInt(String key, int initial) { this.key = key; this.initial = initial; }
  public int get() { return VALUES.getOrDefault(key, initial); }
}""",
    "org/wpilib/hardware/hal/HAL.java": """package org.wpilib.hardware.hal;
public class HAL {
  public static Runnable loop;
  public static Object registerSimPeriodicBeforeCallback(Runnable r) { loop = r; return new Object(); }
}""",
    "Early.java": """public class Early {
  static final au.grapplerobotics.LaserCan LASER = new au.grapplerobotics.LaserCan(9);  // a static initializer
}""",
    "Main.java": """import au.grapplerobotics.LaserCan;
import au.grapplerobotics.interfaces.LaserCanInterface.*;
import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.SimInt;
public class Main {
  static void put(int id, int mm, int status) {
    SimInt.VALUES.put("ScrimmageGrapple:LaserCAN[" + id + "].distance_mm", mm);
    SimInt.VALUES.put("ScrimmageGrapple:LaserCAN[" + id + "].status", status);
  }
  static void config(String what, LaserCan c, Object arg) {
    try {
      if (arg instanceof RangingMode) c.setRangingMode((RangingMode) arg);
      if (arg instanceof TimingBudget) c.setTimingBudget((TimingBudget) arg);
      if (arg instanceof RegionOfInterest) c.setRegionOfInterest((RegionOfInterest) arg);
      System.out.println(what + " ok");
    } catch (Exception e) {
      System.out.println(what + " threw " + e.getMessage());
    }
  }
  public static void main(String[] a) throws Exception {
    LaserCan seven = new LaserCan(7);
    LaserCan eight = new LaserCan(8);
    LaserCan twin = new LaserCan(7);
    System.out.println("before loop: " + seven.getMeasurement());
    HAL.loop.run();
    SimInt.VALUES.put("ScrimmageGrapple:LaserCAN[7].distance_mm", 400);
    HAL.loop.run();
    System.out.println("one written: " + seven.getMeasurement());
    put(7, 400, 0);
    put(8, 2000, 0);
    put(9, 4000, 2);
    System.out.println("not yet read: " + seven.getMeasurement());
    HAL.loop.run();
    System.out.println("seven: " + seven.getMeasurement());
    System.out.println("eight short: " + eight.getMeasurement());
    System.out.println("nine: " + Early.LASER.getMeasurement());
    HAL.loop.run();
    System.out.println("nine after a loop: " + Early.LASER.getMeasurement());
    System.out.println("twin: " + twin.getMeasurement());
    config("long", eight, RangingMode.LONG);
    config("budget", eight, TimingBudget.TIMING_BUDGET_50MS);
    config("roi", eight, new RegionOfInterest(4, 4, 8, 8));
    System.out.println("eight long: " + eight.getMeasurement());
    put(8, 4200, 0);
    HAL.loop.run();
    System.out.println("eight past long: " + eight.getMeasurement());
    config("short", eight, RangingMode.SHORT);
    put(8, 1000, 0);
    HAL.loop.run();
    System.out.println("eight short again: " + eight.getMeasurement());
  }
}""",
}
LASERCAN_DEFAULTS = "long=false budget=33 roi=8,8,16,16"


def test_grapple_helper_feeds_lasercans(tmp_path):
    """Against stand-in Grapple and WPILib classes: each LaserCan (one made in a static initializer too) reads its own
    device's values once scrimmage has written both and a robot loop has taken them; short ranging (the firmware's
    default) turns a target past 1.3 m into no target at 1300 mm, long ranging reaches 4 m; the setters don't throw and
    their values show in the Measurement; a second LaserCan with one id isn't fed."""
    out = run_fake_rev(tmp_path, FAKE_GRAPPLE)
    assert out.count("scrimmage grapple helper: loaded") == 1, out
    assert "unavailable" not in out, out
    assert out.index("fake LaserCan 7") < out.index("scrimmage grapple helper: loaded"), out
    assert "before loop: null" in out and "one written: null" in out and "not yet read: null" in out, out
    assert f"seven: status=0 mm=400 {LASERCAN_DEFAULTS}" in out, out
    assert f"eight short: status=2 mm=1300 {LASERCAN_DEFAULTS}" in out, out
    # LaserCAN 9's device appears on the first loop after its static initializer ran: fed from the next one
    assert "nine: null" in out and f"nine after a loop: status=2 mm=1300 {LASERCAN_DEFAULTS}" in out, out
    assert "LaserCAN 7 is not simulated: can't create its scrimmage device ScrimmageGrapple:LaserCAN[7]" in out, out
    assert "twin: null" in out, out
    assert "long ok" in out and "budget ok" in out and "roi ok" in out, out
    assert "eight long: status=0 mm=2000 long=true budget=50 roi=4,4,8,8" in out, out
    assert "eight past long: status=2 mm=4000 long=true" in out, out
    assert "short ok" in out and "eight short again: status=0 mm=1000 long=false" in out, out


def test_grapple_helper_unavailable_leaves_lasercan_alone(tmp_path):
    """No WPILib HAL classes: one unavailable line naming what is missing, and every LaserCan keeps its original
    behavior (its setters throw, getMeasurement() gives null)."""
    files = {k: v for k, v in FAKE_GRAPPLE.items() if not k.startswith("org/wpilib/")}
    files["Main.java"] = """import au.grapplerobotics.LaserCan;
import au.grapplerobotics.interfaces.LaserCanInterface.RangingMode;
public class Main {
  public static void main(String[] a) throws Exception {
    LaserCan one = new LaserCan(1);
    new LaserCan(2);
    try { one.setRangingMode(RangingMode.LONG); } catch (Exception e) { System.out.println("threw " + e.getMessage()); }
    System.out.println("measurement=" + one.getMeasurement());
  }
}"""
    out = run_fake_rev(tmp_path, files)
    lines = re.findall(r"scrimmage grapple helper: .*", out)
    assert lines == ["scrimmage grapple helper: unavailable: no class org.wpilib.hardware.hal.SimDevice"], out
    assert "threw timed out" in out and "measurement=null" in out, out

