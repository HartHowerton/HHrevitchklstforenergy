"""Switch Levels: changes which levels the project's zones are on without running Setup All again. Asks for the save folder and the levels that get zones, creates an HH_ENERGY - <level> floor plan for each of those levels that doesn't have one yet, then opens them all. Existing plans are kept and their parameters reset. The folder and levels are saved in the model for the other buttons and Grasshopper."""
from pyrevit import revit, forms, script
import hh_energy
import hh_energy_message as msg
import hh_energy_settings
import hh_energy_setup

doc = revit.doc

ok_text = "Open zone plans" if hh_energy_settings.zone_levels(doc) else "Create zone plans"
choice = hh_energy_setup.choose(doc, "Switch levels", ok_text)
if choice is None:
    script.exit()
folder, levels = choice

try:
    with revit.Transaction("HH Energy: Switch Levels"):
        hh_energy_setup.store_choices(doc, folder, levels)
        plans = hh_energy.ensure_zone_plans(doc, levels)
except Exception as error:
    msg.error("Switch Levels didn't run", "Nothing was changed.", details=error, exit=True)

# Open every plan as a tab, ending on the lowest level.
for plan in reversed(plans):
    revit.uidoc.ActiveView = plan

notes = []
missing = hh_energy.missing_view_parameters(plans[0]) if plans else []
if missing:
    notes.append("Not set, this model has no view parameter named: {}".format(", ".join(missing)))
stuck = hh_energy.zone_plans_outside_folder(plans)
if stuck:
    notes.append("These plans couldn't be moved to Coordination > Energy Analysis > Floor Plans, "
                 "most likely because their view template sets the HH view parameters:\n\n"
                 + "\n".join(stuck))
if notes:
    msg.info("The zone plans are open", "A couple of things to check:",
             details="\n\n".join(notes))
try:
    forms.toast("{} zone plan(s) open. Save folder: {}".format(len(plans), folder), title="HH Energy")
except Exception:
    pass
