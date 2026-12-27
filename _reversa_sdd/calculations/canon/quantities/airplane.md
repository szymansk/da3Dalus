---
canon: airplane
kind: quantity
symbol: airplane
unit: —
role: input
tags:
  - canon/quantity
  - module/construction
  - role/input
type: airplane
data:
  - geometry:$
  - geometry:wings.x_secs.spare_list.section
  - geometry:wings.x_secs.spare_list.material
---

# Airplane · `airplane`

The aircraft geometry as handed to the solver — wings with their sections and airfoils,
fuselage, tail, reference values, and each spar's optional cross-section and material key (format version 3,
gh-1427); **geometry only** (maintainer, 2026-10-17, S15). The fitted
motor, battery and propeller are the separate input [[components]]. Not a number but the model
every solver-backed relation is evaluated on. Listed as an input so that the graph says the truth for invalidation (A1):
a change to the geometry dirties every quantity the solver produces.

**Used by.** [[aerobuildup-evaluation]] · [[aileron-deflection-required]] · [[airplane-configuration]] · [[airplane-geometry]] · [[best-angle-of-climb]] · [[best-rate-of-climb]] · [[cg-envelope]] · [[control-surface-hinge-moments]] · [[cruise-target-performance]] · [[dive-speed]] · [[endurance-and-range]] · [[endurance-and-range-optimum]] · [[horizontal-tail-arm]] · [[horizontal-tail-volume]] · [[lateral-static-stability-md]] · [[lateral-static-stability-mp]] · [[maneuvering-speed]] · [[mass-envelope]] · [[max-level-speed]] · [[max-sustained-turn-rate]] · [[min-sustained-turn-radius]] · [[minimum-drag-speed]] · [[minimum-sink-speed]] · [[motor-propeller-part-load]] · [[neutral-point]] · [[parabolic-polar-fit]] · [[roll-rate-cruise-target]] · [[spanwise-loads]] · [[spar-break-load-factor]] · [[spiral-parameter]] · [[stall-break]] · [[stall-speed]] · [[vertical-tail-arm]] · [[vertical-tail-volume]] · [[zero-lift-angle]] · [[elevator-trim]]
