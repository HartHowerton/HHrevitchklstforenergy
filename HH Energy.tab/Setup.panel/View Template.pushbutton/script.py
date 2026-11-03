"""Creates or resets the HH_ENERGY_3D view template. It controls only V/G Model and Annotation and shows only walls, windows, roofs, doors, levels and filled regions."""
from pyrevit import revit, forms
import hh_energy

doc = revit.doc
try:
    with revit.Transaction("HH Energy: View Template"):
        template = hh_energy.ensure_view_template(doc)
except Exception as error:
    forms.alert("HH Energy view template failed, nothing was changed.\n\n{}".format(error), exitscript=True)

missing = hh_energy.missing_view_parameters(template)
note = ""
if missing:
    note = "\n\nNot set, this model has no view parameter named: {}".format(", ".join(missing))
forms.alert("View template '{}' is ready.".format(hh_energy.TEMPLATE_NAME) + note)
