# Vertex Grab Snap 1.0.21 — Large Scene Performance Update

- Batch small vertex index blocks and reuse linked small-mesh coordinates within a drag, with bounded cache entries and cleanup.
- Add mixed mesh/light object-count regressions at 1,000, 5,000, 8,400 and 20,000 objects.
- All automated tests passed on Blender 4.5.0 and 5.3.0 ([CI run](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49879604227)). Initial lookup remains expensive in heavily overlapping scenes; production scene files have not been tested.

Minimum Blender version: 4.5.0. GPL-3.0-or-later.
