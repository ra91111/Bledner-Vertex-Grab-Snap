# Vertex Grab Snap 1.0.20

A dedicated point-based Move tool for precision snapping in the 3D View and UV Editor.

## Changes
- Defer mesh access until the drag threshold and optimize dense target lookups.
- Isolate session settings and retain scene-specific tool options.
- Includes the drag cancellation, UV direct grab and target filtering improvements from previous versions.

## Validation
The source commit `800b8f3720566c1ccba9e459d2cca6bd29be622e` passed packaging, headless regression tests and virtual-display toolbar interaction tests in Blender 4.5.0 and 5.3.0. Dense-scene coverage includes 2,060,820 vertices.

[Verified GitHub Actions run](https://github.com/ra91111/Bledner-Vertex-Grab-Snap/actions/runs/49873766978).

Initial dense target lookup can still cause a short pause. Manual testing on different hardware and intermediate Blender versions remains recommended.

Minimum Blender version: 4.5.0. GPL-3.0-or-later.
