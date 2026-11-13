"""Snap zone edges that are meant to be one wall onto a single line.

Zones drawn as filled regions often miss each other by a sliver: a shared
wall ends up as an overlap or a gap, and nudging one point by hand just turns
one into the other. Moving points to the nearest point on the neighbour
(what a Rhino snap does) bends angled walls, so this moves whole edges:

1. Edges from different zones on a level that are nearly parallel, within
   the snap distance of each other and overlapping along their length are
   grouped as one wall.
2. Each group gets one line: the edge with the most zones already lying on
   it (so two zones that agree outvote one that doesn't), then the most
   length on it, then the longest.
3. Every other edge in the group moves onto that line, and its corners are
   rebuilt where the new line meets the neighbouring edges' lines. A
   neighbouring angled wall keeps its angle; the corner just slides along it.
4. A zone is left alone, and listed for fixing by hand, when a corner would
   move far (a very sharp angle), an edge would collapse or flip, the
   outline would cross itself, its area would change by more than
   MAX_AREA_CHANGE, or a moved edge meets a curve (arcs and splines are
   never moved).

The geometry here is plain Python on plan points in feet, so it can be
tested outside Revit; the Revit part reads and rebuilds the filled regions.
"""
import math

import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB
from System.Collections.Generic import List

import hh_energy

DEFAULT_SNAP_TOL = 2.0 / 12.0   # feet (2"); edges further apart are separate walls
ANGLE_TOL_DEG = 1.0             # edges more skewed than this are different walls
MIN_SHARED = 0.03               # feet the edges must run alongside each other
MATCH_TOL = 0.003               # feet; edges this close already coincide
CORNER_MIN_DEG = 10.0           # flatter corners are projected, not intersected
MAX_MOVE_FACTOR = 4.0           # a corner may move this many snap distances
MAX_AREA_CHANGE = 0.02          # fraction of the zone's area
MIN_EDGE = 0.01                 # feet; shorter edges count as collapsed
MOVE_EPS = 1e-6                 # feet; smaller moves are no change

SIN_ANGLE = math.sin(math.radians(ANGLE_TOL_DEG))
SIN_CORNER = math.sin(math.radians(CORNER_MIN_DEG))


# -- Plain-Python plan geometry ---------------------------------------
#
# A zone for snapping is {"key", "level", "name", "loops"}; each loop is a
# list of segments in order, and a segment is
#   {"kind": "line", "p0": (x, y), "p1": (x, y)} or
#   {"kind": "fixed", "pts": [(x, y), ...], ...}   (arc, spline: never moved)

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _unit(v):
    length = math.hypot(v[0], v[1])
    return (v[0] / length, v[1] / length) if length > 1e-12 else (0.0, 0.0)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def seg_start(seg):
    return seg["p0"] if seg["kind"] == "line" else seg["pts"][0]


def seg_points(seg):
    return [seg["p0"], seg["p1"]] if seg["kind"] == "line" else list(seg["pts"])


def loop_points(loop):
    pts = []
    for seg in loop:
        for p in seg_points(seg):
            if not pts or _dist(p, pts[-1]) > 1e-9:
                pts.append(p)
    if len(pts) > 1 and _dist(pts[0], pts[-1]) <= 1e-9:
        pts.pop()
    return pts


def polygon_area(pts):
    total = 0.0
    for k in range(len(pts)):
        total += _cross(pts[k], pts[(k + 1) % len(pts)])
    return abs(total) / 2.0


def zone_area(loops):
    """Outer loop minus holes: the largest loop is the outer one."""
    areas = sorted((polygon_area(loop_points(loop)) for loop in loops), reverse=True)
    return areas[0] - sum(areas[1:]) if areas else 0.0


def line_distance(p, origin, direction):
    """Distance from p to the infinite line through origin along direction."""
    return abs(_cross(_sub(p, origin), direction))


def project(p, origin, direction):
    t = _dot(_sub(p, origin), direction)
    return (origin[0] + direction[0] * t, origin[1] + direction[1] * t)


def intersect(o1, d1, o2, d2):
    """Where two infinite lines cross, or None when nearly parallel."""
    denom = _cross(d1, d2)
    if abs(denom) < SIN_CORNER:
        return None
    t = _cross(_sub(o2, o1), d2) / denom
    return (o1[0] + d1[0] * t, o1[1] + d1[1] * t)


def _segments_cross(a, b, c, d):
    """True when segments ab and cd properly cross or touch."""
    def orient(p, q, r):
        v = _cross(_sub(q, p), _sub(r, p))
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    def on(p, q, r):
        return (min(p[0], r[0]) - 1e-12 <= q[0] <= max(p[0], r[0]) + 1e-12 and
                min(p[1], r[1]) - 1e-12 <= q[1] <= max(p[1], r[1]) + 1e-12)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if o1 != o2 and o3 != o4:
        return True
    return ((o1 == 0 and on(a, c, b)) or (o2 == 0 and on(a, d, b)) or
            (o3 == 0 and on(c, a, d)) or (o4 == 0 and on(c, b, d)))


def self_intersects(pts):
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            if _segments_cross(a, b, pts[j], pts[(j + 1) % n]):
                return True
    return False


# -- Grouping edges into walls ----------------------------------------

class Edge(object):
    def __init__(self, zone_index, loop_index, seg_index, p0, p1):
        self.zone_index = zone_index
        self.loop_index = loop_index
        self.seg_index = seg_index
        self.p0 = p0
        self.p1 = p1
        self.direction = _unit(_sub(p1, p0))
        self.length = _dist(p0, p1)


def _same_wall(e, f, tol):
    """Nearly parallel, within tol, and running alongside each other."""
    if abs(_cross(e.direction, f.direction)) > SIN_ANGLE:
        return False
    longer, shorter = (e, f) if e.length >= f.length else (f, e)
    if max(line_distance(shorter.p0, longer.p0, longer.direction),
           line_distance(shorter.p1, longer.p0, longer.direction)) > tol:
        return False
    t0 = _dot(_sub(shorter.p0, longer.p0), longer.direction)
    t1 = _dot(_sub(shorter.p1, longer.p0), longer.direction)
    shared = min(max(t0, t1), longer.length) - max(min(t0, t1), 0.0)
    return shared > MIN_SHARED


def _edges(zones):
    edges = []
    for zi, zone in enumerate(zones):
        for li, loop in enumerate(zone["loops"]):
            for si, seg in enumerate(loop):
                if seg["kind"] == "line" and _dist(seg["p0"], seg["p1"]) > MIN_EDGE:
                    edges.append(Edge(zi, li, si, seg["p0"], seg["p1"]))
    return edges


def wall_groups(zones, tol):
    """Lists of edges that are one wall: edges of different zones on the
    same level, joined through any chain of same-wall pairs."""
    edges = _edges(zones)
    parent = list(range(len(edges)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    grow = tol + MIN_SHARED
    boxes = [(min(e.p0[0], e.p1[0]) - grow, min(e.p0[1], e.p1[1]) - grow,
              max(e.p0[0], e.p1[0]) + grow, max(e.p0[1], e.p1[1]) + grow) for e in edges]
    for i in range(len(edges)):
        for j in range(i + 1, len(edges)):
            e, f = edges[i], edges[j]
            if e.zone_index == f.zone_index or \
                    zones[e.zone_index]["level"] != zones[f.zone_index]["level"]:
                continue
            a, b = boxes[i], boxes[j]
            if a[0] > b[2] or b[0] > a[2] or a[1] > b[3] or b[1] > a[3]:
                continue
            if _same_wall(e, f, tol):
                parent[find(i)] = find(j)
    groups = {}
    for i, e in enumerate(edges):
        groups.setdefault(find(i), []).append(e)
    return [g for g in groups.values() if len(set(e.zone_index for e in g)) > 1]


def reference_edge(group):
    """The edge whose line the group snaps to: the most zones already on
    it, then the most length on it, then the longest edge, then the first
    zone (so the result is repeatable)."""
    def score(e):
        on_line = [f for f in group
                   if abs(_cross(e.direction, f.direction)) <= SIN_ANGLE and
                   max(line_distance(f.p0, e.p0, e.direction),
                       line_distance(f.p1, e.p0, e.direction)) <= MATCH_TOL]
        return (len(set(f.zone_index for f in on_line)), sum(f.length for f in on_line),
                e.length, -e.zone_index, -e.seg_index)
    return max(group, key=score)


# -- Rebuilding a zone -------------------------------------------------

def _rebuild_loop(loop, targets):
    """New loop with the target lines applied, or (None, reason).
    targets: segment index -> (origin, direction)."""
    n = len(loop)
    lines = []
    for si, seg in enumerate(loop):
        if seg["kind"] != "line":
            lines.append(None)
        elif si in targets:
            lines.append(targets[si])
        else:
            lines.append((seg["p0"], _unit(_sub(seg["p1"], seg["p0"]))))

    vertices = []
    for si in range(n):
        prev_i = (si - 1) % n
        old = seg_start(loop[si])
        moved_here = si in targets or prev_i in targets
        if not moved_here:
            vertices.append(old)
            continue
        if lines[si] is None or lines[prev_i] is None:
            return None, "a moved edge meets a curved edge"
        corner = intersect(lines[prev_i][0], lines[prev_i][1], lines[si][0], lines[si][1])
        if corner is None:
            # The two edges are nearly in line: slide the corner onto the
            # moved one instead of intersecting.
            o, d = lines[si] if si in targets else lines[prev_i]
            corner = project(old, o, d)
        vertices.append(corner)

    new_loop = []
    for si, seg in enumerate(loop):
        if seg["kind"] != "line":
            new_loop.append(seg)
            continue
        p0, p1 = vertices[si], vertices[(si + 1) % n]
        old_dir = _sub(seg["p1"], seg["p0"])
        if _dist(p0, p1) < MIN_EDGE:
            return None, "an edge would shrink to nothing"
        if _dot(_sub(p1, p0), old_dir) <= 0:
            return None, "an edge would flip"
        new_seg = dict(seg)
        new_seg["p0"], new_seg["p1"] = p0, p1
        new_loop.append(new_seg)
    return new_loop, None


class Proposal(object):
    """What snapping would do to one zone."""

    def __init__(self, zone):
        self.zone = zone
        self.loops = None           # rebuilt loops, when acceptable
        self.edges_moved = 0
        self.edge_move = 0.0        # largest edge offset, feet
        self.corner_move = 0.0      # largest corner move, feet
        self.partners = []          # names of the zones it snaps to
        self.area_before = zone_area(zone["loops"])
        self.area_after = self.area_before
        self.problem = None

    @property
    def area_change(self):
        return (self.area_after - self.area_before) / self.area_before if self.area_before else 0.0


def propose(zones, tol=DEFAULT_SNAP_TOL):
    """A Proposal for every zone that has an edge to move, in zone order."""
    targets = {}            # (zone, loop, seg) -> (origin, direction, offset, partner)
    for group in wall_groups(zones, tol):
        ref = reference_edge(group)
        for e in group:
            if e is ref:
                continue
            offset = max(line_distance(e.p0, ref.p0, ref.direction),
                         line_distance(e.p1, ref.p0, ref.direction))
            # Chains can drift: only members within tol of the chosen line move.
            if offset <= MOVE_EPS or offset > tol:
                continue
            targets[(e.zone_index, e.loop_index, e.seg_index)] = (
                ref.p0, ref.direction, offset, zones[ref.zone_index]["name"])

    proposals = []
    for zi, zone in enumerate(zones):
        mine = dict((k, v) for k, v in targets.items() if k[0] == zi)
        if not mine:
            continue
        proposal = Proposal(zone)
        proposal.edges_moved = len(mine)
        proposal.edge_move = max(v[2] for v in mine.values())
        proposal.partners = sorted(set(v[3] for v in mine.values()))
        new_loops = []
        for li, loop in enumerate(zone["loops"]):
            loop_targets = dict((k[2], (v[0], v[1])) for k, v in mine.items() if k[1] == li)
            if not loop_targets:
                new_loops.append(loop)
                continue
            new_loop, problem = _rebuild_loop(loop, loop_targets)
            if problem:
                proposal.problem = problem
                break
            proposal.corner_move = max([proposal.corner_move] + [
                _dist(seg_start(a), seg_start(b)) for a, b in zip(loop, new_loop)])
            new_loops.append(new_loop)
        if proposal.problem is None:
            proposal.problem = _check(proposal, new_loops, tol)
        if proposal.problem is None:
            proposal.loops = new_loops
        proposals.append(proposal)
    return proposals


def _check(proposal, new_loops, tol):
    if proposal.corner_move > MAX_MOVE_FACTOR * tol:
        return "a corner would move {:.2f} ft (sharp angle)".format(proposal.corner_move)
    for loop in new_loops:
        if self_intersects(loop_points(loop)):
            return "its outline would cross itself"
    proposal.area_after = zone_area(new_loops)
    if abs(proposal.area_change) > MAX_AREA_CHANGE:
        return "its area would change by {:.1f}%".format(100 * proposal.area_change)
    return None


# -- Revit -------------------------------------------------------------

def _xy(p):
    return (p.X, p.Y)


def snap_zones(zones):
    """Snapping input from hh_energy_zones.collect_zones (conversion 1.0):
    lines become movable segments; arcs and splines are kept as they are."""
    out = []
    for zone in zones:
        loops = []
        z = None
        for loop in zone["region"].GetBoundaries():
            segs = []
            for curve in loop:
                if z is None:
                    z = curve.GetEndPoint(0).Z
                if isinstance(curve, DB.Line):
                    segs.append({"kind": "line", "p0": _xy(curve.GetEndPoint(0)),
                                 "p1": _xy(curve.GetEndPoint(1))})
                else:
                    segs.append({"kind": "fixed", "pts": [_xy(p) for p in curve.Tessellate()],
                                 "curve": curve})
            if segs:
                loops.append(segs)
        if loops:
            out.append({"key": zone["region"].Id, "level": zone["level"], "name": zone["name"],
                        "loops": loops, "z": z, "zone": zone})
    return out


def _curve_loops(snap_zone, loops):
    z = snap_zone["z"]
    result = List[DB.CurveLoop]()
    for loop in loops:
        curve_loop = DB.CurveLoop()
        for seg in loop:
            if seg["kind"] == "line":
                curve_loop.Append(DB.Line.CreateBound(
                    DB.XYZ(seg["p0"][0], seg["p0"][1], z), DB.XYZ(seg["p1"][0], seg["p1"][1], z)))
            else:
                curve_loop.Append(seg["curve"])
        result.Add(curve_loop)
    return result


def _copy_settings(view, old, new):
    view.SetElementOverrides(new.Id, view.GetElementOverrides(old.Id))
    try:
        new.SetLineStyleId(old.GetLineStyleId())
    except Exception:
        pass
    for param in old.Parameters:
        if param.IsReadOnly or not param.HasValue or param.StorageType != DB.StorageType.String:
            continue
        target = new.get_Parameter(param.Definition)
        if target is not None and not target.IsReadOnly:
            try:
                target.Set(param.AsString())
            except Exception:
                pass    # e.g. a parameter Revit manages itself; not worth failing the snap


def apply(doc, proposals):
    """Rebuild the snapped regions. Needs an open transaction.

    Revit can't edit a filled region's boundary, so regions are recreated.
    Zones are numbered by element id order, which feeds the Grasshopper
    paths and the saved Zone Heights choices, so every region in an affected
    view is recreated in its original order to keep that numbering.
    Returns how many zones were snapped."""
    by_region = dict((p.zone["key"], p) for p in proposals if p.loops)
    views = {}
    for proposal in by_region.values():
        view = proposal.zone["zone"]["view"]
        views[view.Id] = view
    old_ids = []
    for view in views.values():
        regions = sorted(
            (r for r in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion)
             if r.OwnerViewId == view.Id),
            key=lambda r: hh_energy._id_value(r.Id))
        for region in regions:
            proposal = by_region.get(region.Id)
            loops = (_curve_loops(proposal.zone, proposal.loops) if proposal
                     else region.GetBoundaries())
            new = DB.FilledRegion.Create(doc, region.GetTypeId(), view.Id, loops)
            _copy_settings(view, region, new)
            old_ids.append(region.Id)
    if old_ids:
        doc.Delete(List[DB.ElementId](old_ids))
    return len(by_region)
