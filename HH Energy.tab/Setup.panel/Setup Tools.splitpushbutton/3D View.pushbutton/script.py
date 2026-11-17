"""Creates or updates the HH Energy 3D view (at coarse detail) and opens it. It shows the building, with the apertures list in cyan and the shades list in orange: what is coloured is what Load Geometry sends to Grasshopper. The lists start from exterior windows, glazed doors and curtain walls, and from roofs, and keep your edits after that. Shift-click to fill both lists again from those rules."""
from pyrevit import revit, forms, script
import hh_energy

doc = revit.doc
reset = __shiftclick__  # noqa: F821 (set by pyRevit)
if reset and not forms.alert(
        "Fill {} and {} again from the starting rules? Everything added or removed by "
        "hand is lost.".format(hh_energy.APERTURE_SET, hh_energy.SHADE_SET),
        yes=True, no=True):
    script.exit()

try:
    with revit.Transaction("HH Energy: 3D View"):
        views = hh_energy.ensure_3d_views(doc, reset=reset)
except Exception as error:
    forms.alert("HH Energy 3D view failed, nothing was changed.\n\n{}".format(error), exitscript=True)

revit.uidoc.ActiveView = views["model"]
missing = hh_energy.missing_view_parameters(views["model"])
if missing:
    forms.alert("3D view is ready.\n\nNot set, this model has no view parameter named: {}".format(
        ", ".join(missing)))
