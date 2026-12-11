"""Removes the overlap and gap markers drawn by Overlaps and Gaps from the zone plans (and coloured zone outlines left by earlier versions). Other overrides on the zones, such as their transparency, are kept."""
from pyrevit import revit
import hh_energy
import hh_energy_message as msg
import hh_energy_overlaps as overlaps

doc = revit.doc
try:
    with revit.Transaction("HH Energy: Clear Markers"):
        count = overlaps.clear_markers(doc, hh_energy.all_zone_plans(doc))
except Exception as error:
    msg.error("Couldn't clear the markers", "Nothing was changed.", details=error, exit=True)
if count:
    msg.success("Markers cleared",
                "Removed {} marker line(s) and the zone highlights.".format(count))
else:
    msg.info("Nothing to clear", "There were no markers in the zone plans.")
