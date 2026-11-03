"""Creates an HH Energy_<level> area plan for every level in the HH Energy area scheme, with HH View Group Energy Analysis, Subgroup Floor Plans and Type 02-Coordination. Existing ones are kept and their parameters reset."""
from pyrevit import revit, forms
import hh_energy

doc = revit.doc
try:
    with revit.Transaction("HH Energy: Area Plans"):
        plans = hh_energy.ensure_area_plans(doc)
except Exception as error:
    forms.alert("HH Energy area plans failed, nothing was changed.\n\n{}".format(error), exitscript=True)

missing = hh_energy.missing_view_parameters(plans[0]) if plans else []
note = ""
if missing:
    note = "\n\nNot set, this model has no view parameter named: {}".format(", ".join(missing))
forms.alert(
    "{} area plan(s) ready in the '{}' area scheme:\n\n{}".format(
        len(plans), hh_energy.AREA_SCHEME_NAME, "\n".join(plan.Name for plan in plans)
    ) + note
)
