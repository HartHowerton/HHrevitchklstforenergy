"""Snaps zone edges that are meant to be one wall onto a single line, so near-miss overlaps and gaps between neighbouring zones close up. Shows every proposed change for review first; edges move whole and corners slide along their neighbours, so angled walls keep their angles. Zones that would change too much are listed for fixing by hand. Applied as one undo step, then Overlaps and Gaps runs again."""
import os

import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")
from System.Collections.Generic import List
from System.Windows import FontWeights, TextTrimming, TextWrapping, Thickness, VerticalAlignment
from System.Windows.Controls import Border, Button, CheckBox, DockPanel, Dock, StackPanel, TextBlock

from pyrevit import revit, DB, forms, script
import hh_energy
import hh_energy_overlaps as overlaps
import hh_energy_settings
import hh_energy_snap as snap
import hh_energy_ui
import hh_energy_zones as zones_lib
from hh_energy_ui import brush

C_MUTED = brush("#6B7785")
C_BAD = brush("#B03A2E")
C_ROW_LINE = brush("#EEF1F4")
DOT = unichr(0x00B7)


def length_text(doc, value):
    return DB.UnitFormatUtils.Format(doc.GetUnits(), DB.SpecTypeId.Length, value, False)


def parse_length(doc, text):
    """Feet from text in the project's length units, or None."""
    try:
        parsed = DB.UnitFormatUtils.TryParse(doc.GetUnits(), DB.SpecTypeId.Length, text)
        ok, value = parsed[0], parsed[1]
        return value if ok and value > 0 else None
    except Exception:
        return None


class SnapDialog(forms.WPFWindow):
    def __init__(self, doc, snap_zones, level_count):
        forms.WPFWindow.__init__(self, os.path.join(os.path.dirname(__file__), "SnapZones.xaml"))
        self.doc = doc
        self.snap_zones = snap_zones
        self.result = None
        self.rows = []      # (checkbox, proposal)
        self.subtitle_text.Text = u"{}  {}  {} zones on {} level(s)".format(
            doc.Title, DOT, len(snap_zones), level_count)
        self.tolerance = snap.DEFAULT_SNAP_TOL
        self.tolerance_box.Text = length_text(doc, self.tolerance)
        self.update_button.Click += self.on_update
        self.ok_button.Click += self.on_ok
        self.cancel_button.Click += lambda s, a: self.Close()
        self.Loaded += lambda s, a: hh_energy_ui.fit_to_screen(self)
        self.refresh()

    def refresh(self):
        self.list_panel.Children.Clear()
        self.rows = []
        proposals = snap.propose(self.snap_zones, self.tolerance)
        if not proposals:
            self.list_panel.Children.Add(self._note(
                "Nothing to snap: no neighbouring edges are within {} of each other without "
                "already touching.".format(length_text(self.doc, self.tolerance))))
        levels = []
        for proposal in proposals:
            if proposal.zone["level"] not in levels:
                levels.append(proposal.zone["level"])
        for level in levels:
            heading = TextBlock()
            heading.Text = level
            heading.FontSize = 13.5
            heading.FontWeight = FontWeights.SemiBold
            heading.Margin = Thickness(0, 8, 0, 4)
            self.list_panel.Children.Add(heading)
            for proposal in proposals:
                if proposal.zone["level"] == level:
                    self.list_panel.Children.Add(self._row(proposal))
        self._update_count(None, None)

    def _note(self, text):
        note = TextBlock()
        note.Text = text
        note.TextWrapping = TextWrapping.Wrap
        note.Foreground = C_MUTED
        note.Margin = Thickness(0, 8, 0, 0)
        return note

    def _row(self, proposal):
        row = Border()
        row.Background = brush("#FFFFFF")
        row.BorderBrush = C_ROW_LINE
        row.BorderThickness = Thickness(0, 0, 0, 1)
        row.Padding = Thickness(10, 7, 10, 7)
        dock = DockPanel()

        zoom = Button()
        zoom.Content = "Zoom"
        zoom.Style = self.FindResource("Link")
        zoom.Margin = Thickness(12, 0, 0, 0)
        region_id = proposal.zone["key"]
        zoom.Click += lambda s, a: self._zoom(region_id)
        DockPanel.SetDock(zoom, Dock.Right)
        dock.Children.Add(zoom)

        box = CheckBox()
        box.IsChecked = proposal.loops is not None
        box.IsEnabled = proposal.loops is not None
        box.VerticalAlignment = VerticalAlignment.Top
        box.Margin = Thickness(0, 2, 10, 0)
        box.Checked += self._update_count
        box.Unchecked += self._update_count
        DockPanel.SetDock(box, Dock.Left)
        dock.Children.Add(box)

        text = StackPanel()
        name = TextBlock()
        name.Text = proposal.zone["name"]
        name.FontWeight = FontWeights.SemiBold
        name.TextTrimming = TextTrimming.CharacterEllipsis
        text.Children.Add(name)
        detail = TextBlock()
        detail.TextWrapping = TextWrapping.Wrap
        if proposal.loops is not None:
            detail.Foreground = C_MUTED
            detail.Text = u"{} edge{} onto {}  {}  edge moves {}, corners up to {}  {}  area {:+.1f}%".format(
                proposal.edges_moved, "" if proposal.edges_moved == 1 else "s",
                ", ".join(proposal.partners), DOT, length_text(self.doc, proposal.edge_move),
                length_text(self.doc, proposal.corner_move), DOT, 100 * proposal.area_change)
        else:
            detail.Foreground = C_BAD
            detail.Text = "Not snapped, fix by hand: {} (would line up with {}).".format(
                proposal.problem, ", ".join(proposal.partners))
        text.Children.Add(detail)
        dock.Children.Add(text)

        row.Child = dock
        self.rows.append((box, proposal))
        return row

    def _zoom(self, region_id):
        ids = List[DB.ElementId]([region_id])
        revit.uidoc.Selection.SetElementIds(ids)
        revit.uidoc.ShowElements(ids)

    def _update_count(self, sender, args):
        count = sum(1 for box, _ in self.rows if box.IsChecked)
        self.ok_button.Content = "Snap {} zone{}".format(count, "" if count == 1 else "s")
        self.ok_button.IsEnabled = count > 0

    def on_update(self, sender, args):
        value = parse_length(self.doc, self.tolerance_box.Text)
        if value is None:
            self.status_text.Text = "Couldn't read that distance; type it like 2\" or 0' 2\"."
            self.status_text.Foreground = C_BAD
            return
        self.status_text.Text = "Applied as one undo step: Ctrl+Z puts every zone back."
        self.status_text.Foreground = C_MUTED
        self.tolerance = value
        self.tolerance_box.Text = length_text(self.doc, value)
        self.refresh()

    def on_ok(self, sender, args):
        self.result = [proposal for box, proposal in self.rows if box.IsChecked and proposal.loops]
        self.Close()


doc = revit.doc
views = hh_energy.zone_plans(doc, hh_energy_settings.zone_levels(doc))
if not views:
    forms.alert("No '{}<level>' zone plans in this model. Run Zone Plans first.".format(
        hh_energy.ZONE_PLAN_PREFIX), exitscript=True)
zones, warnings = zones_lib.collect_zones(doc, views, 1.0)
snap_zones = snap.snap_zones(zones)
if len(snap_zones) < 2:
    forms.alert("Fewer than two zones in the zone plans; nothing to snap.", exitscript=True)

dialog = SnapDialog(doc, snap_zones, len(set(z["level"] for z in snap_zones)))
dialog.ShowDialog()
chosen = dialog.result
if not chosen:
    script.exit()

try:
    with revit.Transaction("HH Energy: Snap Zones"):
        snapped = snap.apply(doc, chosen)
        doc.Regenerate()
        # Check again straight away, so the rings show what is left.
        new_zones, _ = zones_lib.collect_zones(doc, views, 1.0)
        issues, unchecked, unreadable = overlaps.check(new_zones)
        overlaps.clear_markers(doc, hh_energy.all_zone_plans(doc))
        overlaps.draw_markers(doc, issues, new_zones)
except Exception as error:
    forms.alert("Snapping failed, nothing was changed.\n\n{}".format(error), exitscript=True)

remaining = {}
for issue in issues:
    remaining[issue.kind] = remaining.get(issue.kind, 0) + 1
left = ", ".join("{} {}".format(count, {overlaps.OVERLAP: "overlap(s)", overlaps.INSIDE: "zone(s) inside another",
                                         overlaps.GAP: "gap(s)"}[kind])
                 for kind, count in sorted(remaining.items()))
forms.alert(
    "Snapped {} zone(s). Check the zone plans; Ctrl+Z undoes the whole snap.\n\n{}\n\n"
    "If you use Zone Heights, open it and save again so Grasshopper gets the new outlines.".format(
        snapped, "Still to fix (circled): {}. Run Overlaps and Gaps for the list.".format(left) if left
        else "No overlaps or gaps left."))
