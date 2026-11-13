"""Exports the energy geometry: runs CFG_Export in the Grasshopper definition once, with the building silhouette taken from the zones, and writes <model>_geometry_export.json to the save folder. Needs Start first. Shift-click for the full export summary."""
import os

from pyrevit import revit, forms, script
import hh_energy
import hh_energy_export
import hh_energy_gh
import hh_energy_settings
import hh_energy_zones as zones_lib

doc = revit.doc
detail = __shiftclick__  # noqa: F821 (set by pyRevit)

gh = hh_energy_gh.grasshopper()
units = hh_energy_gh.rhino_units()
if gh is None or units is None:
    forms.alert("Rhino.Inside isn't running. Click Start on the HH Energy tab first.",
                exitscript=True)
conversion, unit = units

views = hh_energy.zone_plans(doc, hh_energy_settings.zone_levels(doc))
zones, warnings = zones_lib.collect_zones(doc, views, conversion)
if not zones:
    forms.alert("No zones found. Draw filled regions in the {} zone plans first.".format(
        hh_energy.ZONE_PLAN_PREFIX), exitscript=True)

problems = zones_lib.name_problems(zones)
if problems:
    output = script.get_output()
    output.set_title("HH Energy: Zone names")
    output.print_md("# Fix these zone names before exporting")
    zones_lib.print_name_problems(output, problems)
    forms.alert("{} zone name problem(s) need fixing before exporting. See the report for "
                "which zones.".format(len(problems)), exitscript=True)

try:
    result = hh_energy_export.run(gh, zones)
except Exception as error:
    forms.alert("Export didn't run:\n\n{}".format(error), exitscript=True)

if not result.ok:
    message = result.status or "CFG_Export gave no status."
    if message.startswith("Set _run"):
        message = ("CFG_Export didn't see _run switch on. Check that its _run input is "
                   "unwired or wired to a Boolean Toggle (not a Button).")
    forms.alert("Export failed:\n\n{}".format(message), exitscript=True)

# CFG_Export's status: the path, then counts and any face-count warning.
lines = result.status.splitlines()
summary = "\n".join(line.strip() for line in lines[1:] if line.strip())
if detail:
    output = script.get_output()
    output.set_title("HH Energy: Export")
    output.print_md("# Export")
    output.print_md("Saved to `{}`".format(result.path))
    output.print_code(summary)
    output.print_md(result.silhouette_note)
    for warning in warnings:
        output.print_md("**Note:** {}".format(warning))
else:
    forms.alert("Exported {}\n\n{}\n\n{}".format(
        os.path.basename(result.path or ""), summary, result.silhouette_note))
