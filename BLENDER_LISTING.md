# Blender Extensions listing

Name: Vertex Grab Snap
Tagline: Grab and snap objects, mesh elements and UVs from exact points
Version: 1.0.13
Minimum Blender version: 4.5.0
Tags: 3D View, UV
License: GPL-3.0-or-later
Maintainer: Peter Gatchev
Website: Add your actual GitHub repository URL after creating it.
Permissions: No special permissions requested.

## Description (paste into the listing)

**Grab anywhere. Snap precisely.**

Vertex Grab Snap brings point-based movement to Blender. Grab a selected vertex, any point along an edge, an exact edge midpoint or a visible object face, and move the selection from that reference instead of its origin.

- Works in Object Mode, mesh Edit Mode and the UV Editor.
- Face grabbing in Object Mode.
- Supports Blender's magnet and common snap targets, including vertices, edges, midpoints and absolute grids.
- Retains the regular Move gizmo for conventional pivot movement.
- Keeps object origins intact.
- Optimized for dense meshes and UV islands using compact geometry indexes.
- Dedicated toolbar icon; no additional shortcut or external add-on required.

Select your geometry, activate Grab & Snap in the toolbar, and drag from the desired point. Enable snapping in Blender's normal snap menu. Hold Ctrl to temporarily invert snapping; Esc cancels the drag.

The custom drag supports common snap modes rather than every Blender transform option. Face grabbing is Object Mode only. Floor Grid is enabled by default and can project onto Z=0 in perspective.

Minimum Blender 4.5. Development target through 5.3; full interactive compatibility testing is pending. Runs locally, with no telemetry or network access. AI-assisted development. GPL-3.0-or-later.

## GitHub repository description

Point-based grab and snap tool for Blender's Object Mode, Edit Mode and UV Editor.

Suggested repository name: `Vertex-Grab-Snap`
Suggested topics: `blender`, `blender-addon`, `blender-extension`, `snapping`, `modeling`, `uv-editor`
Suggested release tag: `v1.0.13`
