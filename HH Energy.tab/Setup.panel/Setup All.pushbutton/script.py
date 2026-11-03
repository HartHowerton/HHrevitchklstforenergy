"""Creates or resets the HH Energy filled region type, the HH_ENERGY_3D view template, the HH Energy 3D view and the HH Energy_<level> area plans, then opens the 3D view."""
from pyrevit import revit, forms
import hh_energy

doc = revit.doc
try:
    with revit.Transaction("HH Energy: Setup All"):
        made = hh_energy.setup_all(doc)
except Exception as error:
    forms.alert("HH Energy setup failed, nothing was changed.\n\n{}".format(error), exitscript=True)

missing = hh_energy.missing_view_parameters(made["view"])
note = ""
if missing:
    note = "\n\nNot set, this model has no view parameter named: {}".format(", ".join(missing))
revit.uidoc.ActiveView = made["view"]
forms.alert(
    "HH Energy is set up:\n\n"
    "Filled region type: {}\nView template: {}\n3D view: {}\nArea plans: {}".format(
        hh_energy.FILLED_REGION_NAME, hh_energy.TEMPLATE_NAME, hh_energy.VIEW_NAME,
        ", ".join(plan.Name for plan in made["area_plans"])
    ) + note
)
