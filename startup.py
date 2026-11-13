"""Runs when pyRevit loads the extension: grey out the buttons that need
Rhino.Inside until the Start button has it running. If Rhino.Inside is
already up (a pyRevit reload mid-session), they stay enabled.

pyRevit runs this before it builds the ribbon, so the buttons don't exist
yet. The work waits for Revit's first idle moments after loading, when they
do. The startup engine stays alive, so the handler is safe to leave
subscribed until then."""
import clr
clr.AddReference("RevitAPIUI")
from System import EventHandler
from Autodesk.Revit.UI.Events import IdlingEventArgs

MAX_TRIES = 200  # idle calls to wait for the buttons before giving up

uiapp = __revit__  # noqa: F821 (set by pyRevit)
state = {"tries": 0}


def on_idle(sender, args):
    state["tries"] += 1
    try:
        import hh_energy_gh
        import hh_energy_ribbon
        found = hh_energy_ribbon.set_rhino_buttons_enabled(uiapp, hh_energy_gh.rhino_running())
    except Exception:
        found = -1
    if found != 0 or state["tries"] >= MAX_TRIES:
        uiapp.Idling -= state["handler"]


try:
    state["handler"] = EventHandler[IdlingEventArgs](on_idle)
    uiapp.Idling += state["handler"]
except Exception:
    # Never block Revit or pyRevit from loading; the buttons check again
    # when clicked.
    pass
