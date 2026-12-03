"""Print degrees of freedom and constraints for assemblies, via a running Inventor.

Usage: python tools/inventor_dof_survey.py ROOT FILE...
FILE paths are relative to ROOT. Inventor must already be open (a hidden start
fails on the licence prompt). Nothing is saved; documents we open are closed
without saving.
"""
import os
import sys

import pythoncom
import win32com.client
from win32com.client import CastTo


def attach():
    o = pythoncom.GetActiveObject("Inventor.Application")
    return win32com.client.gencache.EnsureDispatch(o.QueryInterface(pythoncom.IID_IDispatch))


def vec_str(v):
    try:
        return "(%.3f, %.3f, %.3f)" % (v.X, v.Y, v.Z)
    except Exception:
        return str(v)


def dof(occ):
    """Return (transCount, [vectors], rotCount, [vectors]) or an error string."""
    try:
        r = occ.GetDegreesOfFreedom()
    except Exception as e:
        return "error: %s" % e
    # makepy returns out-params as a tuple: (tc, tv, rc, rv, center)
    try:
        tc, tv, rc, rv = r[0], r[1], r[2], r[3]
        return tc, list(tv) if tv else [], rc, list(rv) if rv else []
    except Exception:
        return "unparsed: %r" % (r,)


def occ_name(o):
    try:
        return o.Name
    except Exception:
        return "?"


def walk(occs, depth, out):
    for occ in occs:
        pad = "  " * depth
        d = dof(occ)
        if isinstance(d, str):
            out.append("%s%s  DOF %s" % (pad, occ_name(occ), d))
        else:
            tc, tv, rc, rv = d
            out.append("%s%s  grounded=%s transDOF=%s %s rotDOF=%s %s" % (
                pad, occ_name(occ), occ.Grounded, tc,
                [vec_str(v) for v in tv], rc, [vec_str(v) for v in rv]))
        try:
            if occ.DefinitionDocumentType == win32com.client.constants.kAssemblyDocumentObject:
                sub = CastTo(occ.Definition, "AssemblyComponentDefinition")
                constraints(sub, depth + 1, out)
                walk(sub.Occurrences, depth + 1, out)
        except Exception as e:
            out.append("%s  (sub-assembly error: %s)" % (pad, e))


def type_name(c):
    """Name of the constraint's ObjectTypeEnum value, e.g. kMateConstraintObject."""
    try:
        t = c.Type
        for k, v in win32com.client.constants.__dicts__[0].items():
            if v == t and k.endswith("ConstraintObject"):
                return k
        return "type=%s" % t
    except Exception as e:
        return "type? %s" % e


def same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def constraints(acd, depth, out):
    pad = "  " * depth
    for c in acd.Constraints:
        try:
            one = c.OccurrenceOne.Name if c.OccurrenceOne else None
        except Exception:
            one = None
        try:
            two = c.OccurrenceTwo.Name if c.OccurrenceTwo else None
        except Exception:
            two = None
        extra = ""
        for attr in ("Offset", "Angle", "Distance"):
            try:
                extra += " %s=%s" % (attr, getattr(c, attr).Value)
            except Exception:
                pass
        out.append("%sCONSTRAINT %s [%s] %s <-> %s%s" % (
            pad, c.Name, type_name(c), one, two, extra))


def survey(app, root, rel):
    path = os.path.join(root, rel)
    print("=" * 70)
    print(rel)
    doc = None
    opened_by_us = False
    try:
        for d in app.Documents:
            if same_path(d.FullFileName, path):
                doc = CastTo(d, "AssemblyDocument")
                print("(already open in Inventor: left open)")
                break
        if doc is None:
            doc = CastTo(app.Documents.Open(path, False), "AssemblyDocument")
            opened_by_us = True
        acd = doc.ComponentDefinition
        print("occurrences (top level): %d" % acd.Occurrences.Count)
        out = []
        constraints(acd, 0, out)
        walk(acd.Occurrences, 0, out)
        print("\n".join(out))
    except Exception as e:
        print("ERROR: %s" % e)
    finally:
        if doc is not None and opened_by_us:
            doc.Close(True)  # skip save; never close what we did not open


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    root, files = sys.argv[1], sys.argv[2:]
    app = attach()
    old = app.SilentOperation
    app.SilentOperation = True
    try:
        for f in files:
            survey(app, root, f)
    finally:
        app.SilentOperation = old
    return 0


if __name__ == "__main__":
    sys.exit(main())
