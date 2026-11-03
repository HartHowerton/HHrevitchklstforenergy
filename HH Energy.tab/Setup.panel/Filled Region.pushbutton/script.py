"""Creates or resets the HH Energy filled region type (solid green) and sets 50% transparency on HH Energy filled regions in the active view."""
from pyrevit import revit, DB, forms
import hh_energy

doc = revit.doc
view = revit.active_view
try:
    with revit.Transaction("HH Energy: Filled Region"):
        hh_energy.ensure_filled_region_type(doc)
        count = 0
        if not view.IsTemplate and view.ViewType != DB.ViewType.ThreeD:
            count = hh_energy.apply_filled_region_transparency(doc, view)
except Exception as error:
    forms.alert("HH Energy filled region failed, nothing was changed.\n\n{}".format(error), exitscript=True)

forms.alert(
    "Filled region type '{}' is ready (solid green).\n\n"
    "Set {}% transparency on {} HH Energy filled region(s) in '{}'. "
    "Click this again after drawing new ones.".format(
        hh_energy.FILLED_REGION_NAME, hh_energy.TRANSPARENCY, count, view.Name
    )
)
