"""Shared bits for the HH Energy WPF dialogs."""
import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")
clr.AddReference("System.Windows.Forms")
from System.Windows import Point, PresentationSource
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import BrushConverter
import System.Windows.Forms as WinForms

SCREEN_MARGIN = 24      # DIPs kept clear of the screen edge

_brushes = BrushConverter()


def brush(hex_color):
    return _brushes.ConvertFromString(hex_color)


def fit_to_screen(window):
    """Keep a window inside the working area of the monitor it opened on
    (Revit's). The monitor's pixels are converted to WPF units, so the limit
    is right at any display scaling. Call from the window's Loaded event."""
    source = PresentationSource.FromVisual(window)
    if source is None:
        return
    area = WinForms.Screen.FromHandle(WindowInteropHelper(window).Handle).WorkingArea
    to_dip = source.CompositionTarget.TransformFromDevice
    top_left = to_dip.Transform(Point(area.Left, area.Top))
    bottom_right = to_dip.Transform(Point(area.Right, area.Bottom))
    max_w = bottom_right.X - top_left.X - 2 * SCREEN_MARGIN
    max_h = bottom_right.Y - top_left.Y - 2 * SCREEN_MARGIN
    window.MinWidth = min(window.MinWidth, max_w)
    window.MinHeight = min(window.MinHeight, max_h)
    window.MaxWidth = max_w
    window.MaxHeight = max_h
    if window.Width > max_w:
        window.Width = max_w
    window.UpdateLayout()
    window.Left = max(top_left.X + SCREEN_MARGIN,
                      min(window.Left, bottom_right.X - SCREEN_MARGIN - window.ActualWidth))
    window.Top = max(top_left.Y + SCREEN_MARGIN,
                     min(window.Top, bottom_right.Y - SCREEN_MARGIN - window.ActualHeight))
