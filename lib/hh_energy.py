"""HH Energy model setup: filled region type, view template, 3D view and
zone plans per level.

Every function takes the document, finds its element by name and creates it
when missing, so running them again only brings settings back to standard.
Callers own the transaction.
"""
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB
from System.Collections.Generic import List

FILLED_REGION_NAME = "HH Energy"
VIEW_NAME = "HH Energy"
TEMPLATE_NAME = "HH_ENERGY_3D"
# Same names as CFG_CreateViews in Grasshopper, so both find the same views.
ZONE_PLAN_PREFIX = "HH_ENERGY - "
GREEN = (0, 180, 0)
TRANSPARENCY = 50

VISIBLE_CATEGORIES = [
    DB.BuiltInCategory.OST_Walls,
    DB.BuiltInCategory.OST_Windows,
    DB.BuiltInCategory.OST_Roofs,
    DB.BuiltInCategory.OST_Doors,
    DB.BuiltInCategory.OST_Levels,
    DB.BuiltInCategory.OST_DetailComponents,
]

VIEW_PARAMETERS = [
    ("HH View Group", "Energy Analysis"),
    ("HH View Subgroup", "3D Views"),
    ("HH View Type", "02-Coordination"),
]

ZONE_PLAN_PARAMETERS = [
    ("HH View Group", "Energy Analysis"),
    ("HH View Subgroup", "Floor Plans"),
    ("HH View Type", "02-Coordination"),
]

CONTROLLED_TEMPLATE_PARAMETERS = [
    DB.BuiltInParameter.VIS_GRAPHICS_MODEL,
    DB.BuiltInParameter.VIS_GRAPHICS_ANNOTATION,
]


def _id_value(element_id):
    value = getattr(element_id, "Value", None)
    return element_id.IntegerValue if value is None else value


def _name(element):
    return DB.Element.Name.__get__(element)


def _solid_fill_id(doc):
    for pattern in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement):
        fill = pattern.GetFillPattern()
        if fill.IsSolidFill and fill.Target == DB.FillPatternTarget.Drafting:
            return pattern.Id
    raise LookupError("No drafting solid fill pattern in this model.")


def _find_view(doc, name, is_template):
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
        if view.IsTemplate == is_template and view.Name == name:
            return view
    return None


def ensure_filled_region_type(doc):
    """Return the HH Energy filled region type: solid green, not masking.

    Revit keeps transparency per view, not on the type; see
    apply_filled_region_transparency.
    """
    types = list(DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType))
    region_type = next((t for t in types if _name(t) == FILLED_REGION_NAME), None)
    if region_type is None:
        region_type = types[0].Duplicate(FILLED_REGION_NAME)
    region_type.ForegroundPatternId = _solid_fill_id(doc)
    region_type.ForegroundPatternColor = DB.Color(*GREEN)
    region_type.BackgroundPatternId = DB.ElementId.InvalidElementId
    region_type.IsMasking = False
    return region_type


def _transparency_overrides():
    overrides = DB.OverrideGraphicSettings()
    overrides.SetSurfaceTransparency(TRANSPARENCY)
    return overrides


def apply_filled_region_transparency(doc, view):
    """Set 50% transparency on every HH Energy filled region in view.

    Returns how many regions were overridden.
    """
    region_type = ensure_filled_region_type(doc)
    regions = [
        region for region in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion)
        if region.GetTypeId() == region_type.Id
    ]
    for region in regions:
        overrides = view.GetElementOverrides(region.Id)
        overrides.SetSurfaceTransparency(TRANSPARENCY)
        view.SetElementOverrides(region.Id, overrides)
    return len(regions)


def _set_view_parameters(view, values=VIEW_PARAMETERS):
    for name, value in values:
        parameter = view.LookupParameter(name)
        if parameter is not None and not parameter.IsReadOnly:
            parameter.Set(value)


def missing_view_parameters(view):
    """Return the HH view parameter names this model has not bound to views."""
    return [name for name, _ in VIEW_PARAMETERS if view.LookupParameter(name) is None]


def _three_d_family_type_id(doc):
    for view_type in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        if view_type.ViewFamily == DB.ViewFamily.ThreeDimensional:
            return view_type.Id
    raise LookupError("No 3D view type in this model.")


def ensure_view_template(doc):
    """Return the HH_ENERGY_3D template.

    It controls only V/G Model, V/G Annotation and the HH View Group,
    Subgroup and Type parameters, and shows only walls, windows, roofs,
    doors, levels and detail items (filled regions).
    """
    template = _find_view(doc, TEMPLATE_NAME, True)
    if template is None:
        scratch = DB.View3D.CreateIsometric(doc, _three_d_family_type_id(doc))
        template = scratch.CreateViewTemplate()
        template.Name = TEMPLATE_NAME
        doc.Delete(scratch.Id)

    _set_view_parameters(template)
    controlled = set(int(p) for p in CONTROLLED_TEMPLATE_PARAMETERS)
    for name, _ in VIEW_PARAMETERS:
        parameter = template.LookupParameter(name)
        if parameter is not None:
            controlled.add(_id_value(parameter.Id))
    non_controlled = [
        pid for pid in template.GetTemplateParameterIds()
        if _id_value(pid) not in controlled
    ]
    template.SetNonControlledTemplateParameterIds(List[DB.ElementId](non_controlled))

    visible = set(int(c) for c in VISIBLE_CATEGORIES)
    for category in doc.Settings.Categories:
        if category.CategoryType not in (DB.CategoryType.Model, DB.CategoryType.Annotation):
            continue
        if not template.CanCategoryBeHidden(category.Id):
            continue
        template.SetCategoryHidden(category.Id, _id_value(category.Id) not in visible)

    template.SetCategoryOverrides(
        DB.ElementId(DB.BuiltInCategory.OST_DetailComponents), _transparency_overrides()
    )
    return template


def ensure_3d_view(doc, template=None):
    """Return the HH Energy 3D view, with its HH view parameters set and the
    HH Energy template applied."""
    view = _find_view(doc, VIEW_NAME, False)
    if view is None:
        view = DB.View3D.CreateIsometric(doc, _three_d_family_type_id(doc))
        view.Name = VIEW_NAME
    if template is None:
        template = ensure_view_template(doc)
    view.ViewTemplateId = DB.ElementId.InvalidElementId
    _set_view_parameters(view)
    view.ViewTemplateId = template.Id
    return view


def _floor_plan_family_type_id(doc):
    for view_type in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        if view_type.ViewFamily == DB.ViewFamily.FloorPlan:
            return view_type.Id
    raise LookupError("No floor plan view type in this model.")


def all_zone_plans(doc):
    """Every HH_ENERGY - <level> floor plan, lowest level first. The name
    must match its level exactly, so a duplicate such as "... Copy 1"
    doesn't count its zones twice."""
    plans = [
        view for view in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan)
        if not view.IsTemplate and view.ViewType == DB.ViewType.FloorPlan
        and view.GenLevel is not None and view.Name == ZONE_PLAN_PREFIX + view.GenLevel.Name
    ]
    return sorted(plans, key=lambda view: (view.GenLevel.ProjectElevation, view.Name))


def zone_plans(doc, level_names=None):
    """Return the zone plans of the chosen levels (all of them when none
    were ever chosen), lowest level first.

    This order sets the {view;zone} paths written for Grasshopper, whose
    views come from the same chosen levels, so every caller that reads zones
    must get its views from here. Plans of levels taken off the list stay in
    the model but are skipped.
    """
    plans = all_zone_plans(doc)
    if level_names is None:
        return plans
    chosen = set(level_names)
    return [view for view in plans if view.GenLevel.Name in chosen]


def levels_by_elevation(doc):
    return sorted(DB.FilteredElementCollector(doc).OfClass(DB.Level),
                  key=lambda level: level.ProjectElevation)


def ensure_zone_plans(doc, levels=None):
    """Return one HH_ENERGY - <level> floor plan per level (every level when
    none are given), lowest level first.

    Uses the same names as CFG_CreateViews in Grasshopper, so views made by
    either are reused, and gives them the HH view parameters for floor plans.
    """
    existing = dict(
        (view.Name, view) for view in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan)
        if not view.IsTemplate and view.ViewType == DB.ViewType.FloorPlan
    )
    if levels is None:
        levels = DB.FilteredElementCollector(doc).OfClass(DB.Level)
    levels = sorted(levels, key=lambda level: level.ProjectElevation)
    family_type_id = None
    plans = []
    for level in levels:
        name = ZONE_PLAN_PREFIX + level.Name
        plan = existing.get(name)
        if plan is None:
            if family_type_id is None:
                family_type_id = _floor_plan_family_type_id(doc)
            plan = DB.ViewPlan.Create(doc, family_type_id, level.Id)
            plan.Name = name
        _set_view_parameters(plan, ZONE_PLAN_PARAMETERS)
        plans.append(plan)
    return plans


def setup_all(doc, levels=None):
    """Create or update all HH Energy elements, with zone plans for levels.
    Returns them by role."""
    region_type = ensure_filled_region_type(doc)
    template = ensure_view_template(doc)
    view = ensure_3d_view(doc, template)
    plans = ensure_zone_plans(doc, levels)
    return {
        "filled_region_type": region_type, "template": template, "view": view,
        "zone_plans": plans,
    }
