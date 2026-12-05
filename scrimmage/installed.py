"""Whether this Scrimmage is an installed copy: the Windows installer's `app\\` folder, which it marks with
INSTALLED_BY_SETUP beside the `scrimmage` package. An installed copy has no git checkout and its Python is the
installer's, so a message that would tell a student to `pip install` something or `git pull` says what to do there
instead (how_to_get); a checkout keeps its own steps."""

from __future__ import annotations

from pathlib import Path

from . import i18n

MARKER = "INSTALLED_BY_SETUP"


def _root() -> Path:
    """The folder holding the `scrimmage` package: a checkout, or the installer's `app\\`."""
    return Path(__file__).resolve().parent.parent


def is_installed() -> bool:
    return (_root() / MARKER).is_file()


def how_to_get(what: str) -> str | None:
    """What an installed copy says to get `what` ("scrimmage": anything Scrimmage itself carries; "robot code":
    RobotPy, NetworkTables, the lockstep add-on), in the Language setting; None in a checkout, whose message keeps
    its own command."""
    if what not in ("scrimmage", "robot code"):
        raise ValueError(f"how_to_get: {what!r}")
    if not is_installed():
        return None
    if what == "robot code":
        return i18n.t("run the Scrimmage installer and tick Robot code")
    return i18n.t("run the newest Scrimmage installer")
