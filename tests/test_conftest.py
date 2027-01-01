"""What tests/conftest.py sets up for every test run."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_a_child_python_imports_this_checkouts_scrimmage(tmp_path):
    """The `scrimmage edit` servers the browser tests start (`python -m scrimmage` in a temp folder) run this
    checkout's code even when pytest was started without PYTHONPATH and the venv's editable install is another
    checkout's: otherwise the page is another version's and a test fails on a control it doesn't have (issue #357)."""
    found = subprocess.run([sys.executable, "-c", "import scrimmage; print(scrimmage.__file__)"], cwd=tmp_path,
                           capture_output=True, text=True, check=True).stdout.strip()
    assert Path(found).resolve() == ROOT / "scrimmage" / "__init__.py"
