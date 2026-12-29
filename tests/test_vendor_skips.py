"""Tests that wait on a later piece of the WPILib 2027 port say so by name: a vendor library's 2027 release (P5+) or
the FRC Driver Station 2027 link, which is checked by hand. None skips merely because a vendor module won't import."""

import os
import re
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
VENDORS = "REV|CTRE Phoenix 6|Grapple|PhotonVision|Studica|AdvantageKit|PathPlanner"
REASON = re.compile(rf"waiting for ({VENDORS})'s WPILib 2027 release"
                    r"|the FRC Driver Station 2027 link is checked by hand "
                    r"\(its protocol is in mrclib, which isn.t published\)")
VENDOR_IMPORT = re.compile(r"""importorskip\(["'](rev|phoenix6|navx|libgrapplefrc|photonlibpy)["']\)""")


def test_every_vendor_test_names_its_wait():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-p", "no:randomly",
                        "-m", "vendor or real_ds", f"--ignore={Path(__file__).as_posix()}", str(TESTS)],
                       capture_output=True, text=True, cwd=ROOT, timeout=900)
    skips = re.findall(r"^SKIPPED \[\d+\] \S+: (.*)$", r.stdout, re.M)
    assert skips, r.stdout[-3000:]
    assert [s for s in skips if not REASON.fullmatch(s)] == [], r.stdout[-3000:]
    summary = r.stdout.strip().splitlines()[-1]
    assert " passed" not in summary and " failed" not in summary and " error" not in summary, r.stdout[-3000:]


def test_no_test_waits_on_a_vendor_import():
    """A vendor test is marked vendor(name) rather than skipped by an import that fails for every reason alike."""
    found = [f"{p.name}: {m.group(0)}" for p in sorted(TESTS.glob("test_*.py"))
             for m in VENDOR_IMPORT.finditer(p.read_text(encoding="utf-8"))]
    assert found == []


def test_no_waiting_test_has_a_skipif_of_its_own():
    """pytest reports a test's skipif before the wait the conftest adds, so on a platform where the skipif holds (no
    taskset on Windows) the run says that instead of the wait. A waiting test keeps such a check in its body."""
    code = (
        "import pytest\n"
        "class P:\n"
        "    def pytest_collection_modifyitems(self, items):\n"
        "        for it in items:\n"
        "            wait = it.get_closest_marker('vendor') or 'real_ds' in it.keywords\n"
        "            if wait and any(True for _ in it.iter_markers('skipif')):\n"
        "                print('HIT', it.nodeid)\n"
        "pytest.main(['--collect-only', '-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', 'tests'], plugins=[P()])\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert "tests/test_vendor_skips.py::test_no_waiting_test_has_a_skipif_of_its_own" in r.stdout, r.stdout[-2000:]
    assert [line for line in r.stdout.splitlines() if line.startswith("HIT")] == []


def test_scrimmage_skip_java_skips_the_java_tests_by_name():
    """CI's shards leave the Java tests to the java jobs (SCRIMMAGE_SKIP_JAVA=1), as can a computer without WPILib
    2027's JDK; a Java test that waits for a vendor still names the vendor."""
    env = {**os.environ, "SCRIMMAGE_SKIP_JAVA": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-p", "no:randomly",
                        "-m", "java", str(TESTS / "test_java_tools.py"), str(TESTS / "test_rev_e2e.py"),
                        str(TESTS / "test_java_e2e.py")],
                       capture_output=True, text=True, cwd=ROOT, env=env, timeout=300)
    skips = re.findall(r"^SKIPPED \[\d+\] (\S+): (.*)$", r.stdout, re.M)
    reasons = {reason for _, reason in skips}
    assert "SCRIMMAGE_SKIP_JAVA=1" in reasons and "waiting for PathPlanner's WPILib 2027 release" in reasons, r.stdout
    assert all(REASON.fullmatch(reason) or reason == "SCRIMMAGE_SKIP_JAVA=1" for reason in reasons), r.stdout
    # REVLib's and Phoenix 6's 2027 releases are out: their tests skip on SKIP_JAVA alone
    assert any("test_rev_e2e" in where for where, _ in skips), r.stdout
    assert any("test_java_e2e" in where and reason == "SCRIMMAGE_SKIP_JAVA=1" for where, reason in skips), r.stdout
    summary = r.stdout.strip().splitlines()[-1]
    assert " passed" not in summary and " failed" not in summary and " error" not in summary, r.stdout[-3000:]
