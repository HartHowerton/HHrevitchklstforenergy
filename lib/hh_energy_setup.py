"""Zone setup shared by the Setup All and Switch Levels buttons: pick the save
folder first, then the levels that get zones (the pyRevit version of
Grasshopper's MASS_ZoneWriter level picker).

choose() shows the dialog; store_choices() keeps the folder and levels in the
model, where Zone Heights, the checks and the Grasshopper scripts read them.
"""
import os
import uuid

import clr
clr.AddReference("RevitAPI")
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")
clr.AddReference("System.Windows.Forms")
from Autodesk.Revit import DB
from System.Windows import GridLength, GridUnitType, Thickness, VerticalAlignment
from System.Windows.Controls import Border, CheckBox, ColumnDefinition, Grid, TextBlock
import System.Windows.Forms as WinForms

from pyrevit import forms
import hh_energy
import hh_energy_settings
import hh_energy_ui
import hh_energy_zones as zones_lib
from hh_energy_ui import brush

C_MUTED = brush("#6B7785")
C_ROW_LINE = brush("#EEF1F4")
C_BAD = brush("#B03A2E")
C_GOOD = brush("#1F7A4D")


def _folder_problem(folder):
    """Why folder can't be used, or None. Writes and removes a scratch file,
    since a folder that exists may still be read-only."""
    if not folder:
        return "Choose a folder."
    if not os.path.isdir(folder):
        return "This folder doesn't exist."
    probe = os.path.join(folder, ".hh_energy_{}.tmp".format(uuid.uuid4().hex))
    try:
        with open(probe, "w") as fh:
            fh.write("ok")
        os.remove(probe)
    except Exception:
        return "Can't write to this folder."
    return None


def _length_text(doc, value):
    return DB.UnitFormatUtils.Format(doc.GetUnits(), DB.SpecTypeId.Length, value, False)


def _region_counts(doc):
    """Level name -> filled regions drawn in its zone plan."""
    counts = {}
    for view in hh_energy.all_zone_plans(doc):
        count = DB.FilteredElementCollector(doc, view.Id).OfClass(DB.FilledRegion).GetElementCount()
        name = view.GenLevel.Name
        counts[name] = counts.get(name, 0) + count
    return counts


def default_folder(doc):
    """Stored folder, else the model's own folder when it has a local path."""
    stored = hh_energy_settings.save_folder(doc)
    if stored:
        return stored
    path = doc.PathName
    if path and os.path.isdir(os.path.dirname(path)):
        return os.path.dirname(path)
    return ""


def default_levels(doc, folder):
    """Names to tick first: the stored choice, else the level file
    MASS_ZoneWriter saved, else levels whose zone plan already has zones."""
    stored = hh_energy_settings.zone_levels(doc)
    if stored is not None:
        return set(stored)
    resolved, base_name, error = zones_lib.resolve_project_folder(doc, folder)
    if not error:
        saved = zones_lib.saved_level_names(zones_lib.energy_zones_path(resolved, base_name))
        if saved:
            return set(saved)
    return set(name for name, count in _region_counts(doc).items() if count)


class ZoneSetupDialog(forms.WPFWindow):
    def __init__(self, doc, title, ok_text):
        forms.WPFWindow.__init__(self, os.path.join(os.path.dirname(__file__), "ZoneSetup.xaml"))
        self.doc = doc
        self.result = None
        self.title_text.Text = title
        self.ok_button.Content = ok_text
        self.subtitle_text.Text = doc.Title

        self.folder_box.Text = default_folder(doc)
        self.folder_box.TextChanged += self._check_folder
        self._check_folder(None, None)

        self.level_boxes = []      # (checkbox, level)
        ticked = default_levels(doc, self.folder_box.Text)
        regions = _region_counts(doc)
        with_plan = set(view.GenLevel.Name for view in hh_energy.all_zone_plans(doc))
        for level in hh_energy.levels_by_elevation(doc):
            self.levels_panel.Children.Add(
                self._level_row(level, level.Name in ticked, level.Name in with_plan,
                                regions.get(level.Name, 0)))

        self.browse_button.Click += self.on_browse
        self.all_button.Click += lambda s, a: self._tick_all(True)
        self.none_button.Click += lambda s, a: self._tick_all(False)
        self.ok_button.Click += self.on_ok
        self.cancel_button.Click += lambda s, a: self.Close()
        self.Loaded += lambda s, a: hh_energy_ui.fit_to_screen(self)

    def _level_row(self, level, ticked, has_plan, region_count):
        row = Border()
        row.BorderBrush = C_ROW_LINE
        row.BorderThickness = Thickness(0, 0, 0, 1)
        row.Padding = Thickness(2, 6, 2, 6)
        grid = Grid()
        for width in (None, 110, 150):
            col = ColumnDefinition()
            col.Width = GridLength(1, GridUnitType.Star) if width is None else GridLength(width)
            grid.ColumnDefinitions.Add(col)

        box = CheckBox()
        box.Content = level.Name
        box.IsChecked = ticked
        box.VerticalAlignment = VerticalAlignment.Center
        grid.Children.Add(box)

        elevation = TextBlock()
        elevation.Text = _length_text(self.doc, level.ProjectElevation)
        elevation.Foreground = C_MUTED
        elevation.VerticalAlignment = VerticalAlignment.Center
        Grid.SetColumn(elevation, 1)
        grid.Children.Add(elevation)

        status = TextBlock()
        status.Foreground = C_MUTED
        status.VerticalAlignment = VerticalAlignment.Center
        if region_count:
            status.Text = "{} zone{} drawn".format(region_count, "" if region_count == 1 else "s")
        elif has_plan:
            status.Text = "zone plan, empty"
        Grid.SetColumn(status, 2)
        grid.Children.Add(status)

        row.Child = grid
        self.level_boxes.append((box, level))
        return row

    def _tick_all(self, ticked):
        for box, _ in self.level_boxes:
            box.IsChecked = ticked

    def _check_folder(self, sender, args):
        problem = _folder_problem(self.folder_box.Text.strip().strip('"'))
        self.folder_note.Text = problem or "Folder is ready."
        self.folder_note.Foreground = C_BAD if problem else C_GOOD
        return problem

    def on_browse(self, sender, args):
        dialog = WinForms.FolderBrowserDialog()
        dialog.Description = "Folder for the HH Energy zone files"
        current = self.folder_box.Text.strip().strip('"')
        if os.path.isdir(current):
            dialog.SelectedPath = current
        if dialog.ShowDialog() == WinForms.DialogResult.OK:
            self.folder_box.Text = dialog.SelectedPath

    def on_ok(self, sender, args):
        if self._check_folder(None, None):
            self.status_text.Text = "Choose a save folder first."
            return
        levels = [level for box, level in self.level_boxes if box.IsChecked]
        if not levels:
            self.status_text.Text = "Tick at least one level."
            return
        self.result = (self.folder_box.Text.strip().strip('"'), levels)
        self.Close()


def choose(doc, title="Zone setup", ok_text="Create zone plans"):
    """(folder, levels) chosen in the dialog, or None if cancelled."""
    dialog = ZoneSetupDialog(doc, title, ok_text)
    dialog.ShowDialog()
    return dialog.result


def store_choices(doc, folder, levels):
    """Keep the choices in the model. Needs an open transaction."""
    hh_energy_settings.store(doc, folder, [level.Name for level in levels])
