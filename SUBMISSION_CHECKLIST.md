# Vertex Grab Snap 1.0.22 submission

Upload `vertex_grab_snap-1.0.22.zip` with the manifest, module, icon, README and GPL license at their packaged paths. Use RELEASE_NOTES.md for the update description.

## Reviewer response

Thanks for the feedback. Registration no longer changes any viewport gizmo settings. The Move Gizmo and Show Gizmos buttons change the active viewport only when clicked. A regression test compares every viewport gizmo flag and overlay visibility before registration, after registration and after disabling the extension, with both toggles initially on and off.

## Verification

- Validate the ZIP with Blender's extension validator. Check both jobs on the corresponding GitHub Actions commit.
- Run tests/review.py in an isolated factory-startup Blender process to check gizmo preservation and face picking. The graphical tests use Xvfb on CI only.
- Check normal selection, box selection, Ctrl during drag, snapping, cancel and undo on your own keymap. Try UV sync on and off.
- Confirm listing artwork and attribution before publishing. The repository test scripts are outside the installable extension.

## Listing text

Grab a vertex, edge, midpoint or object face and drag it to a snap target. Use the same toolbar workflow in Object Mode, mesh Edit Mode and the UV Editor. Direct Grab moves the visible object or UV island under the pointer without changing the selection. Choose supported targets in Blender's snapping controls, including vertices and grid points. UV edges and midpoints have separate switches. Use the standard Move gizmo to move from the pivot.

The custom drag uses world axes in 3D and UV axes in the UV Editor. Individual face projection, proportional editing, auto merge and auto keying are not applied by the custom drag. Dense scenes may take longer on first contact. The add-on works offline.
