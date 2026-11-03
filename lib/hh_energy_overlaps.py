"""Find HH Energy filled regions that overlap each other on the same level.

Only filled regions of the HH Energy type, drawn in area plans whose name
starts with "HH Energy", are checked. A region's level is its area plan's
level, and regions in all HH Energy area plans of a level are compared with
each other. Regions that only touch along an edge do not count.
"""
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB
from System.Collections.Generic import List

import hh_energy

AREA_PLAN_PREFIX = "HH Energy"

EXTRUSION_HEIGHT = 1.0
MIN_OVERLAP_AREA = 0.01


class RegionInfo(object):
    def __init__(self, region, view, level, solid, box):
        self.region = region
        self.view = view
        self.level = level
        self.solid = solid
        self.box = box


class Overlap(object):
    def __init__(self, first, second, area):
        self.first = first
        self.second = second
        self.area = area


def _flat_solid(region):
    loops = list(region.GetBoundaries())
    if not loops:
        return None
    z = loops[0].GetPlane().Origin.Z
    move = DB.Transform.CreateTranslation(DB.XYZ(0, 0, -z))
    flat = List[DB.CurveLoop]([DB.CurveLoop.CreateViaTransform(loop, move) for loop in loops])
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(flat, DB.XYZ.BasisZ, EXTRUSION_HEIGHT)


def _xy_box(solid):
    box = solid.GetBoundingBox()
    lo = box.Transform.OfPoint(box.Min)
    hi = box.Transform.OfPoint(box.Max)
    return (min(lo.X, hi.X), min(lo.Y, hi.Y), max(lo.X, hi.X), max(lo.Y, hi.Y))


def _boxes_meet(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def hh_energy_type_ids(doc):
    """Return the ids of filled region types named HH Energy."""
    return set(
        t.Id for t in DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType)
        if DB.Element.Name.GetValue(t) == hh_energy.FILLED_REGION_NAME
    )


def hh_energy_area_plans(doc):
    """Return the area plans whose name starts with HH Energy."""
    return [
        view for view in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan)
        if not view.IsTemplate
        and view.ViewType == DB.ViewType.AreaPlan
        and view.Name.startswith(AREA_PLAN_PREFIX)
    ]


def collect_regions(doc, type_ids, views):
    """Return (regions by level name, regions that could not be read) for
    filled regions of type_ids drawn in views."""
    by_level = {}
    unreadable = []
    for view in views:
        level = view.GenLevel
        if level is None:
            continue
        for region in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion):
            if region.GetTypeId() not in type_ids or region.OwnerViewId != view.Id:
                continue
            _add_region(by_level, unreadable, region, view, level)
    return by_level, unreadable


def _add_region(by_level, unreadable, region, view, level):
    try:
        solid = _flat_solid(region)
    except Exception:
        solid = None
    if solid is None or solid.Volume <= 0:
        unreadable.append((region, view))
        return
    info = RegionInfo(region, view, level, solid, _xy_box(solid))
    by_level.setdefault(level.Name, []).append(info)


def find_overlaps(regions):
    """Return (overlaps, pairs that failed) for one level's RegionInfo list."""
    overlaps = []
    failed = []
    for i, first in enumerate(regions):
        for second in regions[i + 1:]:
            if not _boxes_meet(first.box, second.box):
                continue
            try:
                common = DB.BooleanOperationsUtils.ExecuteBooleanOperation(
                    first.solid, second.solid, DB.BooleanOperationsType.Intersect
                )
            except Exception:
                failed.append((first, second))
                continue
            area = common.Volume / EXTRUSION_HEIGHT if common else 0.0
            if area > MIN_OVERLAP_AREA:
                overlaps.append(Overlap(first, second, area))
    return overlaps, failed


def check_document(doc, type_ids, views):
    """Return a dict: level name -> (region count, overlaps, failed pairs),
    plus the list of unreadable regions."""
    by_level, unreadable = collect_regions(doc, type_ids, views)
    report = {}
    for level_name, regions in by_level.items():
        overlaps, failed = find_overlaps(regions)
        report[level_name] = (len(regions), overlaps, failed)
    return report, unreadable
