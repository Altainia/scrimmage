"""The Scrimmage_Part command (registered by the workbench in InitGui.py). Kept here, in a real module, because
FreeCAD runs InitGui.py with exec() inside one of its own functions, so that file's top-level names aren't visible
to its classes. Qt and the exporter load only when the command runs."""

import os

from . import addon_dir


def icon() -> str:
    """The add-on's icon (icons/scrimmage.svg in the add-on folder)."""
    return os.path.join(addon_dir(), "icons", "scrimmage.svg")


class PartCommand:
    def GetResources(self):
        return {"MenuText": "scrimmage part", "ToolTip": "Export the active Assembly to a scrimmage part folder",
                "Pixmap": icon()}

    def IsActive(self):
        import FreeCAD
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        from . import panel                         # lazily: Qt and the exporter load only when the command runs
        panel.show()
