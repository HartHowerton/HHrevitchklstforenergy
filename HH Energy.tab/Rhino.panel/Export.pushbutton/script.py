"""Exports the energy geometry: runs CFG_Export in the Grasshopper definition once, with the building silhouette taken from the zones, and writes <model>_geometry_export.json to the save folder. Needs Start first. Shift-click for the full export summary."""
from pyrevit import revit, script
import hh_energy
import hh_energy_export
import hh_energy_gh
import hh_energy_message as msg
import hh_energy_settings
import hh_energy_zones as zones_lib

doc = revit.doc
detail = __shiftclick__  # noqa: F821 (set by pyRevit)

gh = hh_energy_gh.grasshopper()
units = hh_energy_gh.rhino_units()
if gh is None or units is None:
    msg.info("Start Rhino first",
             "Rhino.Inside isn't running. Click Start on the HH Energy tab first.", exit=True)
conversion, unit = units

views = hh_energy.zone_plans(doc, hh_energy_settings.zone_levels(doc))
zones, warnings = zones_lib.collect_zones(doc, views, conversion)
if not zones:
    msg.info("No zones yet",
             "Draw the zones as filled regions in the {} zone plans first.".format(
                 hh_energy.ZONE_PLAN_PREFIX), exit=True)

problems = zones_lib.name_problems(zones)
if problems:
    output = script.get_output()
    output.set_title("HH Energy: Zone names")
    output.print_md("# Fix these zone names before exporting")
    zones_lib.print_name_problems(output, problems)
    msg.warning("Fix the zone names first",
                "{} zone name problem(s) need fixing before exporting. The report lists "
                "which zones.".format(len(problems)), exit=True)

try:
    # The Rhino layers CFG_Export reads must be this model's: rebuild them
    # first if Grasshopper was last on another model.
    hh_energy_gh.follow_model(gh, doc)
    result = hh_energy_export.run(gh, zones)
except Exception as error:
    msg.error("The export didn't run", details=error, exit=True)

# No popup after the export: CFG_Export's status is what it printed, and
# reading success from it proved unreliable. Shift-click prints the raw
# status and notes instead.
if detail:
    output = script.get_output()
    output.set_title("HH Energy: Export")
    output.print_md("# Export")
    if result.path:
        output.print_md("Saved to `{}`".format(result.path))
    output.print_code(result.status or "CFG_Export gave no status.")
    output.print_md(result.silhouette_note)
    for warning in warnings:
        output.print_md("**Note:** {}".format(warning))
