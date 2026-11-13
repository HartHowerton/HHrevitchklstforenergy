"""Adds the selected elements to the shades list: they show in orange in the HH Energy view and go to Grasshopper as shades. A click on any part of a curtain wall counts as the whole wall; shift-click to add only the picked panels."""
import hh_energy
import hh_energy_lists_ui

hh_energy_lists_ui.edit(hh_energy.SHADE_SET, single=__shiftclick__)  # noqa: F821
