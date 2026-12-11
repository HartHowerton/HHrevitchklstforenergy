"""Reminds you to sync (or save) first, then starts Rhino.Inside and opens the HH Energy Grasshopper definition with its editor hidden, then enables the buttons that need it (Load Geometry, Zone Heights, Export). Asks for the definition the first time and remembers it for you; shift-click to pick a different one."""
# The engine stays alive so the Idling handler below can finish the job
# once Rhino.Inside, started by a posted command, is up.
__persistentengine__ = True

import os

import clr
clr.AddReference("RevitAPIUI")
from System import DateTime, EventHandler
from Autodesk.Revit.UI.Events import IdlingEventArgs

from pyrevit import forms, script
import hh_energy_gh
import hh_energy_message as msg
import hh_energy_ribbon

PATH_OPTION = "definition_path"
START_TIMEOUT_MIN = 5

uiapp = __revit__  # noqa: F821 (set by pyRevit)
config = script.get_config()


def definition_path(ask):
    """The remembered .gh path, or a new one picked by the user (remembered
    for next time). None if they cancel."""
    path = config.get_option(PATH_OPTION, "")
    if ask or not path or not os.path.isfile(path):
        picked = forms.pick_file(
            file_ext="gh", init_dir=os.path.dirname(path) if path else None,
            title="Pick the HH Energy Grasshopper definition")
        if not picked:
            return None
        path = picked
        setattr(config, PATH_OPTION, path)
        script.save_config()
    return path


def finish(path):
    """Rhino.Inside is running: open the definition and enable the buttons."""
    try:
        hh_energy_gh.open_definition(path)
    except Exception as error:
        msg.error("The Grasshopper definition didn't open",
                      "Rhino.Inside is running, but {} couldn't be opened. Shift-click Start to "
                      "pick the definition again.".format(os.path.basename(path)),
                      details="{}\n\n{}".format(path, error))
        return
    hh_energy_ribbon.set_rhino_buttons_enabled(uiapp, True)
    # Rhino.Inside starts with the Rhino window hidden.
    try:
        shown = hh_energy_gh.show_rhino_window()
    except Exception:
        shown = False
    note = "Rhino.Inside is ready with {}".format(os.path.basename(path))
    if not shown:
        note += ". Click Rhino on the Rhino.Inside tab to see the Rhino window."
    try:
        forms.toast(note, title="HH Energy")
    except Exception:
        pass


def wait_then_finish(path):
    """Finish on Revit's next idle moments once Rhino.Inside is up; give up
    after START_TIMEOUT_MIN minutes."""
    started = DateTime.Now
    holder = {}

    def on_idle(sender, args):
        if hh_energy_gh.rhino_running():
            uiapp.Idling -= holder["handler"]
            finish(path)
        elif (DateTime.Now - started).TotalMinutes > START_TIMEOUT_MIN:
            uiapp.Idling -= holder["handler"]
    holder["handler"] = EventHandler[IdlingEventArgs](on_idle)
    uiapp.Idling += holder["handler"]


def sync_reminder():
    """Before Rhino.Inside starts, ask the user to sync (or save) any changes:
    starting it loads a lot into Revit, and if Revit closes during that the
    work since the last sync is lost. Skipped when there's nothing to lose.
    True to go ahead."""
    uidoc = uiapp.ActiveUIDocument
    doc = uidoc.Document if uidoc is not None else None
    if doc is None or not doc.IsModified:
        return True
    if doc.IsWorkshared:
        heading = "Sync with Central before starting Rhino"
        body = ("Starting Rhino.Inside loads a lot into Revit, and if Revit closes while it "
                "does, any changes since your last sync are lost. Sync with Central first, "
                "then click Start again.")
    else:
        heading = "Save your model before starting Rhino"
        body = ("Starting Rhino.Inside loads a lot into Revit, and if Revit closes while it "
                "does, any unsaved changes are lost. Save first, then click Start again.")
    return msg.confirm(heading, body, ok="Start anyway", cancel="Not yet")


if not hh_energy_gh.rhino_running() and not sync_reminder():
    script.exit()

path = definition_path(ask=__shiftclick__)  # noqa: F821 (set by pyRevit)
if path is None:
    script.exit()

if hh_energy_gh.rhino_running():
    finish(path)
else:
    command = hh_energy_ribbon.rhino_inside_command("Start")
    if command is not None and uiapp.CanPostCommand(command):
        # Runs as soon as this button finishes; the Idling handler then
        # waits for Rhino.Inside to come up and opens the definition.
        uiapp.PostCommand(command)
    else:
        msg.info("Start Rhino.Inside from its own tab",
                     "Couldn't find Rhino.Inside's Start button. Click Start on the Rhino.Inside "
                     "tab yourself; the definition will open once it's running.")
    wait_then_finish(path)
