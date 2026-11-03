# HH Energy (pyRevit extension)

Adds an **HH Energy** tab to Revit that prepares a model for HH Energy geometry processing.

| Button | What it does |
|---|---|
| Setup All | Runs all three steps below, then opens the HH Energy 3D view |
| Filled Region | Creates the `HH Energy` filled region type (solid green, not masking) and sets 50% transparency on HH Energy filled regions in the active view |
| View Template | Creates the `HH_ENERGY_3D` view template: controls only V/G Model and Annotation plus the HH view parameters, and shows only Walls, Windows, Roofs, Doors, Levels and Detail Items (filled regions) |
| 3D View | Creates the `HH Energy` 3D view with `HH_ENERGY_3D` applied |

The template and view get HH View Group `Energy Analysis`, HH View Subgroup `3D Views` and HH View Type `02-Coordination`.

Every button finds its element by name, so running it again resets settings instead of making copies. Each run is one undo step.

## Install

Copy this folder, named `HHEnergy.extension`, into `%APPDATA%\pyRevit\Extensions\` and reload pyRevit.

## Change settings

Names, color, transparency, categories and parameter values are at the top of `lib/hh_energy.py`.
