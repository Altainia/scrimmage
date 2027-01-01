# Scrimmage workbench. Qt is imported lazily, inside the command, so this file loads headless too.
# FreeCAD 1.1 runs this file with exec() inside one of its own functions: names set at the top level here are not
# visible inside the classes below, so each method imports what it needs (tests/test_freecad_tools.py loads it
# the same way).
import FreeCADGui


class ScrimmageWorkbench(FreeCADGui.Workbench):
    MenuText = "Scrimmage"
    ToolTip = "Export mechanisms to scrimmage part folders"

    def __init__(self):
        from scrimmage_part import command
        self.__class__.Icon = command.icon()

    def Initialize(self):
        import FreeCADGui
        from scrimmage_part import command
        FreeCADGui.addCommand("Scrimmage_Part", command.PartCommand())
        self.appendToolbar("scrimmage", ["Scrimmage_Part"])
        self.appendMenu("scrimmage", ["Scrimmage_Part"])

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ScrimmageWorkbench())
