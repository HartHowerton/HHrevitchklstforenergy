"""Asks for the save folder and the levels that get zones, then creates or resets the HH Energy filled region type, the HH_ENERGY_3D view template, the HH Energy 3D view with the apertures and shades lists, and the HH_ENERGY - <level> zone plans for those levels, and opens the zone plans and the 3D view."""
from pyrevit import revit, script
import hh_energy
import hh_energy_message as msg
import hh_energy_setup

doc = revit.doc
choice = hh_energy_setup.choose(doc, "HH Energy setup", "Set up")
if choice is None:
    script.exit()
folder, levels = choice

try:
    with revit.Transaction("HH Energy: Setup All"):
        hh_energy_setup.store_choices(doc, folder, levels)
        made = hh_energy.setup_all(doc, levels)
except Exception as error:
    msg.error("HH Energy setup didn't finish", "Nothing was changed.", details=error,
              exit=True)

notes = []
missing = hh_energy.missing_view_parameters(made["views"]["model"])
if missing:
    notes.append("Not set, this model has no view parameter named: {}".format(", ".join(missing)))
# Open every zone plan as a tab, then end on the 3D view.
for plan in reversed(made["zone_plans"]):
    revit.uidoc.ActiveView = plan
revit.uidoc.ActiveView = made["views"]["model"]
body = ("The zone plans and the 3D view are open. Next, draw the zones as filled regions "
        "in the zone plans.")
if notes:
    body += "\n\nOne thing to check: " + " ".join(notes)
msg.success(
    "HH Energy is set up",
    body,
    details="Filled region type: {}\nView template: {}\n3D views: {}\nZone plans: {}\n"
            "Save folder: {}".format(
                hh_energy.FILLED_REGION_NAME, hh_energy.TEMPLATE_NAME,
                ", ".join(view.Name for view in made["views"].values()),
                ", ".join(plan.Name for plan in made["zone_plans"]), folder)
)
