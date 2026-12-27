package scrimmage.agent;

import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * scrimmage's REV SPARK helper. Every SPARK the robot program creates is registered here (from a hook at the end of
 * SparkBase's constructor); once per robot loop, before simulationPeriodic, the helper drives REV's own SparkSim for
 * each SPARK with scrimmage's physics values, exchanged through a HAL SimDevice "ScrimmageREV:SparkMax[bus,id]" /
 * "ScrimmageREV:SparkFlex[bus,id]" per SPARK (bus: WPILib's CANPort value, as in REVLib's own "SPARK MAX [0,3]";
 * "SparkMax[id]" if the SPARK can't say its bus):
 *
 * <ul>
 *   <li>inputs (written by scrimmage): position (motor shaft rotations since the start, physical frame; NaN
 *       until scrimmage writes it), velocity (motor shaft rpm, physical frame), vbus (V), current (A),
 *       absRotations (absolute-encoder magnet rotations, unwrapped), fwdLimit, revLimit, motor (model code:
 *       1 NEO, 2 NEO 550, 3 NEO Vortex, else the SPARK's usual motor);
 *   <li>output (read by scrimmage): motorVoltage, the voltage across the physical motor (after the SPARK's
 *       inversion and follower mirroring).
 * </ul>
 *
 * REVLib 2027 runs each SPARK's firmware on WPILib's simulated clock, a millisecond at a time, so it steps with
 * lockstep: the helper hands each SparkSim the motor's real velocity and position (SparkSim.iterate) in the SPARK's
 * frame, before its inversion (a follower's: its leader's, times its own follow inversion), and reads back the
 * voltage the firmware applied. REV's battery follows the robot controller's input voltage, which scrimmage writes
 * (the helper turns off REVLib's own writing of it), and REV's sensor noise is seeded so runs repeat.
 *
 * <p>REVLib and WPILib are reached by reflection only, so the agent builds without them and robots without REV pay
 * nothing: the helper starts on the first SPARK. If REVLib lacks something it uses, it prints one
 * "scrimmage agent: REV sim unavailable: <reason>" line and does nothing more.
 */
public final class ScrimmageRev {
  private ScrimmageRev() {}

  /** REV's sensor noise draws from this seed, so a run repeats (the RobotPy helper's NOISE_SEED). */
  static final long NOISE_SEED = 5098L;

  private static final ThreadLocal<Boolean> INSIDE = ThreadLocal.withInitial(() -> Boolean.FALSE);
  private static final List<Object> PENDING = new ArrayList<>();  // guarded by itself
  private static boolean started;                                   // guarded by PENDING
  private static volatile boolean unavailable;                      // written under PENDING
  private static Api api;
  private static Object callback;  // the SimPeriodicBefore registration, kept for the life of the program
  // robot thread only (the sim-periodic callback)
  private static final List<Spark> SPARKS = new ArrayList<>();
  private static double lastTime = Double.NaN;
  private static String lastFailure;

  /**
   * For the patched SparkSim.iterate: true while the helper itself is driving REV's simulation, and always once REV
   * is unavailable (the helper won't drive it, so the robot program's own SparkSim physics keeps working).
   */
  public static boolean inside() {
    return unavailable || INSIDE.get();
  }

  private static Object zeroVolts;

  /**
   * What a robot-side SparkSim.iterate the helper ignores returns: 0 V, as a WPILib Voltage (iterate's return
   * type), so robot code that uses the result keeps working. Null only if WPILib's units can't be reached.
   */
  public static Object zeroVolts() {
    try {
      if (zeroVolts == null) {
        ClassLoader loader = Thread.currentThread().getContextClassLoader();
        Object volts = Class.forName("org.wpilib.units.Units", true, loader).getField("Volts").get(null);
        zeroVolts = volts.getClass().getMethod("of", double.class).invoke(volts, 0.0);
      }
      return zeroVolts;
    } catch (Throwable t) {
      return null;
    }
  }

  /** Called at the end of every SparkBase constructor (before each RETURN), with the new SPARK. */
  public static void register(Object spark) {
    try {
      synchronized (PENDING) {
        if (unavailable) return;
        PENDING.add(spark);
        if (started) return;
        started = true;
      }
      start(spark.getClass().getClassLoader());
    } catch (Throwable t) {
      fail("registering a SPARK", t);
    }
  }

  /** Resolve REVLib/WPILib and hook the robot loop; any failure makes REV unavailable, said once. */
  private static void start(ClassLoader loader) {
    try {
      api = new Api(loader);
      api.autoWriteVoltage.invoke(null, false);            // scrimmage's battery writes it
      api.setSeed.invoke(api.noise.invoke(null), NOISE_SEED);
      callback = api.registerCallback.invoke(null, (Runnable) ScrimmageRev::loop);
    } catch (Missing m) {
      markUnavailable(m.getMessage());
    } catch (Throwable t) {
      markUnavailable(describe(t));
    }
  }

  private static void markUnavailable(String reason) {
    synchronized (PENDING) {
      unavailable = true;
      PENDING.clear();
    }
    System.out.println("scrimmage agent: REV sim unavailable: " + reason);
  }

  // ------------------------------------------------------------------ the robot loop

  private static void loop() {
    INSIDE.set(Boolean.TRUE);
    try {
      double now = ((long) api.robotTime.invoke(null)) / 1e9;  // the robot clock lockstep steps, in seconds
      double dt = Double.isNaN(lastTime) ? 0.02 : now - lastTime;
      lastTime = now;
      addPending();
      Map<Long, Spark> byBusId = new HashMap<>();
      for (Iterator<Spark> it = SPARKS.iterator(); it.hasNext(); ) {
        Spark s = it.next();
        try {
          s.prepare(dt);
          byBusId.putIfAbsent(busId(s.bus, s.id), s);
        } catch (Throwable t) {
          drop(s, t);
          it.remove();
        }
      }
      for (Iterator<Spark> it = SPARKS.iterator(); it.hasNext(); ) {  // every frame first: a follower's is its leader's
        Spark s = it.next();
        try {
          s.resolve(byBusId);
        } catch (Throwable t) {
          drop(s, t);
          it.remove();
        }
      }
      for (Iterator<Spark> it = SPARKS.iterator(); it.hasNext(); ) {
        Spark s = it.next();
        try {
          s.drive();
        } catch (Throwable t) {
          drop(s, t);
          it.remove();
        }
      }
    } catch (Throwable t) {
      fail("the REV robot-loop step", t);
    } finally {
      INSIDE.set(Boolean.FALSE);
    }
  }

  private static void addPending() {
    List<Object> fresh;
    synchronized (PENDING) {
      if (PENDING.isEmpty()) return;
      fresh = new ArrayList<>(PENDING);
      PENDING.clear();
    }
    for (Object base : fresh) {
      try {
        Spark s = new Spark(base);
        if (s.device != null) SPARKS.add(s);
      } catch (Throwable t) {
        fail("setting up a SPARK", t);
      }
    }
  }

  private static void drop(Spark s, Throwable t) {
    System.out.println("scrimmage agent: " + s.label + " is no longer simulated: " + describe(t));
    try {
      api.simDeviceClose.invoke(s.device);
    } catch (Throwable ignored) {
      // closing is best effort
    }
  }

  private static void fail(String what, Throwable t) {
    String msg = describe(t);
    if (!msg.equals(lastFailure)) {  // once per distinct problem, not 50 times a second
      lastFailure = msg;
      System.out.println("scrimmage agent: REV helper failed in " + what + ": " + msg);
    }
  }

  private static String describe(Throwable t) {
    while (t instanceof InvocationTargetException && t.getCause() != null) t = t.getCause();
    return t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
  }

  /** A SPARK's (bus, id) as one map key. */
  private static long busId(int bus, int id) {
    return ((long) bus << 32) | (id & 0xffffffffL);
  }

  /** The SPARK's CAN bus as WPILib's CANPort value; -1 if it can't say (a REVLib without getCanPort). */
  private static int canPort(Object spark) {
    try {
      if (api.getCanPort == null) return -1;
      Object port = api.getCanPort.invoke(spark);
      return port == null ? -1 : port.getClass().getField("value").getInt(port);
    } catch (Throwable t) {
      return -1;
    }
  }

  private static double mod1(double x) {
    return x - Math.floor(x);
  }

  // ------------------------------------------------------------------ one SPARK

  private static final class Spark {
    final Object base;
    final boolean flex;
    final int id;
    final int bus;        // WPILib's CANPort value; -1: not known
    final String label;   // "SPARK MAX 3"
    final Object config;  // its configAccessor
    final Object device;  // the ScrimmageREV helper SimDevice (null if it couldn't be made)
    Object position, velocity, vbus, current, absRotations, fwdLimit, revLimit, motor, motorVoltage;
    Object sim, absSim, fwdSim, revSim;
    Method motorModel;         // the DCMotor factory the SparkSim was built with
    int leaderId;              // 0: not a follower
    boolean inverted, followInverted, warnedLeader;
    double prevAbs = Double.NaN;
    double frame = 1.0;        // the SPARK's frame against the physical motor's (resolve)

    Spark(Object base) throws Exception {
      this.base = base;
      flex = api.sparkFlex != null && api.sparkFlex.isInstance(base);
      id = (int) api.getDeviceId.invoke(base);
      bus = canPort(base);
      label = (flex ? "SPARK Flex " : "SPARK MAX ") + id;
      config = (flex ? api.flexConfig : api.maxConfig).get(base);
      String name = "ScrimmageREV:" + (flex ? "SparkFlex[" : "SparkMax[") + (bus < 0 ? "" : bus + ",") + id + "]";
      device = api.simCreate.invoke(null, name);
      if (device == null) {
        System.out.println("scrimmage agent: " + label + " is not simulated: can't create its scrimmage device "
            + name + " (two SPARKs with that id?)");
        return;
      }
      position = input("position", Double.NaN);
      velocity = input("velocity", 0.0);
      vbus = input("vbus", 12.0);
      current = input("current", 0.0);
      absRotations = input("absRotations", 0.0);
      motor = input("motor", 0.0);
      fwdLimit = api.createBoolean.invoke(device, "fwdLimit", api.kInput, false);
      revLimit = api.createBoolean.invoke(device, "revLimit", api.kInput, false);
      motorVoltage = api.createDouble.invoke(device, "motorVoltage", api.kOutput, 0.0);
    }

    private Object input(String name, double initial) throws Exception {
      return api.createDouble.invoke(device, name, api.kInput, initial);
    }

    private double get(Object simDouble) throws Exception {
      return (double) api.doubleGet.invoke(simDouble);
    }

    /** Read the config and inputs; (re)build the SparkSim; set the limit switches and absolute encoder. */
    void prepare(double dt) throws Exception {
      leaderId = (int) api.leaderId.invoke(config);
      followInverted = (boolean) api.followerInverted.invoke(config);
      inverted = (boolean) api.inverted.invoke(config);
      int code = (int) Math.round(get(motor));
      Method model = code == 1 ? api.neo : code == 2 ? api.neo550 : code == 3 ? api.vortex
          : flex ? api.vortex : api.neo;
      if (model != motorModel) {  // only a different motor: a new SparkSim starts REV's filters over
        sim = (flex ? api.flexSim : api.maxSim).newInstance(base, model.invoke(null, 1));
        motorModel = model;
        absSim = api.getAbsSim.invoke(sim);
        fwdSim = api.getFwdSim.invoke(sim);
        revSim = api.getRevSim.invoke(sim);
      }
      api.setPressed.invoke(fwdSim, (boolean) api.booleanGet.invoke(fwdLimit));
      api.setPressed.invoke(revSim, (boolean) api.booleanGet.invoke(revLimit));

      // the absolute encoder's raw magnet position, in rotations [0, 1), and rpm: REV's firmware applies the zero
      // offset and inversion the robot configured (REVLib 2027 has no conversion factors)
      double r = get(absRotations);
      api.absSetPosition.invoke(absSim, mod1(r));
      if (dt > 0) {
        api.absSetVelocity.invoke(absSim, Double.isNaN(prevAbs) ? 0.0 : (r - prevAbs) / dt * 60.0);
        prevAbs = r;
      }
    }

    /**
     * The SPARK's frame: +1 or -1 from the physical motor's. REV's firmware works before inversion, so a SPARK
     * configured inverted, or a follower that follows inverted, turns its motor the other way from what it reports.
     * A follower takes its leader's frame (its own inverted setting doesn't count while it follows). A follower's
     * leader is the SPARK with the leader id on the follower's own bus: CAN following happens on the wire.
     */
    void resolve(Map<Long, Spark> byBusId) {
      Spark top = this;
      double sign = 1.0;
      for (int depth = 0; top != null && top.leaderId != 0 && depth < 8; depth++) {
        sign *= top.followInverted ? -1.0 : 1.0;
        Spark next = byBusId.get(busId(top.bus, top.leaderId));
        if (next == null || next == top) {
          if (!warnedLeader) {
            warnedLeader = true;
            System.out.println("scrimmage agent: " + label + " follows CAN id " + top.leaderId
                + ", but the robot program has no SPARK with that id; its output stays 0");
          }
          top = null;
          break;
        }
        top = next;
      }
      if (top == null || top.leaderId != 0) {  // missing leader, or a follower loop: REV drives it at 0
        frame = inverted ? -1.0 : 1.0;
      } else {
        frame = sign * (top.inverted ? -1.0 : 1.0);
      }
    }

    /**
     * Hand REV the motor's real state in the SPARK's frame (its built-in encoder then follows it exactly, keeping
     * any position the robot program set), and send scrimmage the voltage REV applied, on the physical motor.
     */
    void drive() throws Exception {
      Object v = api.of(api.rpm, get(velocity) * frame);
      double rot = get(position);
      Object volts = Double.isNaN(rot)  // scrimmage hasn't sent it (yet, or the SPARK is unbound): the velocity alone
          ? api.iterate.invoke(sim, v)
          : api.iterateWithPosition.invoke(sim, v, api.of(api.rotations, rot * frame));
      api.doubleSet.invoke(motorVoltage, (double) api.in.invoke(volts, api.volts) * frame);
    }
  }

  // ------------------------------------------------------------------ REVLib / WPILib by reflection

  private static final class Missing extends Exception {
    Missing(String what) {
      super(what);
    }
  }

  private static final class Api {
    final Class<?> sparkFlex;
    final Field maxConfig, flexConfig;
    final Method getDeviceId;
    final Method getCanPort;  // null: this REVLib's SPARKs can't say their bus
    final Method inverted, leaderId, followerInverted;
    final Constructor<?> maxSim, flexSim;
    final Method iterate, iterateWithPosition;
    final Method getAbsSim, getFwdSim, getRevSim, absSetPosition, absSetVelocity, setPressed;
    final Method autoWriteVoltage, noise, setSeed;
    final Method neo, neo550, vortex;
    final Object rpm, rotations, volts;         // WPILib units
    final Method rpmOf, rotationsOf, in;
    final Method simCreate, createDouble, createBoolean, simDeviceClose, doubleGet, doubleSet, booleanGet;
    final Object kInput, kOutput;
    final Method robotTime, registerCallback;
    private final ClassLoader loader;

    Api(ClassLoader loader) throws Missing {
      this.loader = loader;
      Class<?> base = cls("com.revrobotics.spark.SparkBase");
      Class<?> max = cls("com.revrobotics.spark.SparkMax");
      sparkFlex = cls("com.revrobotics.spark.SparkFlex");
      maxConfig = field(max, "configAccessor");
      flexConfig = field(sparkFlex, "configAccessor");
      getDeviceId = method(base, "getDeviceId");
      getCanPort = optionalMethod(base, "getCanPort");
      Class<?> acc = cls("com.revrobotics.spark.config.SparkBaseConfigAccessor");
      inverted = method(acc, "getInverted");
      leaderId = method(acc, "getFollowerModeLeaderId");
      followerInverted = method(acc, "getFollowerModeInverted");
      Class<?> dcMotor = cls("org.wpilib.math.system.DCMotor");
      maxSim = constructor(cls("com.revrobotics.sim.SparkMaxSim"), max, dcMotor);
      flexSim = constructor(cls("com.revrobotics.sim.SparkFlexSim"), sparkFlex, dcMotor);
      Class<?> sim = cls("com.revrobotics.spark.SparkSim");
      Class<?> angularVelocity = cls("org.wpilib.units.measure.AngularVelocity");
      Class<?> angle = cls("org.wpilib.units.measure.Angle");
      iterate = method(sim, "iterate", angularVelocity);
      iterateWithPosition = method(sim, "iterate", angularVelocity, angle);
      getAbsSim = method(sim, "getAbsoluteEncoderSim");
      getFwdSim = method(sim, "getForwardLimitSwitchSim");
      getRevSim = method(sim, "getReverseLimitSwitchSim");
      Class<?> absSim = cls("com.revrobotics.sim.SparkAbsoluteEncoderSim");
      absSetPosition = method(absSim, "setPosition", double.class);
      absSetVelocity = method(absSim, "setVelocity", double.class);
      setPressed = method(cls("com.revrobotics.sim.SparkLimitSwitchSim"), "setPressed", boolean.class);
      Class<?> revSim = cls("com.revrobotics.sim.REVSim");
      autoWriteVoltage = method(revSim, "autoWriteRobotControllerVoltage", boolean.class);
      noise = method(revSim, "noise");
      setSeed = method(cls("com.revrobotics.sim.REVSim$Noise"), "setSeed", long.class);
      neo = method(dcMotor, "getNeo", int.class);
      neo550 = method(dcMotor, "getNeo550", int.class);
      vortex = method(dcMotor, "getNeoVortex", int.class);
      Class<?> units = cls("org.wpilib.units.Units");
      rpm = constant(units, "RPM");
      rotations = constant(units, "Rotations");
      volts = constant(units, "Volts");
      rpmOf = method(rpm.getClass(), "of", double.class);
      rotationsOf = method(rotations.getClass(), "of", double.class);
      in = method(cls("org.wpilib.units.Measure"), "in", cls("org.wpilib.units.Unit"));
      Class<?> simDevice = cls("org.wpilib.hardware.hal.SimDevice");
      Class<?> direction = cls("org.wpilib.hardware.hal.SimDevice$Direction");
      simCreate = method(simDevice, "create", String.class);
      createDouble = method(simDevice, "createDouble", String.class, direction, double.class);
      createBoolean = method(simDevice, "createBoolean", String.class, direction, boolean.class);
      simDeviceClose = method(simDevice, "close");
      kInput = constant(direction, "INPUT");
      kOutput = constant(direction, "OUTPUT");
      Class<?> simDouble = cls("org.wpilib.hardware.hal.SimDouble");
      doubleGet = method(simDouble, "get");
      doubleSet = method(simDouble, "set", double.class);
      booleanGet = method(cls("org.wpilib.hardware.hal.SimBoolean"), "get");
      robotTime = method(cls("org.wpilib.system.RobotController"), "getTime");
      registerCallback = method(cls("org.wpilib.hardware.hal.HAL"), "registerSimPeriodicBeforeCallback", Runnable.class);
    }

    /** unit.of(magnitude): a WPILib Measure. */
    Object of(Object unit, double magnitude) throws Exception {
      return (unit == rpm ? rpmOf : rotationsOf).invoke(unit, magnitude);
    }

    private Class<?> cls(String name) throws Missing {
      try {
        return Class.forName(name, false, loader);
      } catch (ClassNotFoundException | LinkageError e) {
        throw new Missing("no class " + name);
      }
    }

    private static Method method(Class<?> c, String name, Class<?>... params) throws Missing {
      try {
        return c.getMethod(name, params);
      } catch (NoSuchMethodException | LinkageError e) {
        throw new Missing("no method " + c.getName() + "." + name + signature(params));
      }
    }

    private static Method optionalMethod(Class<?> c, String name, Class<?>... params) {
      try {
        return c.getMethod(name, params);
      } catch (NoSuchMethodException | LinkageError e) {
        return null;
      }
    }

    private static Constructor<?> constructor(Class<?> c, Class<?>... params) throws Missing {
      try {
        return c.getConstructor(params);
      } catch (NoSuchMethodException | LinkageError e) {
        throw new Missing("no constructor " + c.getName() + signature(params));
      }
    }

    private static Field field(Class<?> c, String name) throws Missing {
      try {
        return c.getField(name);
      } catch (NoSuchFieldException | LinkageError e) {
        throw new Missing("no field " + c.getName() + "." + name);
      }
    }

    private static Object constant(Class<?> c, String name) throws Missing {
      try {
        return c.getField(name).get(null);
      } catch (ReflectiveOperationException | LinkageError e) {
        throw new Missing("no constant " + c.getName() + "." + name);
      }
    }

    private static String signature(Class<?>[] params) {
      StringBuilder sb = new StringBuilder("(");
      for (int i = 0; i < params.length; i++) {
        if (i > 0) sb.append(", ");
        sb.append(params[i].getSimpleName());
      }
      return sb.append(")").toString();
    }
  }
}
