"""Creates or updates the HH Energy 3D view (at coarse detail) and opens it. It shows the building, with the apertures list in cyan and the shades list in orange: what is coloured is what Load Geometry sends to Grasshopper. The lists start from exterior windows, glazed doors and curtain walls, and from roofs, and keep your edits after that. Shift-click to fill both lists again from those rules."""
from pyrevit import revit, script
import hh_energy
import hh_energy_message as msg

doc = revit.doc
reset = __shiftclick__  # noqa: F821 (set by pyRevit)
if reset and not msg.confirm(
        "Refill the apertures and shades lists?",
        "{} and {} are filled again from the starting rules. Everything added or removed "
        "by hand is lost.".format(hh_energy.APERTURE_SET, hh_energy.SHADE_SET),
        ok="Refill the lists", kind="warning"):
    script.exit()

try:
    with revit.Transaction("HH Energy: 3D View"):
        views = hh_energy.ensure_3d_views(doc, reset=reset)
except Exception as error:
    msg.error("The 3D view couldn't be set up", "Nothing was changed.", details=error,
              exit=True)

revit.uidoc.ActiveView = views["model"]
missing = hh_energy.missing_view_parameters(views["model"])
if missing:
    msg.info("The 3D view is ready",
             "One thing wasn't set: this model has no view parameter named {}.".format(
                 ", ".join(missing)))
