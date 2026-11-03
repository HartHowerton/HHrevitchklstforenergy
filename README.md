# HH Energy (pyRevit extension)

Adds an **HH Energy** tab to Revit that prepares a model for HH Energy geometry processing.

| Button | What it does |
|---|---|
| Setup All | Runs the four setup steps below, then opens the HH Energy 3D view |
| Filled Region | Creates the `HH Energy` filled region type (solid green R0 G180 B0, not masking) and sets 50% transparency on HH Energy filled regions in the active view |
| View Template | Creates the `HH_ENERGY_3D` view template: controls only V/G Model and Annotation plus the HH view parameters, and shows only Walls, Windows, Roofs, Doors, Levels and Detail Items (filled regions) |
| 3D View | Creates the `HH Energy` 3D view with `HH_ENERGY_3D` applied |
| Area Plans | Creates an `HH Energy_<level>` area plan for every level in a dedicated `HH Energy` area scheme, with HH View Group `Energy Analysis`, Subgroup `Floor Plans`, Type `02-Coordination`. No area boundary lines are drawn |
| Region Overlaps | Lists `HH Energy` filled regions that overlap each other, level by level, in area plans whose name starts with `HH Energy`. Regions that only share an edge are not counted. Ids in the report are clickable |

The template and view get HH View Group `Energy Analysis`, HH View Subgroup `3D Views` and HH View Type `02-Coordination`.

Every button finds its element by name, so running it again resets settings instead of making copies. Each run is one undo step.

## Install

Copy this folder, named `HHEnergy.extension`, into `%APPDATA%\pyRevit\Extensions\` and reload pyRevit.

## Change settings

Names, color, transparency, categories and parameter values are at the top of `lib/hh_energy.py`; the area plan name prefix for the overlap check is in `lib/hh_energy_overlaps.py`.
