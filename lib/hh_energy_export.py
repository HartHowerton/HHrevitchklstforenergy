"""Export: run CFG_Export in the Grasshopper definition once, with the
building silhouette taken from the Revit zones.

CFG_Export does the export itself (it reads the HH_ENERGY layers CFG_Bake
keeps up to date and writes <model>_geometry_export.json). This module
supplies its two inputs:

    _silhouette - the combined outline of every zone, made the way
                  CFG_Footprint makes it (Rhino's region boolean, which
                  copes with the coincident edges of shared walls), keeping
                  each building's outer outline only. Left alone when the
                  input is wired in Grasshopper.
    _run        - switched on for one solve, then off again, so the export
                  doesn't repeat every time the definition recomputes.
"""
from System import Array
from System.Collections.Generic import List

import hh_energy_gh

EXPORT_NICKNAME = "CFG_Export"
RUN_INPUT = "_run"
SILHOUETTE_INPUT = "_silhouette"
STATUS_OUTPUT = "out"


def _input(component, name):
    for param in component.Params.Input:
        if param.Name == name or param.NickName == name:
            return param
    return None


def footprint_curves(zones):
    """Rhino curves of the building outline(s) in plan, model units: every
    zone's outer boundary combined, one closed outline per building, without
    courtyard loops. zones come from hh_energy_zones.collect_zones in model
    units."""
    rhino = hh_energy_gh._import("RhinoCommon", "Rhino")
    rg = rhino.Geometry
    tol = rhino.RhinoDoc.ActiveDoc.ModelAbsoluteTolerance
    curves = List[rg.Curve]()
    for zone in zones:
        pts = List[rg.Point3d]([rg.Point3d(p[0], p[1], 0.0) for p in zone["curve"]])
        if pts.Count >= 4:
            curves.Add(rg.PolylineCurve(pts))
    if curves.Count == 0:
        return []
    regions = rg.Curve.CreateBooleanRegions(curves, rg.Plane.WorldXY, True, tol)
    if regions is None:
        return []
    outlines = []
    try:
        for i in range(regions.RegionCount):
            loops = [c for c in regions.RegionCurves(i) if c is not None]
            if loops:
                # The outer boundary is the loop enclosing the most area.
                outlines.append(max(loops, key=lambda c: _area(rg, c)))
    finally:
        regions.Dispose()
    return outlines


def _area(rg, curve):
    amp = rg.AreaMassProperties.Compute(curve)
    return amp.Area if amp else 0.0


EXPORTED_PREFIX = "Exported to:"


class ExportResult(object):
    """CFG_Export's status. The out output carries everything the script
    printed, so warnings can come before the "Exported to:" line that marks
    a successful export; that line is found wherever it is."""

    def __init__(self, status, silhouette_note):
        self.status = status or ""
        self.silhouette_note = silhouette_note
        self._lines = [line.strip() for line in self.status.splitlines()]
        self._at = next((k for k, line in enumerate(self._lines)
                         if line.startswith(EXPORTED_PREFIX)), None)

    @property
    def ok(self):
        return self._at is not None

    @property
    def path(self):
        return self._lines[self._at][len(EXPORTED_PREFIX):].strip() if self.ok else None

    @property
    def summary(self):
        """The counts after the "Exported to:" line."""
        return "\n".join(line for line in self._lines[self._at + 1:] if line) if self.ok else ""

    @property
    def notes(self):
        """Anything CFG_Export printed before the "Exported to:" line."""
        return [line for line in self._lines[:self._at] if line] if self.ok else []


def _clear_persistent(param):
    """Empty a parameter's stored (internalised) values. SetPersistentData
    alone isn't enough here: an outline left stored on _silhouette, e.g. by
    saving the .gh after an export, was exported along with the next
    building's outlines."""
    data = getattr(param, "PersistentData", None)
    if data is not None:
        data.Clear()
    elif hasattr(param, "ClearPersistentData"):
        param.ClearPersistentData()


def _set_run(gh, param, value):
    """Set _run, through a Boolean Toggle wired to it or directly when it's
    unwired. Returns the object to expire, or raises when it can't."""
    if param.SourceCount == 0:
        param.SetPersistentData(Array[object]([value]))
        return param
    source = param.Sources[0]
    if param.SourceCount == 1 and type(source).__name__ == "GH_BooleanToggle":
        source.Value = value
        return source
    raise RuntimeError(
        "CFG_Export's _run input is wired to something the plugin can't switch (a Button?). "
        "Replace it with a Boolean Toggle, or disconnect it.")


def run(gh, zones):
    """Export once. Returns an ExportResult; raises with a readable message
    when the definition isn't ready."""
    found = hh_energy_gh.find_components(gh, EXPORT_NICKNAME)
    if not found:
        raise RuntimeError("No component nicknamed {} in the open definition.".format(EXPORT_NICKNAME))
    gh_doc, component = found[0]
    run_param = _input(component, RUN_INPUT)
    if run_param is None:
        raise RuntimeError("{} has no {} input.".format(EXPORT_NICKNAME, RUN_INPUT))

    silhouette_param = _input(component, SILHOUETTE_INPUT)
    if silhouette_param is None:
        note = "CFG_Export has no _silhouette input; exported without a site outline."
    elif silhouette_param.SourceCount > 0:
        note = "Used the silhouette wired into CFG_Export in Grasshopper."
    else:
        outlines = footprint_curves(zones)
        # Clear first (even with no outlines), so only this export's zones
        # are ever sent.
        _clear_persistent(silhouette_param)
        if outlines:
            silhouette_param.SetPersistentData(Array[object](outlines))
        note = "Silhouette: {} building outline(s) from the zones.".format(len(outlines))
    plugin_silhouette = silhouette_param is not None and silhouette_param.SourceCount == 0

    switch = _set_run(gh, run_param, True)
    try:
        hh_energy_gh.expire_and_solve(gh, gh_doc, [switch, component], "Exporting geometry...")
        status = hh_energy_gh.output_values(component, STATUS_OUTPUT)
    finally:
        # Off again, and recompute just CFG_Export, so a later solve can't
        # export again with a stale True.
        switch = _set_run(gh, run_param, False)
        # Don't leave this building's outline stored on _silhouette, where
        # saving the .gh would carry it into the next project's export.
        if plugin_silhouette:
            _clear_persistent(silhouette_param)
        hh_energy_gh.expire_and_solve(gh, gh_doc, [switch], None)
    return ExportResult(str(status[0]) if status else "", note)
