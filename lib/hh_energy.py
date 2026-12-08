"""HH Energy model setup: filled region type, the 3D view template, the HH
Energy 3D view with the apertures and shades lists highlighted in it, and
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

# Shown in the HH Energy 3D view. Names, not members, so a category this
# Revit version doesn't have (Hardscape, Vertical Circulation) is skipped.
VISIBLE_CATEGORIES = [
    "OST_Ceilings", "OST_Columns", "OST_StructuralColumns",
    "OST_CurtainWallPanels", "OST_CurtaSystem", "OST_CurtainWallMullions",
    "OST_DetailComponents", "OST_Doors", "OST_Floors", "OST_GenericModel",
    "OST_Hardscape", "OST_Mass", "OST_Roofs", "OST_Stairs",
    "OST_VerticalCirculation", "OST_Walls", "OST_Windows", "OST_Levels",
]

# The apertures and shades sent to Grasshopper: two Revit selection sets,
# painted in the HH Energy view with per-element overrides (only the changed
# elements redraw, where a filter change redraws the whole view). An element
# is in one list at most. CFG_SelectionSets in Grasshopper reads them.
APERTURE_SET = "HH Energy Apertures"
SHADE_SET = "HH Energy Shades"
# Same as the apertures and shades layers of CFG_Bake in Rhino.
LIST_COLORS = {APERTURE_SET: (0, 255, 255), SHADE_SET: (240, 130, 30)}

# Same as WNDW_LoadGeo / WNDW_GlassFilter in Grasshopper.
EXTERIOR_WALL_FUNCTIONS = (1, 2)  # WallFunction Exterior, Foundation
GLASS_KEYWORDS = ("glass", "glazing", "glaz")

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


def find_3d_view(doc, name):
    """The 3D view (not a template) called name, or None."""
    return _find_view(doc, name, False)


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


def _category_ids(names):
    ids = set()
    for name in names:
        member = getattr(DB.BuiltInCategory, name, None)
        if member is not None:
            ids.add(int(member))
    return ids


def ensure_view_template(doc):
    """Return the HH_ENERGY_3D template.

    It controls only V/G Model, V/G Annotation and the HH View Group,
    Subgroup and Type parameters, and shows only VISIBLE_CATEGORIES.
    """
    template = _find_view(doc, TEMPLATE_NAME, True)
    if template is None:
        scratch = DB.View3D.CreateIsometric(doc, _three_d_family_type_id(doc))
        template = scratch.CreateViewTemplate()
        template.Name = TEMPLATE_NAME
        doc.Delete(scratch.Id)

    _set_view_parameters(template)
    controlled = set(int(p) for p in CONTROLLED_TEMPLATE_PARAMETERS)
    for parameter_name, _ in VIEW_PARAMETERS:
        parameter = template.LookupParameter(parameter_name)
        if parameter is not None:
            controlled.add(_id_value(parameter.Id))
    non_controlled = [
        pid for pid in template.GetTemplateParameterIds()
        if _id_value(pid) not in controlled
    ]
    template.SetNonControlledTemplateParameterIds(List[DB.ElementId](non_controlled))

    visible = _category_ids(VISIBLE_CATEGORIES)
    plain = DB.OverrideGraphicSettings()
    for category in doc.Settings.Categories:
        if category.CategoryType not in (DB.CategoryType.Model, DB.CategoryType.Annotation):
            continue
        if template.CanCategoryBeHidden(category.Id):
            template.SetCategoryHidden(category.Id, _id_value(category.Id) not in visible)
        # Clears the ghosting an earlier version put on this template.
        if (category.CategoryType == DB.CategoryType.Model
                and template.IsCategoryOverridable(category.Id)):
            template.SetCategoryOverrides(category.Id, plain)

    template.SetCategoryOverrides(
        DB.ElementId(DB.BuiltInCategory.OST_DetailComponents), _transparency_overrides()
    )
    # An earlier version painted the lists with filters on this template.
    for set_name in (APERTURE_SET, SHADE_SET):
        selection = find_selection_set(doc, set_name)
        if selection is not None and template.IsFilterApplied(selection.Id):
            template.RemoveFilter(selection.Id)
    return template


def find_selection_set(doc, name):
    for found in DB.FilteredElementCollector(doc).OfClass(DB.SelectionFilterElement):
        if found.Name == name:
            return found
    return None


def ensure_selection_set(doc, name):
    """(selection set called name, True if it was just created)."""
    found = find_selection_set(doc, name)
    if found is not None:
        return found, False
    return DB.SelectionFilterElement.Create(doc, name), True


def _list_overrides(doc, set_name):
    overrides = DB.OverrideGraphicSettings()
    overrides.SetSurfaceForegroundPatternId(_solid_fill_id(doc))
    overrides.SetSurfaceForegroundPatternColor(DB.Color(*LIST_COLORS[set_name]))
    return overrides


def _painted_colors():
    return set(LIST_COLORS.values())


def paint_lists(doc, view):
    """Colour every list member in view, and clear the colour from elements
    no longer in a list. The whole view: 3D View runs it, Add and Remove
    only repaint what they change."""
    members = {}
    for set_name in (APERTURE_SET, SHADE_SET):
        overrides = _list_overrides(doc, set_name)
        for element_id in list_ids(doc, set_name):
            members[_id_value(element_id)] = (element_id, overrides)
    plain = DB.OverrideGraphicSettings()
    colors = _painted_colors()
    for element in DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType():
        if _id_value(element.Id) in members:
            continue
        color = view.GetElementOverrides(element.Id).SurfaceForegroundPatternColor
        if color.IsValid and (color.Red, color.Green, color.Blue) in colors:
            view.SetElementOverrides(element.Id, plain)
    for element_id, overrides in members.values():
        view.SetElementOverrides(element_id, overrides)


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
    # Coarse: picking doesn't need family detail, and the view redraws faster.
    try:
        view.DetailLevel = DB.ViewDetailLevel.Coarse
    except Exception:
        pass
    return view


# ---- starting rules for the lists ----
# The rules look only at what the HH Energy view draws (its design option,
# hidden elements and categories), so a list never starts with something
# nobody can see there - another design option's roof, say. CFG_SelectionSets
# sends only what the view draws as well.

def _collector(doc, view):
    if view is None:
        return DB.FilteredElementCollector(doc)
    return DB.FilteredElementCollector(doc, view.Id)


def _elements(doc, category, view=None):
    return _collector(doc, view).OfCategory(category).WhereElementIsNotElementType()


def _exterior_type(doc, wall):
    wall_type = doc.GetElement(wall.GetTypeId())
    function = wall_type.get_Parameter(DB.BuiltInParameter.FUNCTION_PARAM) if wall_type else None
    return function is not None and function.AsInteger() in EXTERIOR_WALL_FUNCTIONS


def _in_exterior_host(doc, element):
    """Hosted in an exterior or foundation wall, or in a roof (skylights).
    Unhosted elements don't count."""
    host = getattr(element, "Host", None)
    if isinstance(host, DB.Wall):
        return _exterior_type(doc, host)
    return isinstance(host, DB.RoofBase)


def _is_glazed(doc, element):
    """A material of the element or its type matches GLASS_KEYWORDS."""
    ids = list(element.GetMaterialIds(False))
    element_type = doc.GetElement(element.GetTypeId())
    if element_type is not None:
        ids.extend(element_type.GetMaterialIds(False))
    for material_id in ids:
        material = doc.GetElement(material_id)
        name = (material.Name if material is not None else "").lower()
        if any(keyword in name for keyword in GLASS_KEYWORDS):
            return True
    return False


def _curtain_grids(element):
    """The curtain grids of a curtain wall, curtain system or sloped glazing
    roof; [] for anything else."""
    if isinstance(element, DB.Wall):
        try:
            grid = element.CurtainGrid
        except Exception:  # stacked walls
            grid = None
        return [grid] if grid is not None else []
    if isinstance(element, (DB.CurtainSystem, DB.RoofBase)):
        try:
            return [g for g in (element.CurtainGrids or []) if g is not None]
        except Exception:
            return []
    return []


def _curtain_panel_ids(doc, grid):
    # Glazed and other system panels only; wall-type panels are left out,
    # as in WNDW_LoadGeo.
    ids = []
    for panel_id in grid.GetPanelIds():
        panel = doc.GetElement(panel_id)
        if isinstance(panel, DB.Panel):
            ids.append(panel.Id)
    return ids


def aperture_rule_ids(doc, view=None):
    """Ids the apertures list starts with: windows and glazed doors in
    exterior or foundation walls (or roofs), and the panels of exterior or
    foundation curtain walls and of curtain systems. Only what view draws,
    when given."""
    ids = []
    for element in _elements(doc, DB.BuiltInCategory.OST_Windows, view):
        if _in_exterior_host(doc, element):
            ids.append(element.Id)
    for element in _elements(doc, DB.BuiltInCategory.OST_Doors, view):
        if _in_exterior_host(doc, element) and _is_glazed(doc, element):
            ids.append(element.Id)
    for wall in _collector(doc, view).OfClass(DB.Wall):
        grids = _curtain_grids(wall)
        if grids and _exterior_type(doc, wall):
            ids.extend(_curtain_panel_ids(doc, grids[0]))
    for system in _collector(doc, view).OfClass(DB.CurtainSystem):
        for grid in _curtain_grids(system):
            ids.extend(_curtain_panel_ids(doc, grid))
    return ids


ROOF_PARTS = ("OST_Roofs", "OST_Fascia", "OST_Gutter", "OST_RoofSoffit")


def shade_rule_ids(doc, view=None):
    """Ids the shades list starts with: every roof, fascia, gutter and
    soffit (that view draws, when given)."""
    ids = []
    for name in ROOF_PARTS:
        member = getattr(DB.BuiltInCategory, name, None)
        if member is not None:
            ids.extend(e.Id for e in _elements(doc, member, view))
    return ids


RULES = {APERTURE_SET: aperture_rule_ids, SHADE_SET: shade_rule_ids}


def _set_ids(selection, ids):
    selection.SetElementIds(List[DB.ElementId](list(ids)))


def list_ids(doc, set_name):
    selection = find_selection_set(doc, set_name)
    return list(selection.GetElementIds()) if selection is not None else []


def ensure_3d_views(doc, reset=False):
    """{"model": the HH Energy view}. Creates the apertures and shades lists
    and fills them from the starting rules when they are new, or when reset
    is True; otherwise they are kept as edited. Then the template and the
    view, with the lists painted in it."""
    # The view first, so the rules can look at what it draws.
    template = ensure_view_template(doc)
    view = ensure_3d_view(doc, template)
    doc.Regenerate()
    for set_name in (APERTURE_SET, SHADE_SET):
        selection, new = ensure_selection_set(doc, set_name)
        if new or reset:
            _set_ids(selection, RULES[set_name](doc, view))
    if reset:
        # A roof can't stay in both lists; the rules keep them apart anyway.
        shades = set(_id_value(i) for i in list_ids(doc, SHADE_SET))
        apertures = find_selection_set(doc, APERTURE_SET)
        _set_ids(apertures, [i for i in apertures.GetElementIds()
                             if _id_value(i) not in shades])
    paint_lists(doc, view)
    return {"model": view}


# ---- adding and removing ----

CURTAIN_PARTS = (DB.BuiltInCategory.OST_CurtainWallPanels, DB.BuiltInCategory.OST_CurtainWallMullions)


def _grid_member_values(host):
    values = set()
    for grid in _curtain_grids(host):
        for ids in (grid.GetPanelIds(), grid.GetMullionIds()):
            values.update(_id_value(i) for i in ids)
    return values


def curtain_hosts_of(doc, ids):
    """id value -> curtain wall or curtain system, for the ids that are
    panels, mullions or doors of one. Each element's own Host is tried first
    and checked against that wall's grid; only panels and mullions it doesn't
    lead back from are looked up across every curtain wall, so a selection
    without curtain parts costs nothing."""
    found, unresolved, grids = {}, set(), {}
    panel_categories = set(int(c) for c in CURTAIN_PARTS)
    for element_id in ids:
        element = doc.GetElement(element_id)
        if not isinstance(element, DB.FamilyInstance) or element.Category is None:
            continue
        value = _id_value(element_id)
        is_part = _id_value(element.Category.Id) in panel_categories
        host = getattr(element, "Host", None)
        if isinstance(host, (DB.Wall, DB.CurtainSystem)) and _curtain_grids(host):
            key = _id_value(host.Id)
            if key not in grids:
                grids[key] = _grid_member_values(host)
            # A door in a curtain wall may not be listed among its panels.
            if value in grids[key] or not is_part:
                found[value] = host
                continue
        if is_part:
            unresolved.add(value)
    if unresolved:
        owners = list(DB.FilteredElementCollector(doc).OfClass(DB.Wall))
        owners += list(DB.FilteredElementCollector(doc).OfClass(DB.CurtainSystem))
        for owner in owners:
            if not _curtain_grids(owner):
                continue
            for value in unresolved & _grid_member_values(owner):
                found[value] = owner
    return found


def _grid_panel_ids(doc, grid):
    # Every panel element on the grid, whatever its family (doors too);
    # walls used as infill panels are left out.
    ids = []
    for panel_id in grid.GetPanelIds():
        if isinstance(doc.GetElement(panel_id), DB.FamilyInstance):
            ids.append(panel_id)
    return ids


def expand_selection(doc, ids, whole_walls=True):
    """The model elements to add or remove for a selection: groups become
    their members; a curtain wall or curtain system becomes its panels (the
    wall element has almost no geometry, the glass is in the panels). With
    whole_walls, a panel, mullion or door picked in a curtain wall stands
    for the whole wall, since a click on one almost always lands on a
    panel. Views, annotation and types are dropped."""
    hosts = curtain_hosts_of(doc, ids) if whole_walls else {}
    out, seen = [], set()
    pending = list(ids)
    while pending:
        element_id = pending.pop(0)
        element = doc.GetElement(element_id)
        if isinstance(element, DB.Group):
            pending.extend(element.GetMemberIds())
            continue
        category = element.Category if element is not None else None
        if (category is None or category.CategoryType != DB.CategoryType.Model
                or isinstance(element, (DB.ElementType, DB.View))):
            continue
        host = hosts.get(_id_value(element_id))
        if host is not None:
            element = host
        grids = _curtain_grids(element) if isinstance(element, (DB.Wall, DB.CurtainSystem)) else []
        found = [i for grid in grids for i in _grid_panel_ids(doc, grid)]
        for i in (found or [element.Id]):
            if _id_value(i) not in seen:
                seen.add(_id_value(i))
                out.append(i)
    return out


def category_summary(doc, ids):
    """'24 Curtain Panels, 1 Windows' for the ids."""
    counts = {}
    for element_id in ids:
        element = doc.GetElement(element_id)
        name = element.Category.Name if element is not None and element.Category else "Other"
        counts[name] = counts.get(name, 0) + 1
    return ", ".join("{} {}".format(n, name) for name, n in sorted(counts.items()))


def change_lists(doc, ids, target):
    """Put ids in the target list (APERTURE_SET or SHADE_SET), taking them out
    of the other, or with target None take them out of both. Repaints those
    elements in the HH Energy view and, if it shows only the lists, isolates
    them again.
    Needs an open transaction. Returns how many elements changed."""
    keys = set(_id_value(i) for i in ids)
    changed = 0
    for set_name in (APERTURE_SET, SHADE_SET):
        selection, _ = ensure_selection_set(doc, set_name)
        current = dict((_id_value(i), i) for i in selection.GetElementIds())
        before = len(current)
        if set_name == target:
            for element_id in ids:
                current.setdefault(_id_value(element_id), element_id)
            changed += len(current) - before
        else:
            current = dict((k, v) for k, v in current.items() if k not in keys)
            changed += before - len(current)
        _set_ids(selection, current.values())
    view = _find_view(doc, VIEW_NAME, False)
    if view is not None:
        # Repaint only what was touched, so Revit redraws only those.
        overrides = (_list_overrides(doc, target) if target is not None
                     else DB.OverrideGraphicSettings())
        for element_id in ids:
            view.SetElementOverrides(element_id, overrides)
        if view.IsTemporaryHideIsolateActive():
            isolate_lists(doc, view)
    return changed


def isolate_lists(doc, view):
    """Show only the two lists in view (temporary isolate), with the
    curtain walls their panels sit in: Revit hides panels with their wall.
    False if both lists are empty. Needs an open transaction."""
    if view.IsTemporaryHideIsolateActive():
        view.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)
    ids = list_ids(doc, APERTURE_SET) + list_ids(doc, SHADE_SET)
    if not ids:
        return False
    hosts = curtain_hosts_of(doc, ids)
    shown = dict((_id_value(i), i) for i in ids)
    for element_id in ids:
        host = hosts.get(_id_value(element_id))
        if host is not None:
            shown[_id_value(host.Id)] = host.Id
    view.IsolateElementsTemporary(List[DB.ElementId](list(shown.values())))
    return True


def show_building(view):
    if view.IsTemporaryHideIsolateActive():
        view.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)


def _floor_plan_family_type_id(doc):
    for view_type in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        if view_type.ViewFamily == DB.ViewFamily.FloorPlan:
            return view_type.Id
    raise LookupError("No floor plan view type in this model.")


ZONE_PLAN_TYPES = (DB.ViewType.FloorPlan, DB.ViewType.AreaPlan)


def _in_zone_plan_folder(view):
    """True if the view already has the HH view parameters of zone plans,
    so it sits under Coordination > Energy Analysis > Floor Plans."""
    for name, value in ZONE_PLAN_PARAMETERS:
        parameter = view.LookupParameter(name)
        if parameter is None or parameter.AsString() != value:
            return False
    return True


def _zone_plan_rank(doc, view):
    # The plan with zones drawn in it wins, then the one already in the
    # Energy Analysis folder, then the oldest (the original, not a copy).
    regions = DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion).GetElementCount()
    return (regions > 0, _in_zone_plan_folder(view), -_id_value(view.Id))


def all_zone_plans(doc):
    """One HH_ENERGY - <level> floor or area plan per level, lowest level
    first. The name must match its level exactly, so a duplicate such as
    "... Copy 1" doesn't count its zones twice. If a level has more than one
    such plan (a floor plan and an area plan of the same name), the one
    with zones is used."""
    best = {}
    for view in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan):
        if (view.IsTemplate or view.ViewType not in ZONE_PLAN_TYPES or view.GenLevel is None
                or view.Name != ZONE_PLAN_PREFIX + view.GenLevel.Name):
            continue
        key = _id_value(view.GenLevel.Id)
        rank = _zone_plan_rank(doc, view)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, view)
    plans = [view for rank, view in best.values()]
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
    """Return one HH_ENERGY - <level> plan per level (every level when none
    are given), lowest level first.

    Reuses the plan all_zone_plans finds for a level (floor or area plan,
    made by the plugin or by CFG_CreateViews in Grasshopper), and creates a
    floor plan only for levels with none. Every plan gets the HH view
    parameters that put it under Coordination > Energy Analysis > Floor
    Plans. New plans get no view template, so none can override those.
    """
    existing = dict((_id_value(view.GenLevel.Id), view) for view in all_zone_plans(doc))
    if levels is None:
        levels = DB.FilteredElementCollector(doc).OfClass(DB.Level)
    levels = sorted(levels, key=lambda level: level.ProjectElevation)
    family_type_id = None
    plans = []
    for level in levels:
        plan = existing.get(_id_value(level.Id))
        if plan is None:
            if family_type_id is None:
                family_type_id = _floor_plan_family_type_id(doc)
            plan = DB.ViewPlan.Create(doc, family_type_id, level.Id)
            plan.ViewTemplateId = DB.ElementId.InvalidElementId
            plan.Name = ZONE_PLAN_PREFIX + level.Name
        _set_view_parameters(plan, ZONE_PLAN_PARAMETERS)
        plans.append(plan)
    return plans


def zone_plans_outside_folder(plans):
    """Names of plans whose HH view parameters couldn't be set, usually
    because their view template controls them."""
    def off(plan):
        for name, value in ZONE_PLAN_PARAMETERS:
            parameter = plan.LookupParameter(name)
            if parameter is not None and parameter.AsString() != value:
                return True
        return False
    return [plan.Name for plan in plans if off(plan)]


def setup_all(doc, levels=None):
    """Create or update all HH Energy elements, with zone plans for levels.
    Returns them by role."""
    region_type = ensure_filled_region_type(doc)
    views = ensure_3d_views(doc)
    plans = ensure_zone_plans(doc, levels)
    return {
        "filled_region_type": region_type, "template": doc.GetElement(views["model"].ViewTemplateId),
        "views": views,
        "zone_plans": plans,
    }
