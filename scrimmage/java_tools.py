"""Java-side tooling: find the WPILib JDK, build the sim-write guard agent, and locate the Gradle init script."""

from __future__ import annotations

import glob
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import sys
import zipfile
from pathlib import Path

from . import i18n
from .settings import cache_dir

log = logging.getLogger("scrimmage")

JAVA_DIR = Path(__file__).resolve().parent / "java"
# WPILib 2027 robot code builds with Java 25 (GradleRIO 2027's template: JavaVersion.VERSION_25).
JDK_MAJOR = 25
# Where the WPILib installer puts each year's JDK: ~/wpilib/<year> on macOS (and on Linux before 2027),
WPILIB_GLOB = str(Path.home() / "wpilib" / "*" / "jdk")


def _xdg_wpilib_glob() -> str:
    """...$XDG_DATA_HOME/wpilib/<year> on Linux from 2027 (~/.local/share when XDG_DATA_HOME is unset or relative),"""
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    return str(base / "wpilib" / "*" / "jdk")


XDG_WPILIB_GLOB = _xdg_wpilib_glob()
# ...and the Public profile on Windows (the installer sets JAVA_HOME only in its VS Code).
WINDOWS_WPILIB_GLOB = str(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "wpilib" / "*" / "jdk")
ASM_VERSION = "9.10.1"
ASM_URL = f"https://repo1.maven.org/maven2/org/ow2/asm/asm/{ASM_VERSION}/asm-{ASM_VERSION}.jar"
# Maven Central answers 429 Too Many Requests (or a 5xx) at busy times: wait this long before each try again,
# or the answer's Retry-After, at most ASM_RETRY_MAX_WAIT seconds
ASM_RETRY_WAITS = (5, 15)
ASM_RETRY_MAX_WAIT = 60
_RETRY_CODES = {429, 500, 502, 503, 504}
ASM_SHA256 = "ed825d10ab1399c8c0cb669e688cf0c8c82629b4c8399b58352b68e92ca10fcb"
# Bumped whenever the agent's behavior changes, so a jar built by an older scrimmage is rebuilt.
# 2: the REV SPARK helper (ScrimmageRev).
# 3: Phoenix classes are never modified (CTRE license); robot code's calls to their sim setters are rewritten instead.
# 4: the Grapple LaserCAN helper (ScrimmageGrapple).
# 5: WPILib 2027: the REV and Grapple helpers look up org.wpilib.* classes.
# 6: REVLib 2027: the REV helper drives REV's firmware simulation (iterate with velocity and position, the noise seed).
# 7: several CAN buses: the REV helper's name carries the SPARK's bus ("SparkMax[1,3]"); followers follow on their bus.
# 8: NetworkTables on $SCRIMMAGE_NT_HOST when that is set (serveNetworkTables).
AGENT_VERSION = 8
# The fast-mode library (scrimmage/java/fastmode), published to a file Maven repository a vendordep points at.
# 0.5.0: WPILib 2027 (org.wpilib.*, Java 25).
FASTMODE_VERSION = "0.5.0"
FASTMODE_GROUP = "io.github.altainia.scrimmage"
FASTMODE_ARTIFACT = "scrimmage-fastmode"
VENDORDEP_UUID = "312a1138-d262-41fe-9cca-bc05120dfa6b"
VENDORDEP_MAVEN_DIR = "scrimmage-maven"
# The WPILib release a 2027 vendordep names (GradleRIO's wpi.wpilibVersion: <year>.<image>-<WPILib breaking>).
WPILIB_VERSION = "2027.1-1"


class JavaToolError(RuntimeError):
    pass


def _cache_dir() -> Path:
    """`$SCRIMMAGE_CACHE` itself, else java/ in settings.cache_dir()."""
    return cache_dir() if os.environ.get("SCRIMMAGE_CACHE") else cache_dir() / "java"


def _ensure_cache_dir() -> Path:
    d = _cache_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise JavaToolError(f"can't create the cache directory {d}: {e.strerror or e}. "
                            "Set SCRIMMAGE_CACHE to a writable directory.") from None
    return d


def _write_atomic(dest: Path, data: bytes) -> None:
    """Write via a temp file in the same directory, then rename, so no partial file ever sits at dest."""
    try:
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o644 & ~umask)  # mkstemp makes 0600
            os.replace(tmp, dest)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as e:
        raise JavaToolError(f"can't write {dest}: {e.strerror or e}") from None


def agent_jar_path() -> Path:
    return _cache_dir() / "scrimmage-agent.jar"


def agent_jar_version(jar: Path) -> int | None:
    """The Scrimmage-Agent-Version in a built agent jar's manifest (None if unreadable or absent: built before 2)."""
    try:
        with zipfile.ZipFile(jar) as z:
            mf = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    for line in mf.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "Scrimmage-Agent-Version":
            try:
                return int(value.strip())
            except ValueError:
                return None
    return None


def agent_missing_message(config_path, command: list[str], rev: bool = False) -> str | None:
    """Why a robot program command can't run: it goes through the scrimmage Gradle init script (a Java robot
    program) but the Java agent isn't built, or was built by an older scrimmage. None when the command isn't a
    Java one or the agent is current. `rev`: the config binds REV SPARKs, which only simulate through the agent."""
    if not any("scrimmage.init.gradle" in c for c in command):
        return None
    jar = agent_jar_path()
    if not jar.exists():
        if rev:
            return i18n.t("{config} runs a Java robot program with REV SPARKs (they only simulate through the "
                          "agent), but the scrimmage Java agent isn't built (missing {jar}): run "
                          "`{scrimmage_java_build}` (needs the WPILib JDK)", config=config_path, jar=jar,
                          scrimmage_java_build="scrimmage java build")
        return i18n.t("{config} runs a Java robot program, but the scrimmage Java agent isn't built (missing {jar}): "
                      "run `{scrimmage_java_build}` (needs the WPILib JDK)", config=config_path, jar=jar,
                      scrimmage_java_build="scrimmage java build")
    if agent_jar_version(jar) != AGENT_VERSION:
        if rev:
            return i18n.t("{config} runs a Java robot program with REV SPARKs (they only simulate through the "
                          "agent), but the scrimmage Java agent at {jar} is out of date (built by an older "
                          "scrimmage): run `{scrimmage_java_build}` (needs the WPILib JDK)", config=config_path,
                          jar=jar, scrimmage_java_build="scrimmage java build")
        return i18n.t("{config} runs a Java robot program, but the scrimmage Java agent at {jar} is out of date "
                      "(built by an older scrimmage): run `{scrimmage_java_build}` (needs the WPILib JDK)",
                      config=config_path, jar=jar, scrimmage_java_build="scrimmage java build")
    return None


# A Gradle build file's strings (kept: a URL's "//" isn't a comment) and comments (dropped).
_GRADLE_STRING_OR_COMMENT = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|//[^\n]*|/\*.*?\*/', re.S)
# A plugins block's `id "edu.wpi.first.GradleRIO"` (Groovy, either quote) or `id("edu.wpi.first.GradleRIO")` (Kotlin)
_GRADLERIO_2026_ID = re.compile(r'\bid\s*\(?\s*["\']edu\.wpi\.first\.GradleRIO["\']')


def wpilib_2026_build_file(folder) -> str | None:
    """The name of the folder's Gradle build file when its plugins block applies GradleRIO 2026 or earlier (plugin id
    edu.wpi.first.GradleRIO; 2027's is org.wpilib.GradleRIO), else None. Comments don't count."""
    for name in ("build.gradle", "build.gradle.kts"):
        try:
            text = (Path(folder) / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        code = _GRADLE_STRING_OR_COMMENT.sub(lambda m: m.group(1) or " ", text)
        return name if _GRADLERIO_2026_ID.search(code) else None
    return None


def vendordeps_2026(folder) -> list[str]:
    """The names of the folder's vendor libraries (vendordeps/*.json) for 2026 or earlier (their frcYear), in file
    name order: each needs its vendor's 2027 release. WPILib's own libraries (a name starting "WPILib") and files
    with no frcYear or that don't read are left out."""
    out = []
    for f in sorted((Path(folder) / "vendordeps").glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            year = int(str(d.get("frcYear", "")).strip()[:4])
        except (OSError, ValueError, AttributeError):
            continue
        name = str(d.get("name") or f.stem)
        if year <= 2026 and not name.startswith("WPILib"):
            out.append(name)
    return out


def vendor_note(folder) -> str:
    """" Its vendor libraries ...: ..." when the folder's project has 2026 vendor libraries (vendordeps_2026), else
    "": updating GradleRIO alone won't make such a project build."""
    names = vendordeps_2026(folder)
    if not names:
        return ""
    return " " + i18n.t("Its vendor libraries are for 2026 too ({names}): each needs its vendor's 2027 release.",
                        names=", ".join(names))


def java_project_problem(config_path, command: list[str], cwd) -> str | None:
    """Why a Java robot program command (one through the scrimmage Gradle init script) can't run on WPILib 2027, said
    before Gradle starts: the project is a WPILib 2026 one (GradleRIO's plugin id was edu.wpi.first.GradleRIO, which
    neither runs on JDK 25 nor speaks the 2027 simulation protocol), or the command names GradleRIO 2026's
    simulateJava task (2027 runs the robot with `run`). None when the command isn't a Java one or nothing is wrong."""
    if not any("scrimmage.init.gradle" in c for c in command):
        return None
    if name := wpilib_2026_build_file(cwd):
        return i18n.t("{config} runs a robot project for WPILib 2026 (its {build_gradle} uses the plugin "
                      "edu.wpi.first.GradleRIO), but scrimmage runs WPILib 2027 robot code: update the project "
                      "to WPILib 2027 (plugin org.wpilib.GradleRIO, Java 25)", config=config_path,
                      build_gradle=name) + vendor_note(cwd)
    if "simulateJava" in command:
        return i18n.t("{config} starts the robot with GradleRIO's {simulate_java} task, which WPILib 2027 removed: "
                      "use `{run}` instead in {robot_program_table} command", config=config_path,
                      simulate_java="simulateJava", run="run", robot_program_table="[robot_program]")
    return None


def asm_jar_path() -> Path:
    return _cache_dir() / f"asm-{ASM_VERSION}.jar"


def init_script_path() -> Path:
    return JAVA_DIR / "scrimmage.init.gradle"


def _tool(jdk: Path, name: str) -> Path:
    """A JDK tool's file: bin/<name>, with .exe on Windows."""
    return jdk / "bin" / (name + ".exe" if sys.platform == "win32" else name)


def _is_jdk(p: Path) -> bool:
    return all(_tool(p, t).exists() for t in ("java", "javac", "jar"))


def _jdk_major(p: Path) -> int | None:
    """The Java feature version in a JDK's `release` file (JAVA_VERSION="25.0.5.1" -> 25; "1.8.0_402" -> 8), or None
    when it can't be read."""
    try:
        text = (p / "release").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "JAVA_VERSION":
            parts = value.strip().strip('"').split(".")
            try:
                return int(parts[1]) if parts[0] == "1" and len(parts) > 1 else int(parts[0])
            except ValueError:
                return None
    return None


def _wpilib_year(p: str) -> int:
    """The year folder a WPILib JDK sits in (.../wpilib/2027/jdk -> 2027), 0 if it isn't a number."""
    try:
        return int(Path(p).parent.name)
    except ValueError:
        return 0


def find_jdk() -> Path:
    """A JDK that builds WPILib 2027 robot code (Java 25 or later): JAVA_HOME if it is one, else the newest WPILib
    year's JDK wherever the installer put it."""
    tried, too_old = [], []

    def usable(p: Path, label: str) -> bool:
        tried.append(label)
        if not _is_jdk(p):
            return False
        major = _jdk_major(p)
        if major is None:
            too_old.append(f"{p} has no readable release file, so its Java version is unknown")
            return False
        if major < JDK_MAJOR:
            too_old.append(f"{p} is Java {major}")
            return False
        return True

    home = os.environ.get("JAVA_HOME")
    if home and usable(Path(home), f"JAVA_HOME={home}"):
        return Path(home)
    if sys.platform == "win32":
        globs = [WPILIB_GLOB, WINDOWS_WPILIB_GLOB]
    elif sys.platform.startswith("linux"):
        globs = [XDG_WPILIB_GLOB, WPILIB_GLOB]
    else:
        globs = [WPILIB_GLOB]
    found = [c for pattern in globs for c in glob.glob(pattern)]
    for cand in sorted(found, key=_wpilib_year, reverse=True):  # newest WPILib year first
        if usable(Path(cand), cand):
            return Path(cand)
    tried.extend(g for g in globs if g not in tried)
    old = (" (" + "; ".join(too_old) + ")") if too_old else ""
    raise JavaToolError(f"no JDK {JDK_MAJOR} found (looked at: {', '.join(tried)}){old}. Install WPILib 2027 "
                        f"(https://docs.wpilib.org), or set JAVA_HOME to a JDK {JDK_MAJOR}.")


def _download_asm() -> bytes:
    """ASM's bytes from Maven Central, trying again after a wait when it is busy (429 or a 5xx)."""
    for wait in (*ASM_RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(ASM_URL, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if wait is None or e.code not in _RETRY_CODES:
                raise
            after = (e.headers.get("Retry-After") or "") if e.headers is not None else ""
            try:
                pause = max(0, min(int(after), ASM_RETRY_MAX_WAIT))   # seconds; an HTTP date or the like: our own wait
            except ValueError:
                pause = wait
            log.info("Maven Central answered %s; trying again in %s s", e.code, pause)
            time.sleep(pause)
    raise AssertionError("unreachable")


def _fetch_asm() -> Path:
    _ensure_cache_dir()
    dest = asm_jar_path()
    try:
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == ASM_SHA256:
            return dest
    except OSError:
        pass  # unreadable cached copy: fetch a fresh one
    try:
        data = _download_asm()
    except (OSError, ValueError, http.client.HTTPException) as e:  # URLError/HTTPError/TimeoutError are OSErrors
        raise JavaToolError(f"could not download ASM from {ASM_URL}: {getattr(e, 'reason', None) or e}. "
                            f"Check your network, or place {dest.name} at {dest}") from None
    digest = hashlib.sha256(data).hexdigest()
    if digest != ASM_SHA256:
        raise JavaToolError(f"downloaded ASM has sha256 {digest}, expected {ASM_SHA256}")
    _write_atomic(dest, data)
    return dest


def build_agent(jdk: Path | None = None) -> Path:
    """Compile the agent against ASM and write the jar (with a Class-Path to ASM beside it) to the cache."""
    jdk = jdk or find_jdk()
    asm = _fetch_asm()
    src = sorted((JAVA_DIR / "agent" / "src").rglob("*.java"))
    with tempfile.TemporaryDirectory() as tmp:
        classes = Path(tmp) / "classes"
        classes.mkdir()
        _run([str(_tool(jdk, "javac")), "--release", "17", "-cp", str(asm), "-d", str(classes), *map(str, src)])
        mf = Path(tmp) / "MANIFEST.MF"
        mf.write_text(f"Premain-Class: scrimmage.agent.ScrimmageAgent\nClass-Path: {asm.name}\n"
                      f"Scrimmage-Agent-Version: {AGENT_VERSION}\n", encoding="utf-8")
        built = Path(tmp) / "agent.jar"
        _run([str(_tool(jdk, "jar")), "cfm", str(built), str(mf), "-C", str(classes), "."])
        out = agent_jar_path()
        _write_atomic(out, built.read_bytes())
    return out


def fastmode_maven_path() -> Path:
    return _cache_dir() / "fastmode-maven"


def _fastmode_published(repo: Path) -> Path:
    return repo.joinpath(*FASTMODE_GROUP.split("."), FASTMODE_ARTIFACT, FASTMODE_VERSION)


def build_fastmode(jdk: Path | None = None) -> Path:
    """Build the fast-mode library and publish it as a file Maven repository in the cache; returns that folder.
    Gradle runs on a temporary copy of the project, so an installed scrimmage's own files are never written."""
    jdk = jdk or find_jdk()
    _ensure_cache_dir()
    out = fastmode_maven_path()
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "fastmode"
        shutil.copytree(JAVA_DIR / "fastmode", proj, ignore=shutil.ignore_patterns("build", ".gradle"))
        repo = Path(tmp) / "repo"
        # Windows: gradlew.bat (Git's sh, if there is one, hands Windows' Java a classpath it can't read)
        wrapper = [str(proj / "gradlew.bat")] if sys.platform == "win32" else ["sh", str(proj / "gradlew")]
        _run([*wrapper, "--no-daemon", "-q", "-p", str(proj), "publish",
              f"-PlibVersion={FASTMODE_VERSION}", f"-PpublishDir={repo}"],
             env={**os.environ, "JAVA_HOME": str(jdk)})
        if not _fastmode_published(repo).is_dir():
            raise JavaToolError(f"gradlew publish wrote nothing to {_fastmode_published(repo)}")
        try:
            _replace_dir(repo, out)
        except OSError as e:
            raise JavaToolError(f"can't write {out}: {e.strerror or e}") from None
    return out


def _replace_dir(src: Path, dest: Path) -> None:
    """Make `dest` a copy of `src`. The copy is made beside it first, so a failed copy leaves `dest` as it was."""
    new, old = dest.with_name(f".{dest.name}.new"), dest.with_name(f".{dest.name}.old")
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    try:
        shutil.copytree(src, new)
    except OSError:
        shutil.rmtree(new, ignore_errors=True)
        raise
    if dest.exists():
        dest.rename(old)
    new.rename(dest)
    shutil.rmtree(old, ignore_errors=True)


def vendordep_json() -> dict:
    """The WPILib vendordep for the fast-mode library. Its Maven repository is a folder committed in the robot
    project (`mavenUrls` is relative: GradleRIO registers it as a Gradle Maven repository, which Gradle resolves
    against the project folder), so no computer needs scrimmage installed to build the robot."""
    return {
        "fileName": "Scrimmage.json",
        "name": "Scrimmage",
        "version": FASTMODE_VERSION,
        "uuid": VENDORDEP_UUID,
        "wpilibVersion": WPILIB_VERSION,
        "mavenUrls": [VENDORDEP_MAVEN_DIR],
        "jsonUrl": "",
        "javaDependencies": [{"groupId": FASTMODE_GROUP, "artifactId": FASTMODE_ARTIFACT,
                              "version": FASTMODE_VERSION}],
        "jniDependencies": [],
        "cppDependencies": [],
    }


def write_vendordep(project: Path) -> Path:
    """Copy the built library's Maven repository into `<project>/scrimmage-maven/` (replacing any older copy) and
    write `<project>/vendordeps/Scrimmage.json`; returns the JSON's path."""
    project = Path(project)
    src = fastmode_maven_path()
    if not _fastmode_published(src).is_dir():
        raise JavaToolError(f"the fast-mode library {FASTMODE_VERSION} isn't built (missing "
                            f"{_fastmode_published(src)}): run `scrimmage java build` (needs the WPILib JDK)")
    if not project.is_dir():
        raise JavaToolError(f"{project} isn't a robot project folder")
    if not any((project / f).is_file() for f in ("build.gradle", "build.gradle.kts")):
        raise JavaToolError(f"{project} isn't a GradleRIO robot project (no build.gradle): give the folder that "
                            "holds your robot's build.gradle")
    dest = project / VENDORDEP_MAVEN_DIR
    out = project / "vendordeps" / "Scrimmage.json"
    try:
        _replace_dir(src, dest)
        out.parent.mkdir(exist_ok=True)
        # Two-space indent: what WPILib's Spotless setup (gson, 2 spaces) formats it to, so a build leaves it alone.
        out.write_text(json.dumps(vendordep_json(), indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        raise JavaToolError(f"can't write the vendordep into {project}: {e.strerror or e}") from None
    return out


def _run(cmd: list[str], env: dict | None = None) -> None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    except OSError as e:
        raise JavaToolError(f"can't run {cmd[0]}: {e.strerror or e}") from None
    if r.returncode != 0:
        raise JavaToolError(f"{Path(cmd[0]).name} failed:\n{r.stdout}{r.stderr}")
