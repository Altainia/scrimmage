// scrimmage_lockstep: a HALSim extension that lets scrimmage step the robot program's clock.
//
// It pauses WPILib timing as soon as it loads and creates a "ScrimmageLockstep" SimDevice, which
// halsim_ws_client relays to scrimmage over the existing WebSocket. scrimmage writes step_seq;
// a worker thread advances the clock by step_us with HALSIM_StepTiming (which runs due notifiers,
// including TimedRobot's loop, and waits for them) and then reports done_seq. Only the HAL C API
// is used, so one build works with RobotPy's and GradleRIO's HAL of the same WPILib year.
//
// halsim_ws_client starts relaying a SimDevice created mid-run from its own network thread, so a device the robot
// creates during a step can reach scrimmage after that step's done_seq. With each done_seq the extension therefore
// also reports sim_values, how many distinct SimDevice values exist, and scrimmage waits until it has heard of that
// many before it uses the step's outputs.
//
// halsim_ws_client relays a CTRE PCM but nothing for a REV Pneumatic Hub, so the extension also mirrors each hub the
// robot program opens into a "ScrimmagePH:<module>" SimDevice (relayed as type "ScrimmagePH", device "<module>"): its
// solenoid outputs and closed loop out to scrimmage, and the pressure switch and compressor state back into the hub.
// Design: d63ee2d:docs/superpowers/specs/2026-10-11-lockstep-design.md (git show; removed from the tree since)

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include <wpi/hal/Extensions.h>
#include <wpi/hal/Notifier.h>
#include <wpi/hal/Ports.h>
#include <wpi/hal/SimDevice.h>
#include <wpi/hal/Value.h>
#include <wpi/hal/simulation/IMUData.h>
#include <wpi/hal/simulation/MockHooks.h>
#include <wpi/hal/simulation/NotifierData.h>
#include <wpi/hal/simulation/REVPHData.h>
#include <wpi/hal/simulation/SimDeviceData.h>

// HALSIM_InitExtension must be visible outside the library (the build hides everything else).
#ifdef _WIN32
#define SCRIMMAGE_EXPORT __declspec(dllexport)
#else
#define SCRIMMAGE_EXPORT __attribute__((visibility("default")))
#endif

namespace {

using Clock = std::chrono::steady_clock;
constexpr auto kWatchdog = std::chrono::seconds(2);
constexpr auto kPoll = std::chrono::milliseconds(50);
constexpr auto kStartCap = std::chrono::seconds(30);  // longest wait for the program to start once engaged
constexpr auto kShutdownWait = std::chrono::milliseconds(500);  // first wait for the worker at shutdown
constexpr auto kUnstickWait = std::chrono::seconds(1);          // wait after stopping the notifiers

void Log(const char* msg) { std::fprintf(stderr, "scrimmage_lockstep: %s\n", msg); }

// Every distinct (device, value) name the robot program's SimDevices have created. HAL runs these callbacks with
// its own lock released, on whichever thread created the device or value.
std::mutex gValuesMutex;
std::set<std::string> gValueNames;
std::atomic<int64_t> gValueCount{0};

void OnValueCreated(const char* name, void* param, HAL_SimValueHandle, int32_t, const HAL_Value*) {
  const auto* device = static_cast<const std::string*>(param);
  std::lock_guard lock{gValuesMutex};
  gValueNames.insert(*device + '\0' + name);
  gValueCount = static_cast<int64_t>(gValueNames.size());
}

void OnDeviceCreated(const char* name, void*, HAL_SimDeviceHandle handle) {
  auto* device = new std::string(name);  // lives as long as the callback (the whole process)
  HALSIM_RegisterSimValueCreatedCallback(handle, device, OnValueCreated, true);
}

// One REV Pneumatic Hub module and its "ScrimmagePH:<module>" SimDevice, created the first time the robot program
// opens the hub (OnDeviceCreated counts its values for lockstep like any other SimDevice's). The REVPH callbacks
// use the value they are given rather than the REVPH getters, so none reads a value while the HAL is setting it.
struct PneumaticHub;
struct SolenoidChannel {
  PneumaticHub* hub;
  int32_t channel;
};
struct PneumaticHub {
  int32_t module = 0;
  std::mutex m;                    // guards device creation
  HAL_SimDeviceHandle device = 0;
  HAL_SimValueHandle solenoids = 0, closedLoop = 0;                          // outputs: robot to scrimmage
  HAL_SimValueHandle pressureSwitch = 0, compressorOn = 0, compressorCurrent = 0;  // inputs: scrimmage to robot
  std::atomic<int32_t> mask{0};    // bit n: solenoid channel n is on
  std::vector<SolenoidChannel> channels;
};

void OnPHSolenoid(const char*, void* param, const HAL_Value* value) {
  auto* c = static_cast<SolenoidChannel*>(param);
  const int32_t bit = 1 << c->channel;
  auto& m = c->hub->mask;
  const int32_t mask = value->data.v_boolean ? (m.fetch_or(bit) | bit) : (m.fetch_and(~bit) & ~bit);
  HAL_SetSimValueInt(c->hub->solenoids, mask);
}

void OnPHConfigType(const char*, void* param, const HAL_Value* value) {
  auto* hub = static_cast<PneumaticHub*>(param);
  HAL_SetSimValueBoolean(hub->closedLoop, value->data.v_enum != HAL_REVPH_COMPRESSOR_CONFIG_DISABLED);
}

void OnPHPressureSwitch(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  HALSIM_SetREVPHPressureSwitch(static_cast<PneumaticHub*>(param)->module, value->data.v_boolean);
}

void OnPHCompressorOn(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  HALSIM_SetREVPHCompressorOn(static_cast<PneumaticHub*>(param)->module, value->data.v_boolean);
}

void OnPHCompressorCurrent(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  HALSIM_SetREVPHCompressorCurrent(static_cast<PneumaticHub*>(param)->module, value->data.v_double);
}

void OnPHInitialized(const char*, void* param, const HAL_Value* value) {
  auto* hub = static_cast<PneumaticHub*>(param);
  if (!value->data.v_boolean) return;
  std::lock_guard lock{hub->m};
  if (hub->device != 0) return;  // opened again: already mirrored
  const std::string name = "ScrimmagePH:" + std::to_string(hub->module);
  HAL_SimDeviceHandle dev = HAL_CreateSimDevice(name.c_str());
  if (dev == 0) {
    Log("could not create a ScrimmagePH SimDevice; that Pneumatic Hub's valves won't move");
    return;
  }
  hub->device = dev;
  hub->solenoids = HAL_CreateSimValueInt(dev, "solenoids", HAL_SIM_VALUE_OUTPUT, 0);
  hub->closedLoop = HAL_CreateSimValueBoolean(dev, "closed_loop", HAL_SIM_VALUE_OUTPUT, false);
  hub->pressureSwitch = HAL_CreateSimValueBoolean(dev, "pressure_switch", HAL_SIM_VALUE_INPUT, false);
  hub->compressorOn = HAL_CreateSimValueBoolean(dev, "compressor_on", HAL_SIM_VALUE_INPUT, false);
  hub->compressorCurrent = HAL_CreateSimValueDouble(dev, "compressor_current", HAL_SIM_VALUE_INPUT, 0.0);
  const int32_t n = HAL_GetNumREVPHChannels();
  hub->channels.reserve(n);  // never reallocated: each callback keeps a pointer to its channel
  for (int32_t ch = 0; ch < n; ++ch) {
    hub->channels.push_back({hub, ch});
    HALSIM_RegisterREVPHSolenoidOutputCallback(hub->module, ch, OnPHSolenoid, &hub->channels.back(), true);
  }
  HALSIM_RegisterREVPHCompressorConfigTypeCallback(hub->module, OnPHConfigType, hub, true);
  HALSIM_RegisterSimValueChangedCallback(hub->pressureSwitch, hub, OnPHPressureSwitch, false);
  HALSIM_RegisterSimValueChangedCallback(hub->compressorOn, hub, OnPHCompressorOn, false);
  HALSIM_RegisterSimValueChangedCallback(hub->compressorCurrent, hub, OnPHCompressorCurrent, false);
}

// Mirror every REV Pneumatic Hub module the robot program opens (or has already opened).
void WatchPneumaticHubs() {
  const int32_t n = HAL_GetNumREVPHModules();
  auto* hubs = new PneumaticHub[n];  // lives for the whole process, like the callbacks
  for (int32_t i = 0; i < n; ++i) {
    hubs[i].module = i;
    HALSIM_RegisterREVPHInitializedCallback(i, OnPHInitialized, &hubs[i], true);
  }
}

struct State {
  HAL_SimValueHandle engage = 0, stepUs = 0, stepSeq = 0, engaged = 0, doneSeq = 0, keepalive = 0, simValues = 0;
  std::mutex m;
  std::condition_variable cv;
  bool engagePending = false;     // guarded by m
  bool disengagePending = false;  // guarded by m
  bool keepalivePending = false;  // guarded by m
  bool selfRelease = false;       // guarded by m: the next engage=false is our own release(), not scrimmage
  int64_t requestedSeq = 0;    // guarded by m
  bool stop = false;           // guarded by m
  bool exited = false;         // guarded by m: the worker thread has returned
  std::thread worker;
};

std::chrono::duration<double> GracePeriod() {
  const char* s = std::getenv("SCRIMMAGE_LOCKSTEP_GRACE_S");
  double v = 5.0;
  if (s != nullptr) {
    char* end = nullptr;
    double parsed = std::strtod(s, &end);
    if (end != s && parsed >= 0) v = parsed;
  }
  return std::chrono::duration<double>(v);
}

// Value callbacks run on whichever thread set the value (the WebSocket client's loop for values from
// scrimmage). They only record and wake the worker: stepping timing here would stall that loop.
void OnEngage(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  auto* s = static_cast<State*>(param);
  {
    std::lock_guard lock{s->m};
    if (!value->data.v_boolean && s->selfRelease) {
      s->selfRelease = false;  // release() writing engage=false; leave any request that raced in alone
    } else {
      s->engagePending = value->data.v_boolean;
      s->disengagePending = !value->data.v_boolean;
    }
  }
  s->cv.notify_all();
}

void OnKeepalive(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value*) {
  auto* s = static_cast<State*>(param);
  {
    std::lock_guard lock{s->m};
    s->keepalivePending = true;
  }
  s->cv.notify_all();
}

void OnStepSeq(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  auto* s = static_cast<State*>(param);
  {
    std::lock_guard lock{s->m};
    s->requestedSeq = value->data.v_long;
  }
  s->cv.notify_all();
}

void WorkerLoop(State* s) {
  enum class Mode { kPending, kEngaged, kFree };
  Mode mode = Mode::kPending;  // paused at load, waiting for scrimmage
  const auto grace = GracePeriod();
  const auto loaded = Clock::now();
  auto lastActivity = loaded;
  int64_t done = 0;
  int64_t seenSeq = 0;
  // Steps before the robot program has started (constructor, robotInit) would move its clock by an amount
  // that depends on wall-clock timing, so engaging waits for program start.
  bool started = false;
  bool waiting = false;  // scrimmage asked to engage, but the program hasn't started yet
  auto waitingSince = loaded;

  // Engage (pausing first if the clock is running free). Called without s->m held, because setting
  // a value fires that value's callbacks on this thread.
  auto engage = [&] {
    if (mode == Mode::kFree) HALSIM_PauseTiming();
    if (mode != Mode::kEngaged) {
      mode = Mode::kEngaged;
      HAL_SetSimValueBoolean(s->engaged, true);
      Log("engaged by scrimmage");
    }
    lastActivity = Clock::now();
  };
  auto release = [&](const char* why) {
    HALSIM_ResumeTiming();
    mode = Mode::kFree;
    HAL_SetSimValueBoolean(s->engaged, false);
    if (HAL_GetSimValueBoolean(s->engage)) {  // only a real change fires OnEngage
      {
        std::lock_guard l{s->m};
        s->selfRelease = true;
      }
      HAL_SetSimValueBoolean(s->engage, false);  // so scrimmage's next engage=true is a change
    }
    Log(why);
  };

  std::unique_lock lock{s->m};
  while (true) {
    s->cv.wait_for(lock, kPoll, [&] {
      return s->stop || s->engagePending || s->disengagePending || s->keepalivePending || (started && s->requestedSeq > done);
    });
    if (s->stop) return;
    const bool wantEngage = s->engagePending;
    const bool wantDisengage = s->disengagePending;
    s->engagePending = s->disengagePending = false;
    const bool keepalive = s->keepalivePending;
    s->keepalivePending = false;
    const int64_t seq = s->requestedSeq;
    lock.unlock();

    if (!started) started = HALSIM_GetProgramStarted();
    const bool newRequest = wantEngage || seq > seenSeq;
    if (seq > seenSeq) seenSeq = seq;
    auto now = Clock::now();
    if (keepalive && mode == Mode::kEngaged) lastActivity = now;  // scrimmage is holding us paused on purpose

    if (wantDisengage) {
      waiting = false;
      if (mode != Mode::kFree) release("disengaged by scrimmage; running in real time");
    }
    if (!started) {
      // Hold engage and step requests (paused) until the program starts.
      if (newRequest && !waiting) {
        waiting = true;
        waitingSince = now;
        if (mode == Mode::kFree) {
          HALSIM_PauseTiming();
          mode = Mode::kPending;
        }
      }
      if (waiting && now - waitingSince > kStartCap) {
        waiting = false;
        release("the robot program did not start within 30 s of scrimmage engaging; running in real time");
      } else if (!waiting && mode == Mode::kPending && now - loaded > grace) {
        release("scrimmage did not engage within the grace period; running in real time");
      }
    } else {
      if (newRequest || waiting) {
        waiting = false;
        engage();
      }
      if (seq > done) {
        engage();  // a step request always gets its step, even after the watchdog released the clock
        int64_t us = HAL_GetSimValueLong(s->stepUs);
        if (us > 0) HALSIM_StepTiming(static_cast<int64_t>(us) * 1000);
        HAL_SetSimValueLong(s->simValues, gValueCount.load());  // relayed before done_seq (same device, in order)
        HAL_SetSimValueLong(s->doneSeq, seq);
        done = seq;
        lastActivity = Clock::now();
      } else if (mode == Mode::kPending && now - loaded > grace) {
        release("scrimmage did not engage within the grace period; running in real time");
      } else if (mode == Mode::kEngaged && now - lastActivity > kWatchdog) {
        release("no step requests from scrimmage for 2 s; running in real time");
      }
    }
    lock.lock();
  }
}

void Worker(State* s) {
  WorkerLoop(s);
  {
    std::lock_guard lock{s->m};
    s->exited = true;
  }
  s->cv.notify_all();
}

bool WaitExited(State* s, std::chrono::milliseconds timeout) {
  std::unique_lock lock{s->m};
  return s->cv.wait_for(lock, timeout, [&] { return s->exited; });
}

// Cancel (and acknowledge) every notifier's alarm, which wakes a HALSIM_StepTiming waiting for one of them to finish.
void StopNotifiers() {
  std::vector<HALSIM_NotifierInfo> infos(64);
  int32_t n = HALSIM_GetNotifierInfo(infos.data(), static_cast<int32_t>(infos.size()));
  if (n > static_cast<int32_t>(infos.size())) {
    infos.resize(n);
    n = HALSIM_GetNotifierInfo(infos.data(), static_cast<int32_t>(infos.size()));
  }
  if (n > static_cast<int32_t>(infos.size())) n = static_cast<int32_t>(infos.size());
  for (int32_t i = 0; i < n; ++i) {
    int32_t status = 0;
    HAL_CancelNotifierAlarm(infos[i].handle, true, &status);
  }
}

void Shutdown(void* param) {
  auto* s = static_cast<State*>(param);
  {
    std::lock_guard lock{s->m};
    s->stop = true;
  }
  s->cv.notify_all();
  if (!s->worker.joinable()) return;
  // If the robot's main thread died mid-loop (an uncaught exception), the worker is stuck in
  // HALSIM_StepTiming waiting for notifiers that will never finish. Stopping them releases it.
  if (!WaitExited(s, kShutdownWait)) {
    Log("the robot program stopped mid-step; stopping its notifiers so it can exit");
    StopNotifiers();  // HAL calls: never with s->m held
    if (!WaitExited(s, kUnstickWait)) {
      // A deterministic exit beats tearing the process down under a thread still inside the HAL.
      Log("the step worker is still stuck at shutdown; exiting with code 1");
      std::fflush(nullptr);
      std::_Exit(1);
    }
  }
  s->worker.join();
}

// The onboard IMU (WPILib 2027's OnboardIMU) has no WebSocket type: scrimmage writes the ScrimmageIMU SimDevice's
// values, in the HAL's own units (rad, rad/s, m/s^2), and each change goes straight into the HAL's sim IMU data.
struct ImuValue {
  const char* name;
  void (*set)(double);
};
constexpr ImuValue kImuValues[] = {
    {"yaw", HALSIM_SetIMUYaw},           {"angle_x", HALSIM_SetIMUAngleX},   {"angle_y", HALSIM_SetIMUAngleY},
    {"angle_z", HALSIM_SetIMUAngleZ},    {"rate_x", HALSIM_SetIMUGyroRateX}, {"rate_y", HALSIM_SetIMUGyroRateY},
    {"rate_z", HALSIM_SetIMUGyroRateZ},  {"accel_x", HALSIM_SetIMUAccelX},   {"accel_y", HALSIM_SetIMUAccelY},
    {"accel_z", HALSIM_SetIMUAccelZ},
};

void OnImuValue(const char*, void* param, HAL_SimValueHandle, int32_t, const HAL_Value* value) {
  if (value->type == HAL_DOUBLE) static_cast<const ImuValue*>(param)->set(value->data.v_double);
}

void CreateImu() {
  HAL_SimDeviceHandle dev = HAL_CreateSimDevice("ScrimmageIMU");
  if (dev == 0) {
    Log("could not create the ScrimmageIMU SimDevice; the onboard IMU will read zero");
    return;
  }
  for (const auto& v : kImuValues) {
    HAL_SimValueHandle h = HAL_CreateSimValueDouble(dev, v.name, HAL_SIM_VALUE_INPUT, 0.0);
    HALSIM_RegisterSimValueChangedCallback(h, const_cast<ImuValue*>(&v), OnImuValue, false);
  }
}

}  // namespace

extern "C" {

SCRIMMAGE_EXPORT int HALSIM_InitExtension(void) {
  HAL_SimDeviceHandle dev = HAL_CreateSimDevice("ScrimmageLockstep");
  if (dev == 0) {
    Log("could not create the ScrimmageLockstep SimDevice; lockstep disabled");
    return 0;
  }
  auto* s = new State;  // lives for the whole process
  s->engage = HAL_CreateSimValueBoolean(dev, "engage", HAL_SIM_VALUE_INPUT, false);
  s->stepUs = HAL_CreateSimValueLong(dev, "step_us", HAL_SIM_VALUE_INPUT, 5000);
  s->stepSeq = HAL_CreateSimValueLong(dev, "step_seq", HAL_SIM_VALUE_INPUT, 0);
  s->engaged = HAL_CreateSimValueBoolean(dev, "engaged", HAL_SIM_VALUE_OUTPUT, false);
  s->doneSeq = HAL_CreateSimValueLong(dev, "done_seq", HAL_SIM_VALUE_OUTPUT, 0);
  s->keepalive = HAL_CreateSimValueLong(dev, "keepalive", HAL_SIM_VALUE_INPUT, 0);
  s->simValues = HAL_CreateSimValueLong(dev, "sim_values", HAL_SIM_VALUE_OUTPUT, 0);
  // Scrimmage can write to this device before this function returns: RobotPy loads extensions in the order Python
  // finds them, which on Windows (folders listed alphabetically) puts the WebSocket client first, so it is already
  // connected and relays each value as it is created, and scrimmage engages and steps as soon as it sees them. So the
  // callbacks go on at once, and a write that came before them (and fired none) is taken from its value.
  HALSIM_RegisterSimValueChangedCallback(s->engage, s, OnEngage, false);
  HALSIM_RegisterSimValueChangedCallback(s->stepSeq, s, OnStepSeq, false);
  HALSIM_RegisterSimValueChangedCallback(s->keepalive, s, OnKeepalive, false);
  {
    // read before taking s->m: a value's callbacks run under the HAL's own lock and take s->m
    const bool engageWritten = HAL_GetSimValueBoolean(s->engage);
    const int64_t seqWritten = HAL_GetSimValueLong(s->stepSeq);
    std::lock_guard lock{s->m};
    if (engageWritten && !s->disengagePending) s->engagePending = true;
    if (seqWritten > s->requestedSeq) s->requestedSeq = seqWritten;
  }
  HALSIM_RegisterSimDeviceCreatedCallback("", nullptr, OnDeviceCreated, true);  // counts its own values too
  WatchPneumaticHubs();  // after the line above, so the ScrimmagePH devices' values are counted
  CreateImu();

  HALSIM_PauseTiming();  // before the robot's first loop, so every run starts on the same step grid
  // RobotPy loads extensions after importing robot.py, so its clock has already run a little: restart it while
  // paused (restarting first would let a few wall-clock microseconds in before the pause, different every run). On
  // WPILib 2026 that made the FPGA time exactly 0. On WPILib 2027 it doesn't: the robot clock is the computer's
  // monotonic clock, paused and stepped from wherever it stands, so it starts near the computer's uptime (seen: about
  // 915089 s) and differs from run to run; the steps from there are the same in every run and language. The 1 us step
  // is from 2026, when AdvantageKit's LoggedRobot took a wake-up at FPGA time 0 for "notifier stopped" and quit at
  // once. Steps are relative, so loops keep their step grid.
  HALSIM_RestartTiming();
  HALSIM_StepTimingAsync(1000);
  s->worker = std::thread(Worker, s);
  HAL_OnShutdown(s, Shutdown);
  Log("loaded; robot clock paused until scrimmage engages");
  return 0;
}

}  // extern "C"
