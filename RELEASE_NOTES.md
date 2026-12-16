# Vertex Grab Snap 1.0.21 — Stable Large Scene Performance Update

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
