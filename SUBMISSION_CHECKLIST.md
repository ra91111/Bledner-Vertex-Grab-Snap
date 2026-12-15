# Submission and QA checklist

## Completed static checks
- Extension manifest is at the ZIP root, matches release version and specifies GPL-3.0-or-later, Blender 4.5.0 minimum and valid 3D View/UV tags.
- Legacy bl_info removed; source Python is readable and carries SPDX identification.
- Full GPL license included; icon source and regeneration script included in repository.
- No external extension or separately installed package dependency; uses Blender-bundled NumPy.
- No network, subprocess, permanent timer or load handler found in source. Modal draw handler is removed on cleanup.
- Python AST parse, TOML parse, VCO size and ZIP integrity checked; icon regeneration must be byte-identical.

## Before publishing
- Confirm copyright attribution and the license for all assets. This package was prepared from the existing 1.0.12 source, not a full independent provenance or legal audit.
- Run Blender's official command-line extension validator on the installable ZIP in each relevant installed version: `blender --command extension validate vertex_grab_snap-1.0.13.zip`. Blender executable was unavailable during packaging.
- Test clean installation, enabling, disabling, reinstalling and restarting Blender 4.5 LTS, 5.2 LTS and 5.3 (and any other version you advertise).
- Test vertex/edge/midpoint grabs, selected face grabs in Object Mode, selected mesh elements and UV islands, UV sync on/off, native gizmo handles and center circle, Ctrl, world axes, absolute grid/increment, midpoint, Esc and undo.
- Test parent/child selections, hidden geometry, dense meshes and UVs, no selection, switching workspaces and closing Blender after a drag.
- Review the known registration side effect: enables Move Gizmo display in currently open 3D viewports; this is documented and existing behavior was retained.
- Capture current-version screenshots or a short GIF showing actual operation; do not present old screenshots as verified release behavior.
- Create GitHub repository, upload contents of the source archive, create release v1.0.13, attach the installable ZIP and paste RELEASE_NOTES.md.
- Add actual GitHub link to listing and optionally manifest before final upload. Do not invent a URL.
- Upload the installable ZIP to Blender Extensions and paste BLENDER_LISTING.md description. Use the supplied icon if appropriate; submit for review.

Official references:
- https://extensions.blender.org/terms-of-service/
- https://docs.blender.org/manual/en/latest/advanced/extensions/addons.html
- https://docs.blender.org/manual/en/latest/advanced/extensions/getting_started.html
- https://docs.blender.org/manual/en/latest/advanced/extensions/tags.html

Approval is not guaranteed. Live testing and final review remain outstanding.
