# HH Energy (pyRevit extension)

Adds an **HH Energy** tab to Revit that prepares a model for HH Energy geometry processing. The panels follow the workflow, left to right: **Setup** the model, draw zones and **Check** them, pick the **Apertures and Shades** in the HH Energy view (all Revit work: Add Aperture, Add Shade, Remove, Picked Only), then the final processing in **Rhino** (Start, Load Geometry, Zone Heights, Export).

| Button | What it does |
|---|---|
| Setup All | Asks for the save folder and the levels with zones (see Zone Plans), then runs the setup steps below and opens the HH Energy 3D view |
| Filled Region | Creates the `HH Energy` filled region type (solid green R0 G180 B0, not masking) and sets 50% transparency on HH Energy filled regions in the active view |
| View Template | Creates the `HH_ENERGY_3D` view template for the `HH Energy` view: controls only V/G Model and Annotation plus the HH view parameters, shows only Ceilings, Columns, Structural Columns, Curtain Panels, Curtain Systems, Curtain Wall Mullions, Detail Items, Doors, Floors, Generic Models, Hardscape, Mass, Roofs, Stairs, Vertical Circulation, Walls, Windows and Levels |
| 3D View | Creates the `HH Energy` 3D view with `HH_ENERGY_3D`, at coarse detail, and opens it: the building as it is, with the two lists coloured on it, apertures cyan and shades orange (the `CFG_Bake` layer colours in Rhino). The colours are overrides on the elements in this view only, so Add and Remove redraw just what they change; 3D View recolours the whole view from the lists. The lists are the selection sets `HH Energy Apertures` and `HH Energy Shades`; what is coloured is what Load Geometry sends to Grasshopper. The first time, apertures gets windows and glazed doors (a material name contains glass, glazing or glaz) hosted in Exterior or Foundation walls or in roofs, and the panels of exterior or foundation curtain walls and of curtain systems; shades gets every roof, fascia, gutter and soffit. Running it again keeps the lists as edited; shift-click fills both again from the rules |
| Zone Plans | Asks for the save folder first, then the levels that get zones (the pyRevit version of Grasshopper's `MASS_ZoneWriter`). Creates an `HH_ENERGY - <level>` floor plan for each chosen level only, with HH View Group `Energy Analysis`, Subgroup `Floor Plans`, Type `02-Coordination`. The folder and levels are saved in the model (see below). Every click shows the dialog again (preselected with the saved choices), makes any missing plans and opens them all |
| Overlaps and Gaps | The pyRevit version of Grasshopper's `MASS_OverlapCheck`, plus the zone name check. Checks every filled region in the zone plans, level by level, for overlaps (including a zone inside another) and gaps (parallel edges closer than 1 ft but not touching; boundary segments under 1/2" are ignored as drafting noise). Circles each issue in the zone plans, red for overlaps and orange for gaps (`HH Energy Overlap` / `HH Energy Gap` line styles), and reports each issue with how to fix it. Ids in the report zoom to it |
| Snap Zones | Lines up zone edges that are meant to be one wall: neighbouring edges that run almost parallel within a snap distance (2" by default) move onto one line, the one most zones already sit on, and corners slide along the edges next to them so angled walls keep their angles. Lists every proposed change for review first, and zones that would change too much (sharp corners, edges next to curves, area change over 2%) for fixing by hand. One undo step; Overlaps and Gaps runs again afterwards. Snapped views' regions are recreated in their original order, so zone numbering for Grasshopper and Zone Heights is kept |
| Clear Markers | Removes those rings; other overrides such as transparency are kept |
| Add Aperture | Puts the selected elements in the apertures list (and takes them out of shades). A click on any part of a curtain wall (panel, mullion, door) counts as the whole wall and adds its panels; shift-click to add only the picked panels |
| Add Shade | Puts the selected elements in the shades list (and takes them out of apertures). Curtain walls work as in Add Aperture |
| Remove | Takes the selected elements out of both lists. Curtain walls work as in Add Aperture |
| Picked Only | Switches the `HH Energy` view between the whole building and only the two lists (a temporary isolate that keeps curtain walls visible so their panels show), to check what sits inside the building |
| Start | Starts Rhino.Inside and opens the HH Energy Grasshopper definition with its editor hidden, then enables Load Geometry, Zone Heights and Export. Asks for the `.gh` the first time and remembers it per user; shift-click to pick another. Those buttons are greyed out from when pyRevit loads until Start has run |
| Load Geometry | Recomputes `CFG_SelectionSets` in the definition, which reads the two lists, and everything downstream of it, then reports how many apertures and shades Grasshopper has. Run it after changing the lists. Needs Start |
| Zone Heights | Opens the zone extrusion dialog (the pyRevit version of Grasshopper's `MASS_ExtrudeWriter`): top constraint per level, overrides per zone, To Roof, attics; each level's zone list collapses. Won't open while two zones share a name, or two names export as the same identifier. Saves `<model>_zone_constraints.json` where `MASS_ExtrudeReader` reads it, then recomputes the definition with a progress window. Shift-click for a report |
| Export | Runs `CFG_Export` in the definition once and reports the result: `<model>_geometry_export.json` in the save folder, with room/aperture/shade counts. The building silhouette for the web map is made from the zones (every zone's outline combined, one outer outline per building) unless `_silhouette` is wired in Grasshopper. Blocked while zone names clash. Needs Start; in Grasshopper, `CFG_Export` must be nicknamed `CFG_Export` and its `_run` input unwired or on a Boolean Toggle. Shift-click for the summary in the output window |

The templates and 3D views get HH View Group `Energy Analysis`, HH View Subgroup `3D Views` and HH View Type `02-Coordination`.

Every button finds its element by name, so running it again resets settings instead of making copies. Each run is one undo step.

## Save folder and levels

The save folder and the chosen levels are stored in the model (extensible storage on Project Information, schema `HHEnergySettings`), so they travel with it, cloud models included. The Grasshopper scripts that read or write the project files (`MASS_ExtrudeReader`, `CFG_Export`) use the same folder: the one stored here, else the model's own folder. Zone plans of levels taken off the list stay in the model but are skipped.

## Install

Copy this folder, named `HHEnergy.extension`, into `%APPDATA%\pyRevit\Extensions\` and reload pyRevit.

For a shared install, keep the folder on the network drive (read-only for most users is fine: the extension writes nothing into its own folder) and add its parent folder in pyRevit Settings > Custom Extension Directories. Everyone then runs the same version, and all project data stays in each project's save folder and in the model.

## Change settings

Names, color, transparency, categories and parameter values are at the top of `lib/hh_energy.py`, including the `HH_ENERGY - ` zone plan prefix. Zone dialog defaults (faceting, custom height) are at the top of `lib/hh_energy_zones.py`; overlap and gap tolerances and marker colours at the top of `lib/hh_energy_overlaps.py`; snap limits at the top of `lib/hh_energy_snap.py`.
