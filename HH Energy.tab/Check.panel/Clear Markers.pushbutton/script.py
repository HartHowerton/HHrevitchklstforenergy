"""Removes the overlap and gap markers drawn by Overlaps and Gaps from the zone plans (and coloured zone outlines left by earlier versions). Other overrides on the zones, such as their transparency, are kept."""
from pyrevit import revit, forms
import hh_energy
import hh_energy_overlaps as overlaps

doc = revit.doc
try:
    with revit.Transaction("HH Energy: Clear Markers"):
        count = overlaps.clear_markers(doc, hh_energy.all_zone_plans(doc))
except Exception as error:
    forms.alert("Could not clear the markers, nothing was changed.\n\n{}".format(error), exitscript=True)
forms.alert("Removed {} marker line(s) and the zone highlights.".format(count) if count
            else "No markers to remove.")
