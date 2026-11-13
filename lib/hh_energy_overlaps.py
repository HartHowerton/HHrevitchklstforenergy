"""Check the zones in the HH_ENERGY - <level> zone plans for overlaps and
gaps, and mark them in the plans: the pyRevit port of Grasshopper's
MASS_OverlapCheck.

Every filled region in the chosen zone plans is a zone (as for Zone Heights
and the Grasshopper writer), named the same way. For every pair of zones on
a level it reports:

    OVERLAP - footprints that intersect (holes taken out), either partly or
              with one zone lying wholly inside the other, and
    GAP     - near misses: edges running parallel to a neighbour's edge,
              closer than GAP_TOL but not coincident. The sliver between
              them belongs to neither zone, so both walls read as exterior.

Overlaps use Revit's solid boolean. Gaps are plain Python on exact lines and
arcs, not facets: two zones sharing a curved wall would otherwise show fake
slivers wherever the arc is split differently on each side.

Markers are detail lines on two line styles, never filled regions or text
notes: those are read as zones and zone names.
"""
import math

import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB
from System.Collections.Generic import List

# Revit internal units: feet. Same defaults as MASS_OverlapCheck.
GAP_TOL = 1.0               # edges further apart are separate, not a near miss
MATCH_TOL = 0.003           # edges closer than this coincide (about 1 mm)
SHORT_SEGMENT = 0.5 / 12.0  # feet (1/2"); shorter boundary segments are drafting
                            # noise with no meaningful direction: a tiny jog
                            # where a neighbour's wall meets this one would
                            # otherwise read as a gap running along that wall
MIN_OVERLAP_AREA = 0.01     # square feet; smaller overlaps are touching edges
MIN_OVERLAP_WIDTH = 0.01    # feet (1/8"); thinner on average is a hairline
                            # along a shared edge, i.e. touching, however long
CONTAINS_TOL = 0.01
INSIDE_RATIO = 0.98         # overlap covering this much of a zone: it lies inside
EXTRUSION_HEIGHT = 1.0

# Near-miss sampling: a sample counts only when the gap runs across the edge
# (within PARALLEL_DEG of its normal) AND the neighbour's edge there is
# parallel to it, which rules out false hits at corners.
PARALLEL_DEG = 15.0
SIN_PAR = math.sin(math.radians(PARALLEL_DEG))
COS_PAR = math.cos(math.radians(PARALLEL_DEG))
SAMPLE_STEP = max(GAP_TOL * 0.5, MATCH_TOL * 10.0)
MAX_SAMPLES_PER_SEG = 200
ARC_POLY_STEPS = 16
SPLINE_STEPS = 10

OVERLAP = "Overlap"
INSIDE = "Inside"
GAP = "Gap"

# Marker line styles: (name, RGB, line weight)
OVERLAP_STYLE = ("HH Energy Overlap", (220, 38, 38), 10)
GAP_STYLE = ("HH Energy Gap", (234, 140, 0), 10)


class Issue(object):
    def __init__(self, kind, first, second, size, outlines, ring_box):
        self.kind = kind            # OVERLAP, INSIDE or GAP
        self.first = first          # zone dicts (see hh_energy_zones.collect_zones)
        self.second = second
        self.size = size            # overlap area, or (min gap, max gap)
        self.outlines = outlines    # [[(x, y), ...]] polylines in plan, feet
        self.ring_box = ring_box    # (xmin, ymin, xmax, ymax) to circle
        self.width = None           # overlaps: average width, feet
        self.marker_ids = []


# -- Plain-Python plan geometry (feet) --------------------------------
#
# A segment is ("line", (x0, y0), (x1, y1)) or ("arc", (cx, cy), radius,
# start angle, signed sweep).

def _unit(dx, dy):
    length = math.hypot(dx, dy)
    return (dx / length, dy / length) if length > 1e-12 else (0.0, 0.0)


def seg_length(seg):
    if seg[0] == "line":
        return math.hypot(seg[2][0] - seg[1][0], seg[2][1] - seg[1][1])
    return seg[2] * abs(seg[4])


def seg_point(seg, t):
    """(point, unit tangent) at normalised parameter t."""
    if seg[0] == "line":
        (x0, y0), (x1, y1) = seg[1], seg[2]
        return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t), _unit(x1 - x0, y1 - y0)
    (cx, cy), r, a0, sweep = seg[1], seg[2], seg[3], seg[4]
    a = a0 + sweep * t
    sign = 1.0 if sweep >= 0 else -1.0
    return (cx + r * math.cos(a), cy + r * math.sin(a)), (-sign * math.sin(a), sign * math.cos(a))


def seg_closest(seg, p):
    """(distance, point, unit tangent, at_end) of the nearest point on seg
    to p. at_end is True when that point is one of seg's ends because p
    lies beyond it, rather than square across from the segment."""
    if seg[0] == "line":
        (x0, y0), (x1, y1) = seg[1], seg[2]
        dx, dy = x1 - x0, y1 - y0
        len2 = dx * dx + dy * dy
        raw = 0.0 if len2 < 1e-18 else ((p[0] - x0) * dx + (p[1] - y0) * dy) / len2
        t = max(0.0, min(1.0, raw))
        at_end = raw <= 1e-9 or raw >= 1.0 - 1e-9
    else:
        (cx, cy), sweep, a0 = seg[1], seg[4], seg[3]
        ang = math.atan2(p[1] - cy, p[0] - cx)
        turn = (ang - a0) % (2 * math.pi) if sweep >= 0 else (a0 - ang) % (2 * math.pi)
        at_end = not (1e-9 < turn < abs(sweep) - 1e-9)
        if turn <= abs(sweep):
            t = turn / abs(sweep) if sweep else 0.0
        else:
            ends = [seg_point(seg, 0.0)[0], seg_point(seg, 1.0)[0]]
            t = 0.0 if math.hypot(p[0] - ends[0][0], p[1] - ends[0][1]) <= \
                math.hypot(p[0] - ends[1][0], p[1] - ends[1][1]) else 1.0
    q, tan = seg_point(seg, t)
    return math.hypot(p[0] - q[0], p[1] - q[1]), q, tan, at_end


def loop_polygon(loop):
    """A loop's outline as plan points (arcs subdivided), not closed."""
    pts = []
    for seg in loop:
        steps = 1 if seg[0] == "line" else max(2, int(ARC_POLY_STEPS * abs(seg[4]) / math.pi))
        for k in range(steps):
            q = seg_point(seg, k / float(steps))[0]
            if not pts or math.hypot(q[0] - pts[-1][0], q[1] - pts[-1][1]) > 1e-9:
                pts.append(q)
    return pts


def polygon_area(pts):
    total = 0.0
    for k in range(len(pts)):
        x0, y0 = pts[k]
        x1, y1 = pts[(k + 1) % len(pts)]
        total += x0 * y1 - x1 * y0
    return abs(total) / 2.0


def _near_polygon_edge(pts, x, y, tol):
    for k in range(len(pts)):
        x0, y0 = pts[k]
        x1, y1 = pts[(k + 1) % len(pts)]
        dx, dy = x1 - x0, y1 - y0
        len2 = dx * dx + dy * dy
        t = 0.0 if len2 < 1e-18 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / len2))
        if math.hypot(x - (x0 + t * dx), y - (y0 + t * dy)) <= tol:
            return True
    return False


def point_in_polygon(pts, p, tol=CONTAINS_TOL):
    """Strictly inside: a point within tol of the boundary doesn't count."""
    x, y = p
    inside = False
    for k in range(len(pts)):
        x0, y0 = pts[k]
        x1, y1 = pts[(k + 1) % len(pts)]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside and not _near_polygon_edge(pts, x, y, tol)


def split_outer(loops):
    """(outer, holes) from a region's loops: the largest is the outer
    boundary, loops inside it are holes; separate pieces are left out, as
    in MASS_OverlapCheck."""
    polys = [(loop, loop_polygon(loop)) for loop in loops]
    polys.sort(key=lambda lp: polygon_area(lp[1]), reverse=True)
    outer, outer_poly = polys[0]
    holes = [loop for loop, poly in polys[1:] if poly and point_in_polygon(outer_poly, poly[0])]
    return outer, holes


def in_zone(geo, p):
    return point_in_polygon(geo["outer_poly"], p) and not any(
        point_in_polygon(h, p) for h in geo["hole_polys"])


def loop_samples(loop):
    """(point, tangent) at mid-spans along a loop, never on a vertex.
    Segments shorter than SHORT_SEGMENT aren't sampled."""
    out = []
    for seg in loop:
        length = seg_length(seg)
        if length <= SHORT_SEGMENT:
            continue
        n = max(1, min(MAX_SAMPLES_PER_SEG, int(math.ceil(length / SAMPLE_STEP))))
        for k in range(n):
            out.append(seg_point(seg, (k + 0.5) / n))
    return out


def near_miss_hit(p, tan, geo_b):
    """(p, nearest point on B, gap) if this sample of A's edge is a near
    miss against zone B, else None."""
    best = None
    for loop in geo_b["loops"]:
        for seg in loop:
            # A tiny segment's direction means nothing; the segments either
            # side share its ends, so skipping it loses no real distance.
            if seg_length(seg) <= SHORT_SEGMENT:
                continue
            hit = seg_closest(seg, p)
            # On a tie (a shared corner) prefer the segment p is square across from.
            if best is None or hit[0] < best[0] - 1e-9 or \
                    (hit[0] <= best[0] + 1e-9 and best[3] and not hit[3]):
                best = hit
    if best is None:
        return None
    dist, q, tan_b, at_end = best
    if dist <= MATCH_TOL or dist > GAP_TOL:
        return None
    if at_end:
        # B's nearest point is a corner, not an edge running alongside this
        # one: e.g. the top of a short riser beside a long wall. Corners
        # are where zones meet, not a sliver between them.
        return None
    gx, gy = _unit(q[0] - p[0], q[1] - p[1])
    if abs(gx * tan[0] + gy * tan[1]) > SIN_PAR:     # gap runs along the edge: a corner
        return None
    if abs(tan[0] * tan_b[0] + tan[1] * tan_b[1]) < COS_PAR:  # neighbour not parallel
        return None
    if in_zone(geo_b, p):                            # inside B: an overlap, not a gap
        return None
    return (p, q, dist)


def runs_of_hits(hits):
    """Consecutive hits grouped into runs, wrapping round the closed loop so
    a run crossing the loop's start isn't split in two."""
    n = len(hits)
    if not any(hits):
        return []
    if all(hits):
        return [list(hits)]
    start = next(k for k, hit in enumerate(hits) if hit is None)
    runs, cur = [], []
    for k in range(1, n + 1):
        hit = hits[(start + k) % n]
        if hit:
            cur.append(hit)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


def near_misses(geo_a, geo_b):
    """Runs of near-miss samples along A's edges (outer and holes) against B.
    Checked from A's side only, so a gap isn't reported twice."""
    runs = []
    for loop in geo_a["loops"]:
        runs.extend(runs_of_hits([near_miss_hit(p, tan, geo_b) for p, tan in loop_samples(loop)]))
    return runs


def gap_outline(run):
    """The sliver between the two edges as a closed polyline, or the single
    bridging line for a one-sample run."""
    side_a = [hit[0] for hit in run]
    side_b = [hit[1] for hit in run]
    if len(run) == 1:
        return [side_a[0], side_b[0]]
    return side_a + list(reversed(side_b)) + [side_a[0]]


def points_box(pts, grow=0.0):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs) - grow, min(ys) - grow, max(xs) + grow, max(ys) + grow)


def boxes_meet(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


# -- Revit geometry ----------------------------------------------------

def curve_segments(curve):
    """A Revit boundary curve as plan segments: lines and arcs exactly,
    anything else sampled into lines."""
    if isinstance(curve, DB.Line):
        p0, p1 = curve.GetEndPoint(0), curve.GetEndPoint(1)
        return [("line", (p0.X, p0.Y), (p1.X, p1.Y))]
    if isinstance(curve, DB.Arc):
        c = curve.Center
        sign = 1.0 if curve.Normal.Z >= 0 else -1.0
        if not curve.IsBound:
            return [("arc", (c.X, c.Y), curve.Radius, 0.0, 2 * math.pi * sign)]
        p0 = curve.GetEndPoint(0)
        a0 = math.atan2(p0.Y - c.Y, p0.X - c.X)
        sweep = abs(curve.GetEndParameter(1) - curve.GetEndParameter(0))
        return [("arc", (c.X, c.Y), curve.Radius, a0, sweep * sign)]
    pts = [curve.Evaluate(k / float(SPLINE_STEPS), True) for k in range(SPLINE_STEPS + 1)]
    return [("line", (a.X, a.Y), (b.X, b.Y)) for a, b in zip(pts, pts[1:])
            if math.hypot(b.X - a.X, b.Y - a.Y) > 1e-9]


def zone_geometry(zone):
    """Plan geometry for one zone, or None if its boundary can't be read."""
    region = zone["region"]
    loops = []
    z = None
    for loop in region.GetBoundaries():
        segs = []
        for curve in loop:
            if z is None:
                z = curve.GetEndPoint(0).Z
            segs.extend(curve_segments(curve))
        if segs:
            loops.append(segs)
    if not loops:
        return None
    outer, holes = split_outer(loops)
    outer_poly = loop_polygon(outer)
    return {
        "loops": [outer] + holes,
        "outer_poly": outer_poly,
        "hole_polys": [loop_polygon(h) for h in holes],
        "box": points_box(outer_poly),
        "z": z,
        "solid": _flat_solid(region),
    }


def _flat_solid(region):
    loops = list(region.GetBoundaries())
    if not loops:
        return None
    z = loops[0].GetPlane().Origin.Z
    move = DB.Transform.CreateTranslation(DB.XYZ(0, 0, -z))
    flat = List[DB.CurveLoop]([DB.CurveLoop.CreateViaTransform(loop, move) for loop in loops])
    try:
        return DB.GeometryCreationUtilities.CreateExtrusionGeometry(flat, DB.XYZ.BasisZ, EXTRUSION_HEIGHT)
    except Exception:
        return None


def _solid_outlines(solid):
    """Plan outlines of a flat extrusion's bottom face(s)."""
    outlines = []
    for face in solid.Faces:
        if isinstance(face, DB.PlanarFace) and face.FaceNormal.Z < -0.9:
            for loop in face.GetEdgesAsCurveLoops():
                pts = []
                for curve in loop:
                    for p in curve.Tessellate():
                        if not pts or math.hypot(p.X - pts[-1][0], p.Y - pts[-1][1]) > 1e-9:
                            pts.append((p.X, p.Y))
                if len(pts) > 1:
                    outlines.append(pts)
    return outlines


def overlap_issue(za, zb, ga, gb):
    """An OVERLAP or INSIDE issue for two zones, or None. Raises when the
    boolean fails, so the pair can be reported as unchecked."""
    if ga["solid"] is None or gb["solid"] is None:
        raise ValueError("boundary could not be read")
    common = DB.BooleanOperationsUtils.ExecuteBooleanOperation(
        ga["solid"], gb["solid"], DB.BooleanOperationsType.Intersect)
    area = common.Volume / EXTRUSION_HEIGHT if common else 0.0
    if area <= MIN_OVERLAP_AREA:
        return None
    outlines = _solid_outlines(common)
    width = average_width(area, outlines)
    if width is not None and width < MIN_OVERLAP_WIDTH:
        return None             # a hairline along a shared edge: touching
    box = points_box([p for o in outlines for p in o]) if outlines else ga["box"]
    area_a = ga["solid"].Volume / EXTRUSION_HEIGHT
    area_b = gb["solid"].Volume / EXTRUSION_HEIGHT
    if area >= INSIDE_RATIO * area_a:
        issue = Issue(INSIDE, za, zb, area, outlines, box)     # A inside B
    elif area >= INSIDE_RATIO * area_b:
        issue = Issue(INSIDE, zb, za, area, outlines, box)     # B inside A
    else:
        issue = Issue(OVERLAP, za, zb, area, outlines, box)
    issue.width = width
    return issue


def average_width(area, outlines):
    """Average width of an overlap, 2 x area / perimeter: a long sliver
    along a shared edge is very thin however long it runs. None when there
    is no outline to measure."""
    perimeter = sum(math.hypot(b[0] - a[0], b[1] - a[1])
                    for pts in outlines for a, b in zip(pts, pts[1:] + pts[:1]))
    return 2.0 * area / perimeter if perimeter > 0 else None


def gap_issues(za, zb, ga, gb):
    issues = []
    for run in near_misses(ga, gb):
        outline = gap_outline(run)
        gaps = [hit[2] for hit in run]
        box = points_box([hit[0] for hit in run] + [hit[1] for hit in run])
        issues.append(Issue(GAP, za, zb, (min(gaps), max(gaps)), [outline], box))
    return issues


def check(zones):
    """(issues, unchecked pairs, unreadable zones) for zones from
    hh_energy_zones.collect_zones, compared level by level."""
    geos = {}
    unreadable = []
    for zone in zones:
        geo = zone_geometry(zone)
        if geo is None:
            unreadable.append(zone)
        else:
            geos[id(zone)] = geo
    by_level = {}
    for zone in zones:
        if id(zone) in geos:
            by_level.setdefault(zone["level"], []).append(zone)

    issues = []
    unchecked = []
    for level_zones in by_level.values():
        for ia in range(len(level_zones)):
            for ib in range(ia + 1, len(level_zones)):
                za, zb = level_zones[ia], level_zones[ib]
                ga, gb = geos[id(za)], geos[id(zb)]
                # Grown by GAP_TOL so a near miss just outside isn't culled.
                if not boxes_meet(points_box([ga["box"][:2], ga["box"][2:]], GAP_TOL), gb["box"]):
                    continue
                try:
                    found = overlap_issue(za, zb, ga, gb)
                except Exception:
                    found = None
                    unchecked.append((za, zb))
                if found is not None:
                    issues.append(found)
                issues.extend(gap_issues(za, zb, ga, gb))
    for issue in issues:
        issue.z = geos[id(issue.first)]["z"]
    return issues, unchecked, unreadable


def fix_hint(issue, gap_text=None):
    a, b = issue.first["name"], issue.second["name"]
    if issue.kind == INSIDE:
        return ("'{0}' lies inside '{1}'. If it is a separate room, sketch it as a hole in "
                "'{1}' (Edit Boundary, add an inner loop) or split '{1}' around it; if it "
                "is a duplicate, delete it.".format(a, b))
    if issue.kind == OVERLAP:
        return ("Edit Boundary on '{}' or '{}' so it stops at the other's edge; the overlap "
                "is modelled twice.".format(a, b))
    return ("Edit Boundary and snap one edge onto the other's (Align, or pick the "
            "neighbour's line) so the wall is shared; otherwise the sliver belongs to "
            "neither zone and both walls read as exterior.")


# -- Markers in the zone plans ------------------------------------------

def _line_style(doc, spec):
    """Projection GraphicsStyle of a Lines subcategory. Colour and weight
    are set only when it is made, so a user's own changes to it stay."""
    name, rgb, weight = spec
    lines = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
    sub = next((c for c in lines.SubCategories if c.Name == name), None)
    if sub is None:
        sub = doc.Settings.Categories.NewSubcategory(lines, name)
        sub.LineColor = DB.Color(*rgb)
        sub.SetLineWeight(weight, DB.GraphicsStyleType.Projection)
    return sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)


def _style_ids(doc):
    lines = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
    names = (OVERLAP_STYLE[0], GAP_STYLE[0])
    return set(c.GetGraphicsStyle(DB.GraphicsStyleType.Projection).Id
               for c in lines.SubCategories if c.Name in names)


def _same_color(color, rgb):
    return color is not None and color.IsValid and (color.Red, color.Green, color.Blue) == rgb


def clear_markers(doc, views):
    """Delete marker lines from a previous check, and the coloured zone
    outlines earlier versions drew. Needs an open transaction. Returns how
    many lines were deleted."""
    style_ids = _style_ids(doc)
    # "No override" values, taken from a fresh settings object.
    blank = DB.OverrideGraphicSettings()
    doomed = []
    for view in views:
        for curve in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.CurveElement):
            style = curve.LineStyle
            if style is not None and style.Id in style_ids:
                doomed.append(curve.Id)
        for region in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion):
            ogs = view.GetElementOverrides(region.Id)
            color = ogs.ProjectionLineColor
            if _same_color(color, OVERLAP_STYLE[1]) or _same_color(color, GAP_STYLE[1]):
                # Only the outline fields: other overrides (e.g. the 50%
                # transparency from the Filled Region button) stay.
                ogs.SetProjectionLineColor(blank.ProjectionLineColor)
                ogs.SetProjectionLineWeight(blank.ProjectionLineWeight)
                view.SetElementOverrides(region.Id, ogs)
    if doomed:
        doc.Delete(List[DB.ElementId](doomed))
    return len(doomed)


def _add_ring(doc, view, box, z, min_radius, style, ids):
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    radius = max(0.6 * math.hypot(box[2] - box[0], box[3] - box[1]), min_radius)
    center = DB.XYZ(cx, cy, z)
    for start in (0.0, math.pi):
        arc = DB.Arc.Create(center, radius, start, start + math.pi, DB.XYZ.BasisX, DB.XYZ.BasisY)
        curve = doc.Create.NewDetailCurve(view, arc)
        curve.LineStyle = style
        ids.append(curve.Id)


def draw_markers(doc, issues, zones):
    """Circle each issue: red for an overlap, orange for a gap. Only rings,
    so the zones underneath stay readable. Needs an open transaction."""
    overlap_style = _line_style(doc, OVERLAP_STYLE)
    gap_style = _line_style(doc, GAP_STYLE)
    # Ring radius floor: 2% of the drawing extent, so a hairline sliver
    # still gets a ring you can see zoomed out.
    corners = []
    for zone in zones:
        box = points_box(loop_polygon(curve_segments_flat(zone["region"])))
        corners.extend([box[:2], box[2:]])
    extent = points_box(corners) if corners else (0, 0, 1, 1)
    min_radius = 0.02 * math.hypot(extent[2] - extent[0], extent[3] - extent[1])

    for issue in issues:
        style = gap_style if issue.kind == GAP else overlap_style
        _add_ring(doc, issue.first["view"], issue.ring_box, issue.z, min_radius, style,
                  issue.marker_ids)


def curve_segments_flat(region):
    """All boundary segments of a region, every loop, for its extent."""
    segs = []
    for loop in region.GetBoundaries():
        for curve in loop:
            segs.extend(curve_segments(curve))
    return segs
