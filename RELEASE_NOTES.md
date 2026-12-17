# Vertex Grab Snap 1.0.22

- Direct Grab now works from a face interior even when Face Grab is off. Face Grab still controls the selection-based workflow.
- Drag from empty space to box-select in the 3D View or UV Editor.
- Ctrl+click stays available to Blender and custom keymaps. Start dragging first, then hold Ctrl to invert snapping.
- The snap marker scales with the interface. The default pick radius remains 64 px in both editors.
- Linked mesh coordinate reuse is limited to one evaluation pass. The header flags unsupported individual face snapping.
- Tool settings are shared for the session. Enabling or disabling the extension leaves viewport gizmo preferences unchanged.
