"""Ribbon state: grey out the buttons that need Rhino.Inside until the Start
button has it running, and find Rhino.Inside's own commands to run them."""
import clr
clr.AddReference("RevitAPIUI")
from Autodesk.Revit.UI import RevitCommandId

TAB = "HHIVE"  # the ribbon tab's title: the HHIVE.tab folder name
# Button titles (bundle.yaml) that only work with Rhino.Inside running.
NEEDS_RHINO = ["Load Geometry", "Zone Heights", "Export"]
RHINO_INSIDE_TAB = "Rhino.Inside"


def set_rhino_buttons_enabled(uiapp, enabled):
    """Enable or grey out the buttons in NEEDS_RHINO. Returns how many were
    found, so a caller can tell when the ribbon isn't built yet."""
    try:
        panels = uiapp.GetRibbonPanels(TAB)
    except Exception:
        return 0
    found = 0
    for panel in panels:
        for item in panel.GetItems():
            if item.ItemText in NEEDS_RHINO:
                item.Enabled = enabled
                found += 1
    return found


def _ribbon_items(items):
    for item in items:
        yield item
        children = getattr(item, "Items", None)
        if children is not None:
            for child in _ribbon_items(children):
                yield child


def rhino_inside_command(name):
    """The RevitCommandId of a Rhino.Inside ribbon command, e.g. "Start", or
    None if the Rhino.Inside tab or that button isn't there."""
    try:
        clr.AddReference("AdWindows")
        from Autodesk.Windows import ComponentManager
    except Exception:
        return None
    for tab in ComponentManager.Ribbon.Tabs:
        if RHINO_INSIDE_TAB not in (tab.Title or "") and RHINO_INSIDE_TAB not in (tab.Id or ""):
            continue
        for panel in tab.Panels:
            for item in _ribbon_items(panel.Source.Items):
                item_id = getattr(item, "Id", None) or ""
                text = (getattr(item, "Text", None) or "").strip()
                if item_id.startswith("CustomCtrl_") and (
                        item_id.endswith("%Command" + name) or text == name):
                    command = RevitCommandId.LookupCommandId(item_id)
                    if command is not None:
                        return command
    return None
