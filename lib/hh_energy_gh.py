"""Talking to the Grasshopper definition running in Rhino.Inside.

Nothing here is kept between button clicks (pyRevit rocket mode reuses this
module): Grasshopper, its documents and components are looked up on every
call, since the user can close and reopen them at any time.
"""
import os

import clr
from System import AppDomain

import hh_energy_busy

# Rhino unit system name -> (feet to model units, label). Same table as
# CFG_Units in Grasshopper; Revit lengths are always feet.
UNIT_TABLE = [
    ("Meters", 0.3048, "m"),
    ("Feet", 1.0, "ft"),
    ("Millimeters", 304.8, "mm"),
    ("Centimeters", 30.48, "cm"),
    ("Inches", 12.0, "in"),
]


def _loaded_assembly(name):
    for assembly in AppDomain.CurrentDomain.GetAssemblies():
        if assembly.GetName().Name == name:
            return assembly
    return None


def _import(assembly_name, module_name):
    # Referencing the copy Rhino.Inside already loaded avoids picking up a
    # different version from disk.
    assembly = _loaded_assembly(assembly_name)
    if assembly is None:
        return None
    clr.AddReference(assembly)
    return __import__(module_name)


def grasshopper():
    """The Grasshopper module, or None while Rhino.Inside/Grasshopper isn't running."""
    return _import("Grasshopper", "Grasshopper")


def _rhino_doc():
    """(Rhino module, active Rhino document), or (None, None) before
    Rhino.Inside has started."""
    rhino = _import("RhinoCommon", "Rhino")
    if rhino is None:
        return None, None
    try:
        return rhino, rhino.RhinoDoc.ActiveDoc
    except Exception:
        return rhino, None


def rhino_running():
    return _rhino_doc()[1] is not None


def open_definition(path):
    """Load Grasshopper if needed and open the definition at path with the
    editor hidden, unless it's already open. Returns (Grasshopper module,
    the definition's document)."""
    rhino, rhino_doc = _rhino_doc()
    if rhino_doc is None:
        raise RuntimeError("Rhino.Inside isn't running.")
    # Grasshopper's scripting interface loads the plug-in on first use.
    editor = rhino.RhinoApp.GetPlugInObject("Grasshopper")
    if editor is None:
        raise RuntimeError("Grasshopper isn't available in this Rhino.")
    gh = grasshopper()
    target = os.path.normcase(os.path.abspath(path))

    def find_open():
        for gh_doc in (gh.Instances.DocumentServer if gh is not None else []):
            if gh_doc.FilePath and os.path.normcase(os.path.abspath(gh_doc.FilePath)) == target:
                return gh_doc
        return None
    found = find_open()
    if found is None:
        editor.LoadEditor()
        gh = grasshopper()
        editor.OpenDocument(path)
        found = find_open()
    try:
        editor.HideEditor()
    except Exception:
        pass
    if found is None:
        raise RuntimeError("Grasshopper didn't open {}".format(path))
    return gh, found


def show_rhino_window():
    """Bring up the Rhino window, which Rhino.Inside starts hidden. Uses
    Rhino.Inside's own switch (Rhinoceros.Exposed, what its Rhino button
    sets), else its ShowAsync. True if one of them ran."""
    from System import Type
    from System.Reflection import BindingFlags
    assembly = _loaded_assembly("RhinoInside.Revit")
    if assembly is None:
        return False
    flags = BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic
    candidates = [assembly.GetType("RhinoInside.Revit.Rhinoceros")]
    try:
        candidates.extend(assembly.GetTypes())
    except Exception:
        pass
    for kind in candidates:
        try:
            exposed = kind.GetProperty("Exposed", flags) if kind is not None else None
        except Exception:
            continue
        if (exposed is not None and exposed.CanWrite
                and exposed.PropertyType.FullName == "System.Boolean"):
            exposed.SetValue(None, True, None)
            return True
    for kind in candidates:
        try:
            show = (kind.GetMethod("ShowAsync", flags, None, Type.EmptyTypes, None)
                    if kind is not None else None)
        except Exception:
            continue
        if show is not None:
            show.Invoke(None, None)
            return True
    return False


def output_values(component, name):
    """Every value on a component output, as plain values."""
    for param in component.Params.Output:
        if param.Name == name or param.NickName == name:
            return [getattr(goo, "Value", goo) for goo in param.VolatileData.AllData(True)]
    return []


def rhino_units():
    """(feet to model units, label) for the active Rhino document, matching
    CFG_Units, or None if Rhino isn't running."""
    rhino, doc = _rhino_doc()
    if doc is None:
        return None
    system = str(doc.ModelUnitSystem)
    for name, factor, label in UNIT_TABLE:
        if system == name:
            return factor, label
    return 0.3048, "m"


def find_components(gh, nickname):
    """[(document, component)] for every component with this nickname in the
    open Grasshopper documents."""
    found = []
    for gh_doc in gh.Instances.DocumentServer:
        for obj in gh_doc.Objects:
            if getattr(obj, "NickName", None) == nickname:
                found.append((gh_doc, obj))
    return found


def input_value(component, name):
    """First value on a component input, as a plain value, or None."""
    for param in component.Params.Input:
        if param.Name != name and param.NickName != name:
            continue
        for goo in param.VolatileData.AllData(True):
            value = getattr(goo, "Value", None)
            if value is not None:
                return value
    return None


def _queued(gh, gh_doc):
    blank = gh.Kernel.GH_SolutionPhase.Blank
    return [obj for obj in gh_doc.Objects
            if isinstance(obj, gh.Kernel.IGH_ActiveObject) and obj.Phase == blank]


def expire_and_solve(gh, gh_doc, components, message="Updating Grasshopper geometry..."):
    """Expire components and recompute everything downstream of them while a
    progress window shows (no window when message is None, for quick
    solves). Rhino.Inside keeps the document disabled, which makes it ignore
    solves, so it is enabled for this one and then restored. Returns how
    many components were recomputed."""
    if not gh.Kernel.GH_Document.EnableSolutions:
        raise RuntimeError("The Grasshopper solver is disabled (Solution > Disable Solver).")
    blank = gh.Kernel.GH_SolutionPhase.Blank
    was_enabled = gh_doc.Enabled
    gh_doc.Enabled = True
    try:
        for component in components:
            component.ExpireSolution(False)
        to_solve = _queued(gh, gh_doc)

        busy_phases = (gh.Kernel.GH_SolutionPhase.Computing, gh.Kernel.GH_SolutionPhase.Collected)

        def progress():
            done = sum(1 for obj in to_solve if obj.Phase != blank)
            # The component being computed now, so a long script doesn't look
            # like a hang.
            running = next((obj for obj in to_solve if obj.Phase in busy_phases), None)
            label = (running.NickName or running.Name) if running is not None else None
            return done, len(to_solve), label

        if message is None:
            gh_doc.NewSolution(False)
        else:
            with hh_energy_busy.BusyWindow("HH Energy", message, progress):
                gh_doc.NewSolution(False)
    finally:
        gh_doc.Enabled = was_enabled
    return len(to_solve)
