"""Lists HH Energy filled regions that overlap each other, level by level. Only area plans whose name starts with "HH Energy" are checked; regions that only share an edge are not counted. Click an id in the report to select that region."""
from pyrevit import revit, DB, forms, script
import hh_energy
import hh_energy_overlaps

doc = revit.doc
type_ids = hh_energy_overlaps.hh_energy_type_ids(doc)
if not type_ids:
    forms.alert("This model has no '{}' filled region type. Run Setup All or Filled Region first.".format(
        hh_energy.FILLED_REGION_NAME), exitscript=True)

views = hh_energy_overlaps.hh_energy_area_plans(doc)
if not views:
    forms.alert("No area plans named '{}...' in this model.".format(
        hh_energy_overlaps.AREA_PLAN_PREFIX), exitscript=True)

report, unreadable = hh_energy_overlaps.check_document(doc, type_ids, views)
if not report and not unreadable:
    forms.alert("No '{}' filled regions in the {} '{}...' area plan(s).".format(
        hh_energy.FILLED_REGION_NAME, len(views), hh_energy_overlaps.AREA_PLAN_PREFIX), exitscript=True)

units = doc.GetUnits()


def area_text(area):
    return DB.UnitFormatUtils.Format(units, DB.SpecTypeId.Area, area, False)


def type_name(region):
    return DB.Element.Name.GetValue(doc.GetElement(region.GetTypeId()))


output = script.get_output()
output.set_title("HH Energy: Region Overlaps")
output.print_md("# HH Energy filled region overlaps by level")
output.print_md("Checked '{}' filled regions in: {}".format(
    hh_energy.FILLED_REGION_NAME, ", ".join(sorted(view.Name for view in views))))

total = 0
for level_name in sorted(report):
    count, overlaps, failed = report[level_name]
    total += len(overlaps)
    output.print_md("## {}".format(level_name))
    if not overlaps:
        output.print_md("{} region(s), no overlaps.".format(count))
    else:
        overlapping_ids = set()
        rows = []
        for overlap in sorted(overlaps, key=lambda o: -o.area):
            first, second = overlap.first, overlap.second
            overlapping_ids.update([first.region.Id, second.region.Id])
            rows.append([
                output.linkify(first.region.Id), type_name(first.region), first.view.Name,
                output.linkify(second.region.Id), type_name(second.region), second.view.Name,
                area_text(overlap.area),
            ])
        output.print_md("{} region(s), **{} overlapping pair(s)**. {}".format(
            count, len(overlaps), output.linkify(list(overlapping_ids), title="Select all overlapping regions")))
        output.print_table(rows, columns=["Region", "Type", "View", "Overlaps region", "Type", "View", "Overlap area"])
    for first, second in failed:
        output.print_md("Could not compare {} and {}; check them by hand.".format(
            output.linkify(first.region.Id), output.linkify(second.region.Id)))

if unreadable:
    output.print_md("## Not checked")
    for region, view in unreadable:
        output.print_md("{} in {}: boundary could not be read.".format(output.linkify(region.Id), view.Name))

if total == 0:
    forms.alert("No overlapping filled regions found.")
