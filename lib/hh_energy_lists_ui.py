"""The Add Aperture, Add Shade, Remove and Picked Only buttons: they edit the
apertures and shades lists shown in the HH Energy 3D view."""
from pyrevit import revit, forms

import hh_energy


def edit(target, single=False):
    """Put the selection in target (hh_energy.APERTURE_SET or SHADE_SET), or
    take it out of both lists with target None. A click on any part of a
    curtain wall counts as the whole wall unless single (shift-click)."""
    doc = revit.doc
    picked = list(revit.uidoc.Selection.GetElementIds())
    ids = hh_energy.expand_selection(doc, picked, whole_walls=not single)
    if not ids:
        forms.alert("Select the elements first. Elements inside linked models can't be "
                    "picked one by one.", exitscript=True)
    action = {hh_energy.APERTURE_SET: "Add Aperture", hh_energy.SHADE_SET: "Add Shade",
              None: "Remove"}[target]
    try:
        with revit.Transaction("HH Energy: " + action):
            changed = hh_energy.change_lists(doc, ids, target)
    except Exception as error:
        forms.alert("{} failed, nothing was changed.\n\n{}".format(action, error),
                    exitscript=True)
    revit.uidoc.RefreshActiveView()
    used = hh_energy.category_summary(doc, ids)
    if target is None:
        message = "{} taken out of the lists ({}).".format(changed, used) if changed \
            else "None of it was in a list."
    else:
        message = "{} added to {} ({}).".format(changed, target, used) if changed \
            else "All of it is already in {}.".format(target)
    try:
        forms.toast(message, title="HH Energy")
    except Exception:
        forms.alert(message)


def toggle_picked_only():
    """Switch the HH Energy view between the whole building and only the two
    lists. Opens the view first if another one is active."""
    doc = revit.doc
    view = hh_energy.find_3d_view(doc, hh_energy.VIEW_NAME)
    if view is None:
        forms.alert("There is no {} view yet. Run 3D Views on the Setup panel first.".format(
            hh_energy.VIEW_NAME), exitscript=True)
    if revit.active_view.Id != view.Id:
        revit.uidoc.ActiveView = view
    try:
        with revit.Transaction("HH Energy: Picked Only"):
            if view.IsTemporaryHideIsolateActive():
                hh_energy.show_building(view)
                shown = True
            else:
                shown = hh_energy.isolate_lists(doc, view)
    except Exception as error:
        forms.alert("Couldn't switch the view.\n\n{}".format(error), exitscript=True)
    revit.uidoc.RefreshActiveView()
    if not shown:
        forms.alert("Both lists are empty. Select elements and use Add Aperture or Add Shade.")
