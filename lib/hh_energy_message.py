"""Friendly HH Energy message boxes.

pyRevit's forms.alert is a Revit TaskDialog with a yellow warning icon, even
when the news is good ("HH Energy is set up"), which worried users. These
show a small dialog in the plugin's own style instead, with a badge that says
what kind of message it is:

    success   green tick    it worked
    info      blue i        a reminder or a next step
    warning   amber !       something needs attention before going on
    error     red cross     it didn't work; the technical text goes in details

Each returns True for the main button and False for Cancel or closing the
window. exit=True ends the calling script afterwards, like forms.alert's
exitscript.
"""
import os

from pyrevit import forms, script

import hh_energy_ui

_XAML = os.path.join(os.path.dirname(__file__), "Message.xaml")

# kind: (glyph, glyph colour, badge background)
_KINDS = {
    "success": (u"\u2713", "#1F7A4D", "#E3F2EA"),
    "info": (u"i", "#2B7BB9", "#E4EFF8"),
    "warning": (u"!", "#B26A00", "#FBF0DC"),
    "error": (u"\u2715", "#B03A2E", "#F8E5E3"),
}


class _MessageDialog(forms.WPFWindow):
    def __init__(self, heading, body, kind, ok, cancel, details, title):
        forms.WPFWindow.__init__(self, _XAML)
        glyph, color, tint = _KINDS.get(kind, _KINDS["info"])
        self.Title = title
        self.badge.Background = hh_energy_ui.brush(tint)
        self.badge_glyph.Text = glyph
        self.badge_glyph.Foreground = hh_energy_ui.brush(color)
        self.heading_text.Text = heading
        self._show_text(self.body_text, body)
        if details:
            self.details_text.Text = details
        else:
            self.details_box.Visibility = _collapsed()
        self.ok_button.Content = ok
        if cancel:
            self.cancel_button.Content = cancel
        else:
            # Esc and the window's close button still dismiss it.
            self.cancel_button.Visibility = _collapsed()
            self.ok_button.IsCancel = True
        self.confirmed = False
        self.ok_button.Click += self._on_ok
        self.cancel_button.Click += self._on_cancel
        self.Loaded += lambda sender, args: hh_energy_ui.fit_to_screen(self)

    @staticmethod
    def _show_text(block, text):
        if text:
            block.Text = text
        else:
            block.Visibility = _collapsed()

    def _on_ok(self, sender, args):
        self.confirmed = True
        self.Close()

    def _on_cancel(self, sender, args):
        self.Close()


def _collapsed():
    from System.Windows import Visibility
    return Visibility.Collapsed


def show(heading, body="", kind="info", ok="OK", cancel=None, details=None,
         title="HH Energy", exit=False):
    """Show one message; see the module docstring. Falls back to pyRevit's
    plain alert if the dialog can't be built, so a message is never lost."""
    details = u"{}".format(details) if details is not None else None
    try:
        dialog = _MessageDialog(heading, body, kind, ok, cancel, details, title)
        dialog.ShowDialog()
        confirmed = dialog.confirmed
    except Exception:
        text = u"\n\n".join(part for part in (heading, body, details) if part)
        if cancel:
            confirmed = bool(forms.alert(text, title=title, ok=False, yes=True, no=True,
                                         warn_icon=kind in ("warning", "error")))
        else:
            forms.alert(text, title=title, warn_icon=kind in ("warning", "error"))
            confirmed = True
    if exit:
        script.exit()
    return confirmed


def success(heading, body="", details=None, exit=False):
    return show(heading, body, "success", details=details, exit=exit)


def info(heading, body="", details=None, exit=False):
    return show(heading, body, "info", details=details, exit=exit)


def warning(heading, body="", details=None, exit=False):
    return show(heading, body, "warning", details=details, exit=exit)


def error(heading, body="", details=None, exit=False):
    return show(heading, body, "error", details=details, exit=exit)


def confirm(heading, body="", ok="OK", cancel="Cancel", kind="info"):
    """Ask before doing something. True only if the main button was clicked."""
    return show(heading, body, kind, ok=ok, cancel=cancel)
