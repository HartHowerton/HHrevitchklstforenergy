"""Takes the selected elements out of the apertures and shades lists. A click on any part of a curtain wall counts as the whole wall; shift-click to remove only the picked panels."""
import hh_energy_lists_ui

hh_energy_lists_ui.edit(None, single=__shiftclick__)  # noqa: F821
