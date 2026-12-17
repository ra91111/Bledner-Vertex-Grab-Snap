# Changelog

## 1.0.22 — Direct Grab and selection fixes
- Direct Grab now works from a face interior even when Face Grab is off. Face Grab still controls the selection-based workflow.
- Drag from empty space to box-select in the 3D View or UV Editor.
- Ctrl+click stays available to Blender and custom keymaps. Start dragging first, then hold Ctrl to invert snapping.
- The snap marker scales with the interface. The default pick radius remains 64 px in both editors.
- Linked mesh coordinate reuse is limited to one evaluation pass. The header flags unsupported individual face snapping.
- Tool settings are shared for the session. Enabling or disabling the extension leaves viewport gizmo preferences unchanged.

## 1.0.21 — Stable Large Scene Performance Update

- Batch small vertex and edge index blocks to reduce per-object lookup overhead.
- Reuse linked small-mesh coordinates within a drag, with bounded caching and cleanup.
- Repeated edge lookup in the 8,400-object synthetic scene improved from 53.39 ms to 2.08 ms (25.7×).
- Initial edge lookup improved from 490.97 ms to 421.06 ms in the same Blender 5.3.0 benchmark.
- Passed automated regression tests in Blender 4.5.0 and 5.3.0, including scenes with up to 20,000 objects.
- Maintainer confirmed successful manual testing and designated this build stable on December 16, 2026.

Initial indexing remains costly in heavily overlapping scenes. Production-scene benchmarks have not been independently completed. CI timings may vary.

[Download tested build](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49883266722/artifacts/17039532632) (temporary CI artifact; extract the inner installable ZIP).
[Automated test results](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49883266722).

Minimum Blender version: 4.5.0. GPL-3.0-or-later.

## 1.0.20 — Dense mesh drag responsiveness
- Defer mesh access until the drag threshold, optimize dense lookups and isolate session settings.
- GitHub Actions passed on Blender 4.5.0 and 5.3.0, including packaging, headless drag, UV, filters, interaction and virtual-display toolbar tests.
- Dense-scene regression covers 2,060,820 vertices. Interactive performance on user hardware may differ.

## 1.0.19 — Drag handling and cancellation
- Start toolbar grabs at Blender's drag threshold using the original press point. Defer external target scans until needed.
- Pass blocked toolbar drags through. Translate location channels in parent space to preserve rotation and signed scale on cancel.
- Refresh Edit Mode triangulation on confirm and cancel. Ignore repeated axis key events.
- Preserve viewport gizmo preferences. Keep Timings session-only and flag unsupported transform options in the header.
- Retain the 64 px default and existing scene-specific tool options.

## 1.0.18 — Target filters and UV snapping controls
- Respect Only Selectable for external targets and Blender's three mesh Edit Mode target filters.
- Expose independent UV Edges and UV Midpoints target switches, off by default. Source grabbing is unchanged.
- Test multi-object eligibility, selection preservation, cancellation and Ctrl inversion using simulated events in Blender 4.5 and 5.3.

## 1.0.17 — UV Direct Grab fix
- Keep the edit BMesh alive from picking a UV face through island traversal and movement.
- Test repeated Object/Edit Mode switches with UV selection sync on and off.
- Include the version and Direct Grab state in the optional press timing output.

## 1.0.16 — Direct Grab and UV performance
- Default the shared pick radius to 64 pixels and retain explicit scene overrides.
- Add optional Direct Grab for Object Mode and UV islands in Edit Mode. Keep the 3D Edit Mode tool selection-based.
- Batch UV projection and candidate filtering. Preserve per-corner offsets and cancellation.
- Add automated UV radius, edge, midpoint, movement, restoration and direct-grab tests.

## 1.0.15 — Close-up dragging and large scenes
- Reuse projected dense targets while dragging across them. Search nearby blocks for vertices, midpoints and edges.
- Build a short list around the pointer and defer external targets while the magnet is off. Ctrl still enables snapping mid-drag.
- In Edit Mode, query other meshes on demand. UV movement is unchanged.
- Track dense reads, active dense targets and pointer coordinates with Timings.
- Add close-up traversal, overlap and multi-object checks on Blender 4.5 and 5.3.

## 1.0.14 — Grab latency
- Index Object Mode targets as the pointer approaches them. Dense meshes use a local search window for vertex and edge snapping.
- Use evaluated mesh ray casts for Object Mode face targets and skip unnecessary Edit Mode edge scans.
- Enable Timings in tool settings to print grab preparation, target lookup and movement costs to the system console.
- First contact with dense targets can still pause. Headless checks cover Blender 4.5.0 and 5.3.0 and exclude viewport redraw time.

## 1.0.13 — Public release preparation
- Converted to extension-only metadata; removed legacy `bl_info`.
- Added public documentation, license identification, and reproducible toolbar icon source to the repository.
- Retains the 1.0.12 movement, snapping, gizmo and performance implementation.

## 1.0.3 changes
- Native 3D/UV snap switches and target modes replace the independent target selector.
- Absolute floor grid snapping, relative increment snapping, UV grid/pixel spacing derived from UV editor settings. Dynamic grid spacing is estimated from view scale.
- Edge midpoint snapping in 3D and UVs, with priority over ordinary edges near their centers.
- Distinct toolbar icon and native move gizmo bindings.
- UV selection handling for legacy and newer BMesh APIs, UV motion uses direct View2D coordinates, UV data update and redraw.
- Face projection and face center targets in 3D, where enabled and supported.
- Keeps the callback naming fix from 1.0.2.

## 1.0.4
Grab selected edges at any point, with priority for nearby vertices and edge midpoints. Native Move gizmo remains separate from geometry dragging. In 3D, enable Move Gizmo in the tool header if hidden, and enable viewport gizmos. UV uses the native 2D translate widget.

## 1.0.5
Restores left mouse PRESS activation in all three modes; uses the current mouse position instead of previous press fields. Uses a new tool label to avoid stale v1.0.4 keymaps. Bundles an original native-style VCO geometry toolbar icon. Enables the native translation gizmo flag in currently open 3D viewports on registration (this is a viewport display setting, not a global keymap change); toggle it from the tool header if desired. Newly opened viewports may require enabling Move Gizmo. Gizmo hit handling is native and depends on Blender gizmo visibility and keymap preferences. No permanent timers or handlers. Interactive tests still required.

## 1.0.6
Replaces the toolbar icon with a wireframe cube, edge grab handle, dashed guide and crosshair target. No interaction or snapping logic changes.

## 1.0.7
Refines the toolbar icon: complete cube silhouette with an open lower-right edge, square vertex handle, four dash guide and separated crosshair. No movement or snapping logic changes.


## 1.0.8
Slightly enlarges and recenters the toolbar icon so it aligns better with Blender's icon column. Tool behavior is unchanged.


## 1.0.9 — Dense geometry performance
- Build only enabled target types, and skip external target meshes for grid-only snapping.
- Restrict source index to the mouse neighborhood and discard it after grabbing.
- Deduplicate coincident UV target/source points and shared UV edges.
- Reuse per-face UV projections and remove temporary vectors from nearest-hit distance calculations.
- UV-only updates no longer recalculate mesh loop triangles.
- Dense drags coalesce frequent motion events to at most 60 updates/sec (no timers); modifier changes, axis changes and final confirmation bypass the rate limit.
- Raise the safety limit to 1 million relevant vertices or UV corners; large geometry may still be slow depending on selection and enabled modes.
- Same toolbar icon, gizmo, snap settings, source picking and origin-preserving movement.


## 1.0.10
Removes the global 1,000,000 vertex/UV-corner rejection. Compact chunked exact vertex queries, bulk Object Mode coordinate projection and source/target filtering, less Edit Mode staging, adaptive dense drag pacing, and release of temporary indexes. Uses Blender-bundled NumPy. Very dense edge/face indexes and selected edit/UV updates can still be slow and consume RAM; no guarantee of unlimited mesh size. No interactive Blender testing performed.


## 1.0.11 — Large mesh optimization
- Batch exact edge and midpoint queries using compact NumPy blocks with screen-space bounds, replacing per-edge Python hash entries. Bulk object edge indexing.
- Object Mode: skip source edge indexing when a close vertex wins; defer unrelated targets until a valid grab is found. Combine object and projection matrices and only transform needed vertices to world space for vertex-only queries.
- Read native snap_elements_base where available; retain fallback. Keep icon, keymaps, UV selection and gizmo unchanged.
- No fixed geometry count rejection. Dense BMesh/UV coordinate updates, face trees, and edge targets still have CPU/RAM costs. Equidistant edge ties may select a different equally close edge.
- Tested isolated point and edge math, including 1.1 million points; not tested interactively in Blender.


## 1.0.12
- More forgiving grab-source selection in Object Mode, Edit Mode and UV Editor. With the default 22 px pick radius, vertices take priority within 15.4 px and midpoints within 10.56 px; other edges use the full pick radius. These zones scale with Pick Radius.
- Object Mode Face Grab (enabled by default): if no geometry point or edge wins, click-drag a visible selected mesh face from the actual surface hit location. Uses Blender's evaluated scene ray cast, without a separate face source index. Toggle Face Grab in the tool header. Source picking is independent of the native target snap modes.
- Header shows the grabbed source type and current target type. Native gizmo, origins, icon and high-poly indexing are unchanged. Existing Floor Grid option still controls ground projection. Face grabbing is not added to Edit Mode or UV. Dense geometry can still favor nearby vertex/edge sources.
- Static and isolated source-priority tests only; interactive Blender testing required.
