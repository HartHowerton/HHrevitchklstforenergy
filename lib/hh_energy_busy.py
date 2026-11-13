"""A small "working..." window that stays live while Revit's main thread is
blocked, e.g. by a Grasshopper solve. It runs on its own UI thread, so it
must never touch the Revit API; the optional progress callable is polled
from that thread and should only read simple values."""
import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System import Action, TimeSpan
from System.Diagnostics import Stopwatch
from System.Threading import ApartmentState, ManualResetEventSlim, Thread, ThreadStart
from System.Windows import (ResizeMode, SizeToContent, Thickness, Window,
                            WindowStartupLocation, WindowStyle)
from System.Windows.Controls import ProgressBar, StackPanel, TextBlock
from System.Windows.Threading import Dispatcher, DispatcherPriority, DispatcherTimer

POLL_SECONDS = 0.25


class BusyWindow(object):
    """Use as a context manager around the blocking call:

        with BusyWindow("HH Energy", "Updating zones...", progress):
            gh_doc.NewSolution(False)

    progress, if given, returns (done, total) or (done, total, label) and is
    shown as a filling bar with a count, and the label (what is running now)
    under the message; without it the bar just runs back and forth."""

    def __init__(self, title, message, progress=None):
        self.title = title
        self.message = message
        self.progress = progress
        self._window = None
        self._thread = None
        self._ready = None

    def __enter__(self):
        self._ready = ManualResetEventSlim(False)
        self._thread = Thread(ThreadStart(self._run))
        self._thread.SetApartmentState(ApartmentState.STA)
        self._thread.IsBackground = True
        self._thread.Start()
        # Wait until the window is up, so it shows before the main thread blocks.
        self._ready.Wait(TimeSpan.FromSeconds(3))
        return self

    def __exit__(self, exc_type, exc, tb):
        window = self._window
        if window is not None:
            window.Dispatcher.Invoke(Action(window.Close))
            window.Dispatcher.BeginInvokeShutdown(DispatcherPriority.Normal)
        self._thread.Join(TimeSpan.FromSeconds(3))
        return False

    def _run(self):
        try:
            self._window = self._build()
            self._window.Show()
        finally:
            self._ready.Set()
        if self._window is not None:
            Dispatcher.Run()

    def _build(self):
        window = Window()
        window.Title = self.title
        window.Width = 340
        window.SizeToContent = SizeToContent.Height
        window.ResizeMode = ResizeMode.NoResize
        window.WindowStyle = WindowStyle.ToolWindow
        window.WindowStartupLocation = WindowStartupLocation.CenterScreen
        window.Topmost = True
        window.ShowActivated = False
        window.ShowInTaskbar = False

        panel = StackPanel()
        panel.Margin = Thickness(16)
        message = TextBlock()
        message.Text = self.message
        running = TextBlock()
        running.Margin = Thickness(0, 6, 0, 0)
        running.Opacity = 0.85
        bar = ProgressBar()
        bar.Height = 14
        bar.Margin = Thickness(0, 10, 0, 6)
        bar.IsIndeterminate = True
        status = TextBlock()
        status.Opacity = 0.7
        for child in (message, running, bar, status):
            panel.Children.Add(child)
        window.Content = panel

        clock = Stopwatch.StartNew()
        progress = self.progress

        def tick(sender, args):
            text = "Elapsed {:.0f} s".format(clock.Elapsed.TotalSeconds)
            if progress is not None:
                try:
                    values = tuple(progress())
                    done, total = values[0], values[1]
                    label = values[2] if len(values) > 2 else None
                    running.Text = "Running: {}".format(label) if label else ""
                    if total:
                        bar.IsIndeterminate = False
                        bar.Maximum = total
                        bar.Value = done
                        text = "Components computed: {} / {}    {}".format(done, total, text)
                except Exception:
                    pass
            status.Text = text

        timer = DispatcherTimer()
        timer.Interval = TimeSpan.FromSeconds(POLL_SECONDS)
        timer.Tick += tick
        timer.Start()
        tick(None, None)
        return window
