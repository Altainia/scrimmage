"""Tests that wait on a later piece of the WPILib 2027 port say so by name: a vendor library's 2027 release (P5+),
Java (P3) or the FRC Driver Station 2027 protocol (P4). None skips merely because a vendor module won't import."""

import re
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
VENDORS = "REV|CTRE Phoenix 6|Grapple|PhotonVision|Studica|AdvantageKit|PathPlanner"
REASON = re.compile(rf"waiting for ({VENDORS})'s WPILib 2027 release|Java moves to WPILib 2027 in P3"
                    r"|the FRC Driver Station 2027 protocol comes in P4")
VENDOR_IMPORT = re.compile(r"""importorskip\(["'](rev|phoenix6|libgrapplefrc|photonlibpy)["']\)""")


def test_every_vendor_test_names_its_wait():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-p", "no:randomly",
                        "-m", "vendor or java or real_ds", f"--ignore={Path(__file__).as_posix()}", str(TESTS)],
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
