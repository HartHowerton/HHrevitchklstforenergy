"""Zone files for Grasshopper: the pyRevit port of MASS_ExtrudeWriter and
MASS_ZoneWriter.

Reads the filled regions in the HH_ENERGY - <level> zone plans, names each
by the text note inside it, and builds the <model>_zone_constraints.json
that MASS_ExtrudeReader in Grasshopper reads. The file format, keys and
zone paths are exactly the Grasshopper writer's, so either can write it
and saved choices carry over.

The geometry is plain Python on lists of (x, y, z) points: Revit returns
each boundary loop's curves in order, so no curve joining is needed.
"""
import io
import json
import math
import os
import re
from collections import OrderedDict

import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB

JSON_SUFFIX = "_zone_constraints.json"
READER_NICKNAME = "MASS_ExtrudeReader"
# Level file written by Grasshopper's old MASS_ZoneWriter; only read now, to
# preselect levels in a project first set up that way.
ENERGY_ZONES_SUFFIX = "_energy_zones.json"

# Faceting: the defaults of MASS_ExtrudeWriter's max_sag / max_seg inputs.
# They set the vertex density in the JSON that every downstream script sees.
MAX_SAG = 0.1
MAX_SEG = 10
MIN_ARC_SEG = 2

DEFAULT_CUSTOM_HEIGHT = "3.0"
USE_LEVEL = "Use Level"
CUSTOM = "Custom"
# A zone entirely under roof: no level top, it extrudes straight up to the
# roof above its footprint (height 0 plus a to_roof flag in the JSON).
TO_ROOF = "To Roof"
ATTIC_MODES = ["Attached", "Detached"]
# Accepts the current Attached/Detached labels and the legacy
# Conditioned/Unconditioned ones.
ATTIC_MODE_LABELS = {
    "attached": "Attached",
    "detached": "Detached",
    "conditioned": "Attached",
    "unconditioned": "Detached",
}

# Same tolerances as the Grasshopper writer's RhinoCommon calls.
CONTAINS_TOL = 0.01
DEDUP_TOL = 1e-6


# -- Save location (identical to resolve_project_folder in every GH script) --

def resolve_project_folder(doc, stored_folder=None):
    """(folder, base name, error). The folder stored in the model
    (hh_energy_settings.save_folder), else the document's own folder."""
    folder = (stored_folder or "").strip()
    if folder:
        if os.path.isdir(folder):
            base_name = os.path.splitext(doc.Title)[0]
            return folder, base_name, None
        return None, None, "Save folder does not exist: {}".format(folder)

    doc_path = doc.PathName
    if doc_path and os.path.isdir(os.path.dirname(doc_path)):
        folder = os.path.dirname(doc_path)
        base_name = os.path.splitext(os.path.basename(doc_path))[0]
        return folder, base_name, None

    return None, None, (
        "The model has no local path (likely a cloud model) and no save folder "
        "is set. Pick one with Setup All or Switch Levels.")


def save_path(folder, base_name):
    return os.path.join(folder, base_name + JSON_SUFFIX)


def energy_zones_path(folder, base_name):
    """The old MASS_ZoneWriter level file."""
    return os.path.join(folder, base_name + ENERGY_ZONES_SUFFIX)


def saved_level_names(path):
    return load_previous(path).get("level_names", []) if path else []


def load_previous(path):
    if not os.path.exists(path):
        return {}
    try:
        with io.open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def write_json(path, data):
    # Same layout as Python 3's json.dump(indent=2), so the file diffs
    # cleanly against one written by the Grasshopper writer.
    text = json.dumps(data, indent=2, separators=(",", ": "))
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# -- Plain-Python polygon helpers ----------------------------------

def _dist(p, q):
    return math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2)


def _is_closed(pts):
    return len(pts) >= 4 and _dist(pts[0], pts[-1]) <= CONTAINS_TOL


def _signed_area_xy(pts):
    total = 0.0
    for k in range(len(pts) - 1):
        total += pts[k][0] * pts[k + 1][1] - pts[k + 1][0] * pts[k][1]
    return total / 2.0


def polygon_area(pts):
    return abs(_signed_area_xy(pts)) if _is_closed(pts) else 0.0


def polygon_centroid(pts):
    """Area centroid of a closed loop, like AreaMassProperties.Centroid; the
    start point when the loop has no area."""
    area2 = cx = cy = 0.0
    for k in range(len(pts) - 1):
        x0, y0 = pts[k][0], pts[k][1]
        x1, y1 = pts[k + 1][0], pts[k + 1][1]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area2) < 1e-12:
        return pts[0]
    return (cx / (3.0 * area2), cy / (3.0 * area2), pts[0][2])


def _near_edge(pts, x, y, tol):
    for k in range(len(pts) - 1):
        x0, y0 = pts[k][0], pts[k][1]
        dx, dy = pts[k + 1][0] - x0, pts[k + 1][1] - y0
        len2 = dx * dx + dy * dy
        t = 0.0 if len2 < 1e-18 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / len2))
        if math.hypot(x - (x0 + t * dx), y - (y0 + t * dy)) <= tol:
            return True
    return False


def point_in_loop(pt, pts):
    """Strictly inside a closed loop in plan, like Curve.Contains(...) ==
    Inside: a point within CONTAINS_TOL of the boundary does not count."""
    if not _is_closed(pts):
        return False
    x, y = pt[0], pt[1]
    inside = False
    for k in range(len(pts) - 1):
        x0, y0 = pts[k][0], pts[k][1]
        x1, y1 = pts[k + 1][0], pts[k + 1][1]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside and not _near_edge(pts, x, y, CONTAINS_TOL)


def point_in_region(pt, outer, holes):
    """Inside the outer boundary and not in any of its holes - a text note in
    a courtyard belongs to the zone drawn there, not the plate around it."""
    return point_in_loop(pt, outer) and not any(point_in_loop(pt, h) for h in holes)


# -- Revit curves to points ----------------------------------------

def arc_facet_count(radius, sweep, max_sag, max_seg):
    """Facets from the sagitta relation s = R(1 - cos(sweep / 2n)), clamped
    between MIN_ARC_SEG and max_seg. Radius in model units, sweep in radians."""
    if radius <= 0.0 or sweep <= 0.0:
        return MIN_ARC_SEG
    ratio = 1.0 - (max_sag / radius)
    if ratio <= -1.0:
        n = MIN_ARC_SEG
    else:
        half = math.acos(min(1.0, ratio))
        if half <= 1e-9:
            n = max_seg
        else:
            n = int(math.ceil(sweep / (2.0 * half)))
    return max(MIN_ARC_SEG, min(max_seg, n))


def curve_points(curve, z, conversion, max_sag, max_seg):
    """A Revit curve sampled deliberately rather than with Tessellate(): a
    line is two points, an arc gets a sagitta-derived facet count, anything
    else spends the cap. Points are in model units at height z; None for a
    degenerate curve."""
    try:
        if isinstance(curve, DB.Line):
            raw = [curve.GetEndPoint(0), curve.GetEndPoint(1)]
        elif isinstance(curve, DB.Arc):
            radius = curve.Radius * conversion
            if curve.IsBound:
                sweep = abs(curve.GetEndParameter(1) - curve.GetEndParameter(0))
                n = arc_facet_count(radius, sweep, max_sag, max_seg)
                raw = [curve.Evaluate(i / float(n), True) for i in range(n + 1)]
            else:
                # A full circle is unbound: sweep the raw angular parameter.
                sweep = 2.0 * math.pi
                n = arc_facet_count(radius, sweep, max_sag, max_seg)
                raw = [curve.Evaluate(sweep * i / float(n), False) for i in range(n + 1)]
        else:
            n = max_seg
            raw = [curve.Evaluate(i / float(n), True) for i in range(n + 1)]

        pts = []
        for p in raw:
            q = (p.X * conversion, p.Y * conversion, z)
            if not pts or _dist(pts[-1], q) > DEDUP_TOL:
                pts.append(q)
        return pts if len(pts) >= 2 else None
    except Exception:
        return None


def loop_points(loop, z, conversion, max_sag, max_seg):
    """One boundary loop as a single point list, closing point included."""
    pts = []
    for curve in loop:
        seg = curve_points(curve, z, conversion, max_sag, max_seg)
        if seg is None:
            continue
        if pts and _dist(pts[-1], seg[0]) <= CONTAINS_TOL:
            seg = seg[1:]
        pts.extend(seg)
    return pts if len(pts) >= 2 else None


def split_loops(loops):
    """(outer, holes, islands) from one filled region's loops: the largest is
    the outer boundary, a loop inside it is a hole unless it sits inside one
    of those holes (an island in the courtyard)."""
    ordered = sorted(loops, key=polygon_area, reverse=True)
    outer, holes, islands = ordered[0], [], []
    for lp in ordered[1:]:
        p = lp[0]
        if point_in_loop(p, outer) and not any(point_in_loop(p, h) for h in holes):
            holes.append(lp)
        else:
            islands.append(lp)
    return outer, holes, islands


def _as_lists(pts):
    return [[p[0], p[1], p[2]] for p in pts]


# -- Zones and levels ----------------------------------------------

def level_elevations(doc, conversion):
    """Level name -> ProjectElevation in model units (not Elevation, which
    is geodetic when the level's base is the survey point)."""
    return dict((level.Name, level.ProjectElevation * conversion)
                for level in DB.FilteredElementCollector(doc).OfClass(DB.Level))


def collect_zones(doc, views, conversion, max_sag=MAX_SAG, max_seg=MAX_SEG):
    """(zones, warnings). One zone per filled region in each view, named by
    the text note inside it (nearest its centroid), else the nearest text
    note in the view, else Zone_<n>."""
    zones = []
    warnings = []
    for view_idx, view in enumerate(views):
        level = view.GenLevel
        level_z = level.ProjectElevation * conversion
        level_name = level.Name

        regions = []
        for fr in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion):
            try:
                loops = [lp for lp in (loop_points(loop, level_z, conversion, max_sag, max_seg)
                                       for loop in fr.GetBoundaries()) if lp]
                if not loops:
                    continue
                outer, holes, islands = split_loops(loops)
                if islands:
                    warnings.append(
                        "A filled region on '{}' has {} separate piece(s) besides its main "
                        "outline; only the main outline is extruded. Draw each piece as its "
                        "own filled region.".format(level_name, len(islands)))
                regions.append((outer, holes, polygon_centroid(outer), fr))
            except Exception as err:
                warnings.append("Could not read a filled region on '{}': {}".format(level_name, err))

        texts = []
        for tn in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.TextNote):
            try:
                coord = tn.Coord
                texts.append((tn.Text.strip(), (coord.X * conversion, coord.Y * conversion, level_z)))
            except Exception:
                pass

        for zone_idx, (outer, holes, centroid, region) in enumerate(regions):
            inside = [(_dist(centroid, pt), text) for text, pt in texts
                      if point_in_region(pt, outer, holes)]
            if inside:
                name = min(inside, key=lambda x: x[0])[1]
            elif texts:
                name = min(texts, key=lambda x: _dist(centroid, x[1]))[0]
            else:
                name = "Zone_{}".format(zone_idx)
            zones.append({
                "name": name,
                "level": level_name,
                # GH_Path text, as the Grasshopper writer stored it.
                "path": "{{{};{}}}".format(view_idx, zone_idx),
                "curve": outer,
                "holes": holes,
                # Key for this zone's saved dialog choices.
                "key": "{}_{}".format(name, zone_idx),
                # Not saved; for the overlap check.
                "region": region,
                "view": view,
            })
    return zones, warnings


def export_id(name):
    """The identifier CFG_Export gives a zone: anything but letters, digits,
    _ and - becomes _."""
    return re.sub(r"[^A-Za-z0-9_\-]", "_", name)


def name_problems(zones):
    """[(message, [zones])] for names that would clash in the export: the
    same name on more than one zone (a zone with no note of its own takes
    the nearest one, so this also catches missing names), or different
    names that export as the same identifier."""
    by_name = OrderedDict()
    for zone in zones:
        by_name.setdefault(zone["name"], []).append(zone)
    problems = []
    for name, same in by_name.items():
        if len(same) > 1:
            problems.append(("'{}' is used by {} zones".format(name, len(same)), same))
    by_id = OrderedDict()
    for name in by_name:
        by_id.setdefault(export_id(name), []).append(name)
    for ident, names in by_id.items():
        if len(names) > 1:
            problems.append(("{} all export as '{}'".format(
                ", ".join("'{}'".format(n) for n in names), ident),
                [z for n in names for z in by_name[n]]))
    return problems


def print_name_problems(output, problems):
    """The name_problems table in a pyRevit output window, ids clickable."""
    output.print_md("Each zone takes its name from the text note inside it; a zone with no note "
                    "of its own takes the nearest one. Edit or add the notes, then try again.")
    output.print_table(
        [[message, ", ".join("{} ({})".format(z["level"], output.linkify(z["region"].Id))
                             for z in clashing)]
         for message, clashing in problems],
        columns=["Problem", "Zones (click to zoom)"])


def default_level_constraint(level_name, level_names, elevations, saved):
    """The saved choice, else the next level up, else Custom at the top."""
    if saved in level_names or saved in (TO_ROOF, CUSTOM):
        return saved
    here = elevations.get(level_name, 0)
    above = sorted((n for n in level_names if elevations.get(n, 0) > here),
                   key=lambda n: elevations[n])
    return above[0] if above else CUSTOM


def attic_mode(saved):
    return ATTIC_MODE_LABELS.get(str(saved if saved is not None else "Attached").strip().lower(),
                                 "Attached")


def build_data(zones, level_choices, zone_choices, elevations):
    """(data, None) or (None, (zone, message)) for the first invalid zone.

    level_choices: level name -> (constraint, custom text)
    zone_choices: (override, custom text, roof on, attic mode) per zone, in
    the same order as zones. By position, not key: keys repeat across levels
    (Zone_0_0 on every floor), and each zone must keep its own row's choices.
    """
    data = OrderedDict([
        ("heights", []), ("names", []), ("levels", []), ("paths", []), ("curves", []),
        ("level_constraints", OrderedDict()), ("level_custom_heights", OrderedDict()),
        ("zone_overrides", OrderedDict()), ("zone_custom_heights", OrderedDict()),
        ("zone_roof_constraints", OrderedDict()), ("zone_conditioned", OrderedDict()),
        ("roof_flags", []), ("conditioned_flags", []),
        # Parallel to 'curves': each zone's inner loops (courtyards).
        ("holes", []), ("to_roof_flags", []),
    ])
    for level_name, (constraint, custom_text) in level_choices.items():
        data["level_constraints"][level_name] = constraint
        data["level_custom_heights"][level_name] = custom_text

    for zone, choice in zip(zones, zone_choices):
        level_name = zone["level"]
        override, zone_text, roof_on, mode = choice
        data["zone_overrides"][zone["key"]] = override
        data["zone_custom_heights"][zone["key"]] = zone_text
        data["zone_roof_constraints"][zone["key"]] = roof_on
        data["zone_conditioned"][zone["key"]] = mode

        if override == USE_LEVEL:
            constraint, custom_text = level_choices[level_name]
        else:
            constraint, custom_text = override, zone_text

        to_roof = constraint == TO_ROOF
        if to_roof:
            height = 0.0
        elif constraint == CUSTOM:
            try:
                height = float(custom_text)
            except ValueError:
                return None, (zone, "'{}' is not a valid height.".format(custom_text))
        else:
            height = elevations.get(constraint, 0) - elevations.get(level_name, 0)
            if height <= 0:
                return None, (zone, "Top '{}' is not above its base level '{}'.".format(
                    constraint, level_name))

        data["curves"].append(_as_lists(zone["curve"]))
        data["holes"].append([_as_lists(h) for h in zone["holes"]])
        data["heights"].append(height)
        data["names"].append(zone["name"])
        data["levels"].append(level_name)
        data["paths"].append(zone["path"])
        # A To Roof zone never gets an attic; the checkbox state is still
        # saved above so switching off To Roof restores it.
        data["roof_flags"].append(roof_on and not to_roof)
        data["conditioned_flags"].append(mode)
        data["to_roof_flags"].append(to_roof)
    return data, None
