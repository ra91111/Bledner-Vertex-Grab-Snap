# Vertex Grab Snap

![Vertex Grab Snap — Grab any point. Snap precisely.](https://raw.githubusercontent.com/ra91111/Bledner-Vertex-Grab-Snap/main/featured-image.png)

**Grab anywhere. Snap precisely.**

Vertex Grab Snap adds a dedicated **Grab & Snap** toolbar tool for moving selected objects, mesh elements and UV islands from an exact geometry point, rather than only from the object origin or selection pivot. Inspired by point-based snapping workflows in 3D modeling tools.

Click normally to select. Drag past Blender’s drag threshold to grab from the original press point. Timings are session-only. Tool options remain scene-specific.

## Downloads

**Latest tested candidate: 1.0.21** — [Download CI artifact](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49879604227/artifacts/17037197719) (sign-in required; temporary artifact). Passed the expanded 20,000-object suite on Blender 4.5.0 and 5.3.0. Initial target lookup remains costly in crowded scenes.

- **Latest stable release: 1.0.20** — [Download installable ZIP](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/releases/download/v1.0.20/vertex_grab_snap-1.0.20.zip).
- [Release notes](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/releases/tag/v1.0.20) · [Verified Blender test run](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49873766978).

Version 1.0.20 improves initial drag responsiveness by deferring mesh access, optimizing dense lookups and isolating session settings. See [CHANGELOG.md](CHANGELOG.md) for details.

## Features

- Grab vertices, arbitrary edge positions and exact edge midpoints in Object Mode, mesh Edit Mode and the UV Editor.
- Grab a visible selected mesh face at the actual surface hit point in Object Mode.
- Use supported Blender magnet and snap-target settings, including vertex, edge, midpoint, grid and increment snapping; 3D face targets are supported where enabled.
- Keep the regular Move gizmo for pivot-based movement. Object origins are not rewritten.
- Move multiple selected objects or selected UV coordinates; use axis constraints, undo and cancel.
- Dense geometry indexing uses chunked NumPy arrays, bulk mesh projection, spatial filtering and adaptive drag updates. No fixed vertex-count cutoff.
- Standalone, offline operation with Blender-bundled NumPy. No other add-on or additional Python package is required.

## Compatibility

Minimum Blender version: **4.5.0**. Development target: Blender 4.5 LTS through 5.3. Version 1.0.20 passed automated packaging, headless regression and virtual-display toolbar click-and-drag tests in Blender 4.5.0 and 5.3.0. The suite includes dense scenes with 2,060,820 vertices, UV snapping, target filtering, cancellation, overlapping instances and nested selections. Intermediate versions and manual interaction on different hardware are not independently verified. Later versions are not certified.

## Installation

1. Download an installable ZIP from Downloads above (not GitHub's automatic source archive).
2. In Blender, open **Edit → Preferences → Get Extensions**, open the menu and choose **Install from Disk**. Select the ZIP. Enable the extension if needed.
3. Press **T** to reveal the toolbar in the 3D View or UV Editor. Choose **Grab & Snap**, near the Move tool. The icon shows a cube, a dashed guide and a crosshair.

## How to use

1. Select the objects, mesh elements or UVs that should move. Select an entire UV island if you want to move it rigidly.
2. Activate Grab & Snap. Click and drag a selected vertex, edge or midpoint. In Object Mode, you can also grab a visible selected face.
3. Enable the editor's magnet and choose supported snap targets. Release the left mouse button to confirm. The grabbed point acts as the movement reference.
4. Use the normal Move gizmo for ordinary pivot-based translation, which uses Blender's native snap-base rules rather than the grabbed point.

| Control | Function |
| --- | --- |
| Left mouse drag | Grab and move from geometry |
| Ctrl | Temporarily invert snapping |
| X / Y / Z | Toggle world-axis constraint (X / Y in UV Editor) |
| Esc / right mouse | Cancel and restore the original positions |
| Release / Enter | Confirm |
| Ctrl+Z | Blender undo |

### Tool settings

- **Direct Grab** (off by default) moves the visible selectable mesh under the pointer in Object Mode or one visible UV island in the UV Editor during Edit Mode. The selection stays unchanged. Mesh Edit Mode in the 3D View keeps its usual selection-based behavior. Start on a mesh surface, or on or near a UV island. UV islands follow shared edges with matching UV endpoints. Overlapping islands may be ambiguous. Large islands require an extra connectivity search.
- **Pick Radius:** The shared default is 64 pixels in the 3D View and UV Editor. Existing saved overrides are preserved. Adjust screen-space grab/snap tolerance. Nearby vertices take priority, then midpoints, edges and object faces.
- **Face Grab:** Enable or disable Object Mode surface grabbing.
- **Floor Grid:** In perspective, absolute Grid snapping projects the reference onto world Z=0 when no axis constraint is active. Disable this if you want to preserve the view-depth-based target.
- **UV Edges** and **UV Midpoints** independently add snap destinations in the UV Editor. Both start off. Enable the UV magnet or hold Ctrl to snap. Native UV vertex and grid choices stay unchanged. When several target types are enabled, nearby vertices take priority. For midpoint-only placement, turn off Vertex and UV Edges.
- In the 3D View, **Only Selectable** filters external object targets. In mesh Edit Mode the native self, other edited objects and non-edited object filters determine which targets are eligible. Selected geometry can still move.
- **Move Gizmo:** Show the standard translation gizmo. Enable Show Gizmos and Move Gizmo if needed. Installation leaves viewport settings unchanged.

For absolute placement, use **Grid** instead of **Increment**. In UV editing, fixed grid and image-pixel spacing are read from the UV editor where supported; dynamic spacing is estimated from view scale.

## Supported scope and limitations

- Mesh geometry only for geometry sources and targets. Face grabbing is Object Mode only.
- The custom drag honors the supported snap-target modes, not every native option (for example volume, perpendicular, individual face projection, rotation alignment or proportional editing). The native Move gizmo is separate.
- Axis constraints in the custom drag use world axes (UV axes in the UV Editor), not every transform orientation.
- Screen-space proximity may select occluded vertices or edges. Object Mode rejects selected objects with location locks or constraints.
- There is no live viewport navigation during a drag. Large BMesh and UV selections, dense edge/face indexes and limited RAM can still cause delays. Grid spacing can differ from the displayed grid at some zoom levels.
- Test on a copy of important production scenes. Report reproducible problems with Blender version, OS, selection/snap settings and a small sample file if possible.

## Privacy and license

Runs locally; no network access, telemetry, external services or file writes by the add-on. Reads its bundled toolbar icon. Licensed under GPL-3.0-or-later; see LICENSE.txt. Development was AI-assisted. The tool is an independent project and is not affiliated with Blender Foundation or Autodesk.

## Development

The extension source lives at the repository root. The repository includes the editable icon triangle data and a reproducible generator. For distribution, use the separate installable release ZIP; do not install this GitHub source archive. To rebuild an extension without repository-only marketing assets, copy `__init__.py`, `blender_manifest.toml`, `LICENSE.txt` and `icons/` into a clean staging directory named `vertex_grab_snap`, then run:

```bash
blender --command extension build --source-dir vertex_grab_snap
blender --command extension validate vertex_grab_snap-1.0.21.zip
```

See `CHANGELOG.md`, `RELEASE_NOTES.md` and `SUBMISSION_CHECKLIST.md` for release history and manual testing steps.

## Development builds and latency checks

On a push to main, check both Blender jobs under Actions before installing the candidate. Extract the outer artifact once. Install the inner ZIP from disk. Use a disposable scene.

Enable **Timings** in Grab & Snap tool settings. On Windows, open Window → Toggle System Console. Compare the same drag with the magnet off and with Vertex, Edge and Face separately. Record the first grab and a repeated grab. The [VGS] lines measure preparation, target lookup and geometry writes in milliseconds, excluding GPU display and subsequent dependency graph updates. Dense overlapping targets can still stall on first entry. UV preparation and dense Edit Mode operations still scale with mesh size.

The headless suite also checks target filtering, UV edge and midpoint switches, Ctrl inversion, Esc, right-click and window deactivation. It exercises registration, mesh picking, movement, target lookup and Edit Mode restoration. It uses synthetic screen coordinates and does not measure rendered frame latency. Run in a fresh background session only.

### Close-up snapping

Dense vertex and edge targets are projected on first contact. The tool reuses these projections until the drag ends and checks blocks near the pointer. The cache has a soft budget of about 192 MiB for projected arrays. Active targets, temporary arrays and other indexes can use more. Face centers use a separate path. A new drag starts with fresh geometry.

With Timings enabled, compare dense_reads against loaded while crossing several meshes. A steady dense_reads value means the drag is reusing projections. A first visit, overlapping meshes or a return after eviction can still cost time.

To run the regression suite from the repository root in an isolated Blender process, use:

```bash
blender -b --factory-startup --python-exit-code 1 -P tests/many.py -- .
```

The test builds 3,000 background cubes and 20 independent dense grids. It checks positions across three adjacent targets at two camera distances. TRAVERSE reports total lookup time across 81 positions, the 95th percentile and the slowest lookup. These are CPU measurements with synthetic pointer positions, excluding GPU drawing and event delivery.
