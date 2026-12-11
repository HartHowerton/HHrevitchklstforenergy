"""Sends the apertures and shades lists to Grasshopper: recomputes CFG_SelectionSets, which reads them, and everything downstream of it. Run it after Add Aperture, Add Shade or Remove. Needs Start first."""
from pyrevit import revit, forms
import hh_energy
import hh_energy_gh
import hh_energy_message as msg

READER_NICKNAME = "CFG_SelectionSets"

doc = revit.doc
missing = [name for name in (hh_energy.APERTURE_SET, hh_energy.SHADE_SET)
           if hh_energy.find_selection_set(doc, name) is None]
if missing:
    msg.info("Run Setup All first",
             "This model has no {} list yet.".format(" or ".join(missing)), exit=True)

gh = hh_energy_gh.grasshopper()
if gh is None or not hh_energy_gh.rhino_running():
    msg.info("Start Rhino first",
             "Rhino.Inside isn't running. Click Start on the HH Energy tab first.", exit=True)

found = hh_energy_gh.find_components(gh, READER_NICKNAME)
if not found:
    msg.warning("The HH Energy definition isn't open",
                "No Grasshopper component is nicknamed {}. Click Start to open the definition, "
                "or paste CFG_SelectionSets.py into a Python 3 component with that "
                "nickname.".format(READER_NICKNAME), exit=True)

try:
    hh_energy_gh.follow_model(gh, doc)
    for gh_doc in set(gh_doc for gh_doc, component in found):
        hh_energy_gh.expire_and_solve(
            gh, gh_doc, [component for d, component in found if d is gh_doc],
            "Loading apertures and shades into Grasshopper...")
except Exception as error:
    msg.error("Grasshopper didn't update", details=error, exit=True)

component = found[0][1]
message = "Grasshopper has {} aperture(s) and {} shade(s).".format(
    len(hh_energy_gh.output_values(component, "apertures")),
    len(hh_energy_gh.output_values(component, "shades")))
try:
    forms.toast(message, title="HH Energy")
except Exception:
    msg.success("Geometry loaded", message)
