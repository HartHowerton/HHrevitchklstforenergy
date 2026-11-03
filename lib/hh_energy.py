"""HH Energy model setup: filled region type, view template and 3D view.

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

CONTROLLED_TEMPLATE_PARAMETERS = [
    DB.BuiltInParameter.VIS_GRAPHICS_MODEL,
    DB.BuiltInParameter.VIS_GRAPHICS_ANNOTATION,
]


def _id_value(element_id):
    value = getattr(element_id, "Value", None)
    return element_id.IntegerValue if value is None else value


def _name(element):
    return DB.Element.Name.GetValue(element)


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


def _set_view_parameters(view):
    for name, value in VIEW_PARAMETERS:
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


def setup_all(doc):
    """Create or update all HH Energy elements. Returns them by role."""
    region_type = ensure_filled_region_type(doc)
    template = ensure_view_template(doc)
    view = ensure_3d_view(doc, template)
    return {"filled_region_type": region_type, "template": template, "view": view}
