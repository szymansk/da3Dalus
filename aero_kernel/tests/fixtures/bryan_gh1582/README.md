# BRYAN document of gh-1582 (test input, not a fleet copy)

The BRYAN export of step 3 of the end-to-end slice by the digitising team, private repository
`szymansk/da3Dalus-plugins`, branch `claude/plan-models-1798124011`, commit `8b1a173`, copied
unchanged:

| file | SHA-256 |
|---|---|
| `8b1a173.flugzeug.json` | `7d2d9bc12427c70c67d3dd0fb5aebf2985bba6822b7d901d5d2bf2c81033663a` |
| `bryan_profil.dat` | `75fc1827fb3059c6525464032b3a9c95f48c1205ef513750fd34532ebb69eb62` |
| `bryan_platte.dat` | `d221c31868aa05d295488b2286f66352406fe6b8649084bc98fb8737bd414595` |

The aileron of the main wing runs over four segments. At three of the ribs two segments share,
the end hinge of the inner segment and the start hinge of the outer one differ: 0.7628 / 0.7623
at y = 0.12699 m (a jump in hinge x of 68.5 µm), 0.7581 / 0.7582 at y = 0.184926 m (12.7 µm),
0.7654 / 0.7677 at y = 0.208903 m (278.7 µm). The roll mesh refuses the first one
(`hinge_line_discontinuous`, rule `hinge-line-continuity`, join tolerance 1e-8 m), and the refusal
states the jump and the tolerance (gh-1582, `test_hinge_line_jump_refusal.py`).

The test resolves the airfoil paths by file name into inline coordinates, as for the reference
fleet, and leaves out the document's `design_requirements`, `structure_mass` and `installations`:
they are fields of the app's import (format versions 5 and 7), not of the kernel's
`AirplaneGeometry`, and no roll-rate formula reads them. The fleet's BRYAN copy is a separate
document (`aero_kernel/reference/bryan/`).
