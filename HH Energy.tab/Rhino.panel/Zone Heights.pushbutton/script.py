"""Set how high each zone extrudes, then update Grasshopper. Reads the filled regions in the HH_ENERGY - <level> zone plans, saves the zone constraints file MASS_ExtrudeReader reads, and recomputes the definition. Shift-click for a detailed report."""
import os
from collections import OrderedDict

import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")
from System.Windows import (CornerRadius, FontWeights, GridLength, GridUnitType,
                            SystemParameters, TextTrimming, TextWrapping,
                            Thickness, VerticalAlignment, Visibility)
from System.Windows.Controls import (Border, CheckBox, ColumnDefinition, ComboBox, Dock, DockPanel,
                                     Grid, Orientation, StackPanel, TextBlock, TextBox)
from System.Windows.Documents import Bold, Run
from System.Windows.Input import Cursors
from System.Windows.Media import Brushes

from pyrevit import revit, forms, script
import hh_energy
import hh_energy_gh
import hh_energy_message as msg
import hh_energy_settings
import hh_energy_ui
import hh_energy_zones as zones_lib
from hh_energy_ui import brush

WRITER_NICKNAME = "MASS_ExtrudeWriter"

# Columns shared by the heading and every row, so they always line up.
# None is the stretching name column; the rest are fixed DIP widths, which
# WPF scales with the display, so the layout holds at any DPI.
COLUMNS = [None, 190, 96, 64, 130]
ROW_PAD_X = 12
CARD_BORDER = 1

C_ACCENT = brush("#2B7BB9")
C_TEXT = brush("#1F2A37")
C_MUTED = brush("#6B7785")
C_LINE = brush("#DDE3EA")
C_ROW_LINE = brush("#EEF1F4")
C_LEVEL_BG = brush("#EAF1F8")
C_CARD = brush("#FFFFFF")
C_BAD = brush("#B03A2E")
C_INPUT_BORDER = brush("#C3CCD6")

# Built from code points so the file stays ASCII (IronPython reads it as such).
CHEVRON_OPEN = unichr(0x25BE)     # small down-pointing triangle
CHEVRON_CLOSED = unichr(0x25B8)   # small right-pointing triangle

HELP = [
    ("Top constraint", "the level each level extrudes up to, or Custom to type a height. "
                       "Set levels first: their zones follow them through \"Use Level\"."),
    ("Zone override", "pick a different top for one zone only. Blue text marks an override."),
    (zones_lib.TO_ROOF, "for a zone entirely under roof: it extrudes straight up to the roof "
                        "above its footprint, with no level in between."),
    ("Roof", "add a sloped attic on top of the zone, then choose Attached (the attic joins "
             "the zone) or Detached (the attic becomes its own zone)."),
]


def text_block(text, size=None, bold=False, color=None, trim=False):
    tb = TextBlock()
    tb.Text = text
    tb.VerticalAlignment = VerticalAlignment.Center
    if size:
        tb.FontSize = size
    if bold:
        tb.FontWeight = FontWeights.SemiBold
    if color is not None:
        tb.Foreground = color
    if trim:
        tb.TextTrimming = TextTrimming.CharacterEllipsis
    return tb


def column_grid():
    grid = Grid()
    for width in COLUMNS:
        col = ColumnDefinition()
        col.Width = GridLength(1, GridUnitType.Star) if width is None else GridLength(width)
        grid.ColumnDefinitions.Add(col)
    return grid


def place(grid, element, column):
    Grid.SetColumn(element, column)
    grid.Children.Add(element)
    return element


def is_number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False


class ZoneHeightsDialog(forms.WPFWindow):
    def __init__(self, zones_by_level, active_levels, level_names, elevations, unit, prev, subtitle):
        forms.WPFWindow.__init__(self, os.path.join(os.path.dirname(__file__), "ZoneHeights.xaml"))
        self.unit = unit
        self.elevations = elevations
        self.result = None
        self.level_controls = OrderedDict()   # level name -> (combo, entry)
        self.zone_controls = []   # (zone, combo, entry, roof, attic, row), in save order
        self.level_expanders = OrderedDict()  # level name -> set_expanded(bool)
        self.constraint_options = level_names + [zones_lib.TO_ROOF, zones_lib.CUSTOM]
        self.zone_options = [zones_lib.USE_LEVEL] + self.constraint_options

        self.subtitle_text.Text = subtitle
        self._build_help()
        self._build_header()
        for level_name in active_levels:
            self.body_panel.Children.Add(
                self._level_card(level_name, zones_by_level[level_name], level_names, prev))

        self.save_button.Click += self.on_save
        self.cancel_button.Click += self.on_cancel
        self.expand_all_button.Click += self.expand_all
        self.collapse_all_button.Click += self.collapse_all
        self.body_scroll.ScrollChanged += self._align_header
        self.body_scroll.SizeChanged += self._align_header
        self.Loaded += self._fit_to_screen

    # -- Layout -----------------------------------------------

    def _build_help(self):
        for title, text in HELP:
            line = TextBlock()
            line.TextWrapping = TextWrapping.Wrap
            line.Margin = Thickness(0, 2, 0, 2)
            line.Foreground = C_TEXT
            line.Inlines.Add(Bold(Run(title + ": ")))
            line.Inlines.Add(Run(text))
            self.help_panel.Children.Add(line)

    def _build_header(self):
        header = self.column_header
        for width in COLUMNS:
            col = ColumnDefinition()
            col.Width = GridLength(1, GridUnitType.Star) if width is None else GridLength(width)
            header.ColumnDefinitions.Add(col)
        titles = ["Level / zone", "Top constraint", "Height ({})".format(self.unit), "Roof", "Attic"]
        for column, title in enumerate(titles):
            label = text_block(title.upper())
            label.Style = self.FindResource("ColumnHeader")
            place(header, label, column)
        self._align_header(None, None)

    def _align_header(self, sender, args):
        # Rows sit inside the scroll area and a bordered card; shift the
        # headings by the same amount, plus the scrollbar when it shows.
        scrollbar = (SystemParameters.VerticalScrollBarWidth
                     if self.body_scroll.ComputedVerticalScrollBarVisibility == Visibility.Visible
                     else 0)
        inset = 24 + CARD_BORDER + ROW_PAD_X
        self.column_header.Margin = Thickness(inset, 14, inset + scrollbar, 6)

    def _fit_to_screen(self, sender, args):
        hh_energy_ui.fit_to_screen(self)
        self._align_header(None, None)

    def _card(self):
        card = Border()
        card.Background = C_CARD
        card.BorderBrush = C_LINE
        card.BorderThickness = Thickness(CARD_BORDER)
        card.CornerRadius = CornerRadius(8)
        card.Margin = Thickness(0, 0, 0, 12)
        stack = StackPanel()
        card.Child = stack
        return card, stack

    def _row(self, background=None, top_line=False, top_round=False):
        row = Border()
        row.Padding = Thickness(ROW_PAD_X, 7, ROW_PAD_X, 7)
        if background is not None:
            row.Background = background
        if top_line:
            row.BorderBrush = C_ROW_LINE
            row.BorderThickness = Thickness(0, 1, 0, 0)
        if top_round:
            row.CornerRadius = CornerRadius(7, 7, 0, 0)
        grid = column_grid()
        row.Child = grid
        return row, grid

    def _combo(self, options, selected, specials):
        combo = ComboBox()
        for option in options:
            combo.Items.Add(option)
        combo.SelectedItem = selected if selected in options else options[0]

        def recolor(sender, args):
            combo.Foreground = C_ACCENT if combo.SelectedItem in specials else C_TEXT
        combo.SelectionChanged += recolor
        recolor(None, None)
        return combo

    def _height_entry(self, text, combo):
        """Height box, shown only while combo is on Custom; outlined red
        while it isn't a number."""
        entry = TextBox()
        entry.Text = str(text)

        def sync(sender, args):
            entry.Visibility = (Visibility.Visible if combo.SelectedItem == zones_lib.CUSTOM
                                else Visibility.Hidden)

        def check(sender, args):
            bad = not is_number(entry.Text)
            entry.BorderBrush = C_BAD if bad else C_INPUT_BORDER
            entry.ToolTip = "Enter a number in {}".format(self.unit) if bad else None
        combo.SelectionChanged += sync
        entry.TextChanged += check
        sync(None, None)
        check(None, None)
        return entry

    def _level_card(self, level_name, level_zones, level_names, prev):
        card, stack = self._card()

        row, grid = self._row(C_LEVEL_BG, top_round=True)
        name = StackPanel()
        name.Orientation = Orientation.Horizontal
        name.VerticalAlignment = VerticalAlignment.Center
        name.Background = Brushes.Transparent     # clickable across its whole width
        name.Cursor = Cursors.Hand
        name.ToolTip = "Click to show or hide this level's zones"
        chevron = text_block(CHEVRON_OPEN, size=12, color=C_MUTED)
        chevron.Width = 18
        name.Children.Add(chevron)
        name.Children.Add(text_block(level_name, size=13.5, bold=True, trim=True))
        detail = text_block(u"   {:+.2f} {}  \u00b7  {} zone{}".format(
            self.elevations.get(level_name, 0), self.unit, len(level_zones),
            "" if len(level_zones) == 1 else "s"), color=C_MUTED)
        name.Children.Add(detail)
        place(grid, name, 0)

        saved = prev.get("level_constraints", {}).get(level_name)
        default = zones_lib.default_level_constraint(level_name, level_names, self.elevations, saved)
        level_combo = place(grid, self._combo(self.constraint_options, default,
                                              [zones_lib.TO_ROOF, zones_lib.CUSTOM]), 1)
        level_combo.ToolTip = "Top of every zone on this level that uses \"Use Level\""
        level_entry = place(grid, self._height_entry(
            prev.get("level_custom_heights", {}).get(level_name, zones_lib.DEFAULT_CUSTOM_HEIGHT),
            level_combo), 2)
        self.level_controls[level_name] = (level_combo, level_entry)
        stack.Children.Add(row)

        zones_panel = StackPanel()
        for zone in level_zones:
            zones_panel.Children.Add(self._zone_row(zone, level_combo, prev))
        stack.Children.Add(zones_panel)

        def set_expanded(expanded):
            zones_panel.Visibility = Visibility.Visible if expanded else Visibility.Collapsed
            chevron.Text = CHEVRON_OPEN if expanded else CHEVRON_CLOSED
            # Round the level row's bottom corners too while it's the whole card.
            row.CornerRadius = CornerRadius(7, 7, 0, 0) if expanded else CornerRadius(7)

        def toggle(sender, args):
            set_expanded(zones_panel.Visibility != Visibility.Visible)
        name.MouseLeftButtonUp += toggle
        self.level_expanders[level_name] = set_expanded
        return card

    def expand_all(self, sender, args):
        for set_expanded in self.level_expanders.values():
            set_expanded(True)

    def collapse_all(self, sender, args):
        for set_expanded in self.level_expanders.values():
            set_expanded(False)

    def _zone_row(self, zone, level_combo, prev):
        key = zone["key"]
        row, grid = self._row(top_line=True)

        name = DockPanel()
        name.LastChildFill = True
        mark = Border()
        mark.Width = 3
        mark.Height = 18
        mark.CornerRadius = CornerRadius(1.5)
        mark.Background = C_ACCENT
        mark.Opacity = 0.55
        mark.Margin = Thickness(4, 0, 10, 0)
        DockPanel.SetDock(mark, Dock.Left)
        name.Children.Add(mark)
        label = text_block(zone["name"], trim=True)
        name.Children.Add(label)
        name.ToolTip = "{}  (level {}, path {})".format(zone["name"], zone["level"], zone["path"])
        place(grid, name, 0)

        override = prev.get("zone_overrides", {}).get(key, zones_lib.USE_LEVEL)
        # Anything but Use Level is an override of the level row: blue.
        combo = place(grid, self._combo(self.zone_options, override, self.constraint_options), 1)
        combo.ToolTip = ("Use Level: follow this level's top constraint.\n"
                         "{}: extrude straight up to the roof above this zone.\n"
                         "Custom: type a height for this zone only.".format(zones_lib.TO_ROOF))
        entry = place(grid, self._height_entry(
            prev.get("zone_custom_heights", {}).get(key, zones_lib.DEFAULT_CUSTOM_HEIGHT), combo), 2)

        roof = CheckBox()
        roof.IsChecked = bool(prev.get("zone_roof_constraints", {}).get(key, False))
        roof.ToolTip = "Add a sloped attic on top of this zone"
        place(grid, roof, 3)

        attic = place(grid, self._combo(zones_lib.ATTIC_MODES,
                                        zones_lib.attic_mode(prev.get("zone_conditioned", {}).get(key)),
                                        []), 4)
        attic.ToolTip = ("Attached: the attic joins this zone.\n"
                         "Detached: the attic becomes its own zone.")

        def sync(sender, args):
            # A To Roof zone already reaches the roof, so it can't take an
            # attic; its constraint may come from the level row.
            effective = level_combo.SelectedItem if combo.SelectedItem == zones_lib.USE_LEVEL \
                else combo.SelectedItem
            to_roof = effective == zones_lib.TO_ROOF
            roof.IsEnabled = not to_roof
            attic.IsEnabled = bool(roof.IsChecked) and not to_roof
        roof.Checked += sync
        roof.Unchecked += sync
        combo.SelectionChanged += sync
        level_combo.SelectionChanged += sync
        sync(None, None)

        self.zone_controls.append((zone, combo, entry, roof, attic, row))
        return row

    # -- Buttons ----------------------------------------------

    def on_save(self, sender, args):
        level_choices = OrderedDict(
            (name, (combo.SelectedItem, entry.Text))
            for name, (combo, entry) in self.level_controls.items())
        zones = [controls[0] for controls in self.zone_controls]
        zone_choices = [
            (combo.SelectedItem, entry.Text, bool(roof.IsChecked), attic.SelectedItem or "Attached")
            for zone, combo, entry, roof, attic, row in self.zone_controls]
        data, problem = zones_lib.build_data(zones, level_choices, zone_choices, self.elevations)
        if problem is not None:
            zone, message = problem
            self.status_text.Text = "Zone '{}' on {}: {}".format(zone["name"], zone["level"], message)
            self.level_expanders[zone["level"]](True)
            self.UpdateLayout()
            row = next(c[5] for c in self.zone_controls if c[0] is zone)
            row.BringIntoView()
            return
        self.result = data
        self.Close()

    def on_cancel(self, sender, args):
        self.Close()


# -- Main ----------------------------------------------------------

doc = revit.doc
detail = __shiftclick__  # noqa: F821 (set by pyRevit)

views = hh_energy.zone_plans(doc, hh_energy_settings.zone_levels(doc))
if not views:
    msg.info("No zone plans yet",
             "This model has no '{}<level>' zone plans. Run Setup All first, then draw the "
             "zones as filled regions.".format(hh_energy.ZONE_PLAN_PREFIX), exit=True)

gh = hh_energy_gh.grasshopper()
units = hh_energy_gh.rhino_units()
if gh is None or units is None:
    msg.info("Start Rhino first",
             "Rhino.Inside isn't running. Click Start on the HH Energy tab first.", exit=True)
conversion, unit = units

readers = hh_energy_gh.find_components(gh, zones_lib.READER_NICKNAME)
if not readers:
    msg.warning("The HH Energy definition isn't open",
                "No Grasshopper component is nicknamed {}. Click Start on the HH Energy tab, "
                "or shift-click it to pick the definition.".format(zones_lib.READER_NICKNAME),
                exit=True)
gh_doc, reader = readers[0]

# Resolved exactly as the reader does: the folder stored in the model, else
# the model's own folder.
folder, base_name, path_error = zones_lib.resolve_project_folder(
    doc, hh_energy_settings.save_folder(doc))
if path_error:
    msg.warning("Check the save folder", path_error, exit=True)
save_path = zones_lib.save_path(folder, base_name)

# While the Grasshopper writer is still in the definition, use its faceting.
max_sag, max_seg = zones_lib.MAX_SAG, zones_lib.MAX_SEG
writers = hh_energy_gh.find_components(gh, WRITER_NICKNAME)
if writers:
    max_sag = float(hh_energy_gh.input_value(writers[0][1], "max_sag") or max_sag)
    max_seg = int(hh_energy_gh.input_value(writers[0][1], "max_seg") or max_seg)

zones, warnings = zones_lib.collect_zones(doc, views, conversion, max_sag, max_seg)
if not zones:
    msg.info("No zones yet",
             "Draw the zones as filled regions in the {} zone plans first.".format(
                 hh_energy.ZONE_PLAN_PREFIX), exit=True)

# Names become the zones' identities in Grasshopper and the export, so
# clashes are fixed before any heights are set.
problems = zones_lib.name_problems(zones)
if problems:
    output = script.get_output()
    output.set_title("HH Energy: Zone names")
    output.print_md("# Fix these zone names first")
    zones_lib.print_name_problems(output, problems)
    msg.warning("Fix the zone names first",
                "{} zone name problem(s) need fixing before heights can be set. The report "
                "lists which zones.".format(len(problems)), exit=True)

elevations = zones_lib.level_elevations(doc, conversion)
level_names = sorted(elevations, key=elevations.get)
zones_by_level = OrderedDict()
for zone in zones:
    zones_by_level.setdefault(zone["level"], []).append(zone)
active_levels = [name for name in level_names if name in zones_by_level]

dialog = ZoneHeightsDialog(
    zones_by_level, active_levels, level_names, elevations, unit,
    zones_lib.load_previous(save_path),
    u"{}  \u00b7  {} zones on {} levels  \u00b7  units: {}".format(
        doc.Title, len(zones), len(active_levels), unit))
dialog.ShowDialog()
data = dialog.result
if data is None:
    script.exit()

try:
    zones_lib.write_json(save_path, data)
except Exception as error:
    msg.error("Couldn't save the zone heights", "Nothing was changed in Grasshopper.",
              details="{}\n\n{}".format(save_path, error), exit=True)

try:
    # On a model switch this already recomputes the reader with the heights
    # just saved; the solve below is then a quick repeat.
    hh_energy_gh.follow_model(gh, doc, "Updating zone geometry...")
    hh_energy_gh.expire_and_solve(gh, gh_doc, [reader], "Updating zone geometry...")
except Exception as error:
    msg.error("Grasshopper didn't update",
              "The zone heights were saved, but Grasshopper couldn't update.",
              details=error, exit=True)

summary = "Saved {} zones and updated Grasshopper.".format(len(data["heights"]))
if warnings:
    summary += " {} warning(s): shift-click for details.".format(len(warnings))
try:
    forms.toast(summary, title="HH Energy")
except Exception:
    msg.success("Zone heights saved", summary)

if detail:
    output = script.get_output()
    output.set_title("HH Energy: Zone Heights")
    output.print_md("# Zone heights")
    output.print_md("Saved to `{}`".format(save_path))
    output.print_md("Faceting: max sagitta {} {}, at most {} facets per arc".format(max_sag, unit, max_seg))
    output.print_table(
        [[name, level, zones_lib.TO_ROOF if to_roof else "{:.2f} {}".format(height, unit),
          "yes" if roof else "", len(holes) or ""]
         for name, level, height, to_roof, roof, holes in zip(
             data["names"], data["levels"], data["heights"], data["to_roof_flags"],
             data["roof_flags"], data["holes"])],
        columns=["Zone", "Level", "Height", "Attic", "Holes"])
    for warning in warnings:
        output.print_md("**Warning:** {}".format(warning))
