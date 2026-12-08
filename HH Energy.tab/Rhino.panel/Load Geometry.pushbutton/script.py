"""Sends the apertures and shades lists to Grasshopper: recomputes CFG_SelectionSets, which reads them, and everything downstream of it. Run it after Add Aperture, Add Shade or Remove. Needs Start first."""
from pyrevit import revit, forms
import hh_energy
import hh_energy_gh

READER_NICKNAME = "CFG_SelectionSets"

doc = revit.doc
missing = [name for name in (hh_energy.APERTURE_SET, hh_energy.SHADE_SET)
           if hh_energy.find_selection_set(doc, name) is None]
if missing:
    forms.alert("This model has no {} list yet. Run Setup All first.".format(
        " or ".join(missing)), exitscript=True)

gh = hh_energy_gh.grasshopper()
if gh is None or not hh_energy_gh.rhino_running():
    forms.alert("Rhino.Inside isn't running. Click Start first.", exitscript=True)

found = hh_energy_gh.find_components(gh, READER_NICKNAME)
if not found:
    forms.alert("The HH Energy definition has no component nicknamed {}. Paste "
                "CFG_SelectionSets.py into a Python 3 component with that nickname, or click "
                "Start to open the definition.".format(READER_NICKNAME), exitscript=True)

try:
    hh_energy_gh.follow_model(gh, doc)
    for gh_doc in set(gh_doc for gh_doc, component in found):
        hh_energy_gh.expire_and_solve(
            gh, gh_doc, [component for d, component in found if d is gh_doc],
            "Loading apertures and shades into Grasshopper...")
except Exception as error:
    forms.alert("Grasshopper didn't update:\n\n{}".format(error), exitscript=True)

component = found[0][1]
message = "Grasshopper has {} aperture(s) and {} shade(s).".format(
    len(hh_energy_gh.output_values(component, "apertures")),
    len(hh_energy_gh.output_values(component, "shades")))
try:
    forms.toast(message, title="HH Energy")
except Exception:
    forms.alert(message)
