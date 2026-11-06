"""Asks for the save folder and the levels that get zones, then creates an HH_ENERGY - <level> floor plan for each of those levels. Existing plans are kept and their parameters reset. The folder and levels are saved in the model for the other buttons and Grasshopper."""
from pyrevit import revit, forms, script
import hh_energy
import hh_energy_setup

doc = revit.doc
choice = hh_energy_setup.choose(doc, "Zone plans", "Create zone plans")
if choice is None:
    script.exit()
folder, levels = choice

try:
    with revit.Transaction("HH Energy: Zone Plans"):
        hh_energy_setup.store_choices(doc, folder, levels)
        plans = hh_energy.ensure_zone_plans(doc, levels)
except Exception as error:
    forms.alert("HH Energy zone plans failed, nothing was changed.\n\n{}".format(error), exitscript=True)

notes = []
missing = hh_energy.missing_view_parameters(plans[0]) if plans else []
if missing:
    notes.append("Not set, this model has no view parameter named: {}".format(", ".join(missing)))
forms.alert(
    "{} zone plan(s) ready:\n\n{}\n\nSave folder: {}".format(
        len(plans), "\n".join(plan.Name for plan in plans), folder)
    + "".join("\n\n" + note for note in notes)
)
