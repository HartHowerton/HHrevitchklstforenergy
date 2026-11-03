"""Creates the HH Energy 3D view with the HH_ENERGY_3D template applied (creating the template if needed), then opens it."""
from pyrevit import revit, forms
import hh_energy

doc = revit.doc
try:
    with revit.Transaction("HH Energy: 3D View"):
        view = hh_energy.ensure_3d_view(doc)
except Exception as error:
    forms.alert("HH Energy 3D view failed, nothing was changed.\n\n{}".format(error), exitscript=True)

revit.uidoc.ActiveView = view
missing = hh_energy.missing_view_parameters(view)
note = ""
if missing:
    note = "\n\nNot set, this model has no view parameter named: {}".format(", ".join(missing))
if missing:
    forms.alert("3D view '{}' is ready.".format(hh_energy.VIEW_NAME) + note)
