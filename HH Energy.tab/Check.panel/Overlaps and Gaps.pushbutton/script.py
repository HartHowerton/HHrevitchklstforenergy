"""Checks the zones in the HH_ENERGY - <level> zone plans for overlaps (including a zone drawn inside another) and gaps (edges running parallel less than 1 ft apart), level by level. Circles each one in the zone plan, red for an overlap and orange for a gap, and lists them with how to fix them. Click an id in the report to zoom to it. Running it again replaces the old markers."""
from pyrevit import revit, DB, script
import hh_energy
import hh_energy_message as msg
import hh_energy_overlaps as overlaps
import hh_energy_settings
import hh_energy_zones as zones_lib

doc = revit.doc
views = hh_energy.zone_plans(doc, hh_energy_settings.zone_levels(doc))
if not views:
    msg.info("No zone plans yet",
             "This model has no '{}<level>' zone plans. Run Setup All first.".format(
                 hh_energy.ZONE_PLAN_PREFIX), exit=True)

# Feet throughout (conversion 1): names come out exactly as Zone Heights
# and Grasshopper name the zones.
zones, warnings = zones_lib.collect_zones(doc, views, 1.0)
if not zones:
    msg.info("No zones to check",
             "There are no filled regions in the {} zone plan(s) yet.".format(len(views)),
             exit=True)

issues, unchecked, unreadable = overlaps.check(zones)
name_problems = zones_lib.name_problems(zones)

try:
    with revit.Transaction("HH Energy: Overlaps and Gaps"):
        cleared = overlaps.clear_markers(doc, hh_energy.all_zone_plans(doc))
        overlaps.draw_markers(doc, issues, zones)
except Exception as error:
    msg.error("Couldn't draw the markers", "Nothing was changed.", details=error, exit=True)

levels = sorted(set(zone["level"] for zone in zones))
if not issues and not unchecked and not unreadable and not name_problems:
    msg.success("All clear",
                "No overlaps, gaps or name clashes among {} zones on {} level(s).{}".format(
                    len(zones), len(levels), " Old markers were removed." if cleared else ""))
    script.exit()

units = doc.GetUnits()


def area_text(area):
    # Two decimals, whatever the project's rounding, so a small overlap
    # doesn't read as "0 SF".
    options = DB.FormatOptions(units.GetFormatOptions(DB.SpecTypeId.Area).GetUnitTypeId())
    options.Accuracy = 0.01
    value_options = DB.FormatValueOptions()
    value_options.SetFormatOptions(options)
    try:
        return DB.UnitFormatUtils.Format(units, DB.SpecTypeId.Area, area, False, value_options)
    except Exception:
        return DB.UnitFormatUtils.Format(units, DB.SpecTypeId.Area, area, False)


def length_text(length):
    return DB.UnitFormatUtils.Format(units, DB.SpecTypeId.Length, length, False)


def size_text(issue):
    if issue.kind == overlaps.GAP:
        low, high = issue.size
        return length_text(low) if abs(high - low) < 1e-6 else "{} - {}".format(
            length_text(low), length_text(high))
    if issue.width is not None and issue.kind == overlaps.OVERLAP:
        return "{}, about {} wide".format(area_text(issue.size), length_text(issue.width))
    return area_text(issue.size)


LABELS = {overlaps.OVERLAP: "Overlap", overlaps.INSIDE: "Inside another", overlaps.GAP: "Gap"}

# Open the plan with the first issue so the markers are on screen.
if not any(revit.active_view.Id == view.Id for view in views):
    revit.uidoc.ActiveView = issues[0].first["view"] if issues else views[0]

output = script.get_output()
output.set_title("HH Energy: Overlaps and Gaps")
output.print_md("# Zone overlaps and gaps")
counts = dict((kind, sum(1 for i in issues if i.kind == kind)) for kind in LABELS)
output.print_md(
    "Checked {} zones on {} level(s): **{} overlap(s)**, **{} zone(s) inside another**, "
    "**{} gap(s)**. Gaps are edges running parallel between {} and {} apart.".format(
        len(zones), len(levels), counts[overlaps.OVERLAP], counts[overlaps.INSIDE],
        counts[overlaps.GAP], length_text(overlaps.MATCH_TOL), length_text(overlaps.GAP_TOL)))
output.print_md(
    "In the zone plans, overlaps are circled in **red** and gaps in **orange**. Fix them, then "
    "run this check again (it replaces the rings) or Clear Markers. Click **Show** to zoom to an "
    "issue. Overlaps thinner than {} on average are hairlines along a shared edge and are "
    "not reported.".format(length_text(overlaps.MIN_OVERLAP_WIDTH)))
if issues:
    output.print_md(output.linkify([i for issue in issues for i in issue.marker_ids],
                                   title="Select all markers"))

if name_problems:
    output.print_md("## Zone names")
    output.print_md("Zone Heights and Export won't run until these are fixed.")
    zones_lib.print_name_problems(output, name_problems)

for level in levels:
    level_issues = [issue for issue in issues if issue.first["level"] == level]
    if not level_issues:
        continue
    output.print_md("## {}".format(level))
    rows = []
    for issue in sorted(level_issues, key=lambda i: (i.kind != overlaps.INSIDE, i.kind)):
        rows.append([
            LABELS[issue.kind],
            "{} / {}".format(issue.first["name"], issue.second["name"]),
            size_text(issue),
            output.linkify(issue.marker_ids, title="Show") if issue.marker_ids else "",
            output.linkify([issue.first["region"].Id, issue.second["region"].Id], title="Regions"),
            overlaps.fix_hint(issue),
        ])
    output.print_table(rows, columns=["Issue", "Zones", "Size", "Marker", "Select", "How to fix"])

if unchecked or unreadable:
    output.print_md("## Not checked")
    for first, second in unchecked:
        output.print_md("Could not compare {} ({}) and {} ({}) for overlap; check them by hand.".format(
            first["name"], output.linkify(first["region"].Id),
            second["name"], output.linkify(second["region"].Id)))
    for zone in unreadable:
        output.print_md("{} ({}) on {}: boundary could not be read.".format(
            zone["name"], output.linkify(zone["region"].Id), zone["level"]))
for warning in warnings:
    output.print_md("**Note:** {}".format(warning))


def describe_segments(region, origin):
    """Each boundary loop as segments, in feet relative to origin."""
    lines = []
    for loop in region.GetBoundaries():
        lines.append("  loop:")
        for seg in [s for curve in loop for s in overlaps.curve_segments(curve)]:
            if seg[0] == "line":
                lines.append("    line ({:.4f}, {:.4f}) -> ({:.4f}, {:.4f})  len {:.4f}".format(
                    seg[1][0] - origin[0], seg[1][1] - origin[1],
                    seg[2][0] - origin[0], seg[2][1] - origin[1], overlaps.seg_length(seg)))
            else:
                lines.append("    arc  centre ({:.4f}, {:.4f}) r {:.4f} start {:.4f} sweep {:.4f}".format(
                    seg[1][0] - origin[0], seg[1][1] - origin[1], seg[2], seg[3], seg[4]))
    return lines


# Shift-click: exact outlines of every flagged zone, to diagnose a false hit.
if __shiftclick__ and issues:  # noqa: F821 (set by pyRevit)
    output.print_md("## Diagnostics: outlines of flagged zones (feet)")
    for n, issue in enumerate(issues, 1):
        box = issue.ring_box
        origin = (box[0], box[1])
        text = ["Issue {}: {} {} / {}, size {}".format(
            n, issue.kind, issue.first["name"], issue.second["name"], issue.size)]
        if issue.width is not None:
            text.append("average width {:.4f}".format(issue.width))
        text.append("issue outline: " + ", ".join(
            "({:.4f}, {:.4f})".format(p[0] - origin[0], p[1] - origin[1])
            for outline in issue.outlines for p in outline))
        for zone in (issue.first, issue.second):
            text.append("zone {} (id {}):".format(zone["name"], zone["region"].Id))
            text.extend(describe_segments(zone["region"], origin))
        output.print_code("\n".join(text))
