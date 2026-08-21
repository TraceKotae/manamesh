Seeded-red fixture for tools/estate-graph.py (the reflint-fixture idiom): the gate
runs the deriver with `--root ci/estate-graph-fixture` and requires FAILURE — if the
seeded problems ever pass, the gate has lost its teeth. Seeds: a dangling slug
(alpha -> ghost), a bare mesh edge with no grant (alpha -> beta), a grant with no
declared edge (gamma -> beta, netbird/), a stale generated block (beta), a bare
consumes outside a front door (note.md), and a service folder with no README (delta).
