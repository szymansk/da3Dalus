---
canon: elevator-reserve-touchdown-measured
kind: quantity
symbol: r_e,TD,meas
unit: 1
role: output
tags:
  - canon/quantity
  - discipline/longitudinal
  - point/approach
  - role/output
type: scalar
figure: elevator-trim
---

# Elevator reserve at touchdown, measured CG · `r_e,TD,meas`

The part of the given nose-up elevator deflection [[elevator-deflection-up]] that is left when the aircraft is trimmed at the touchdown speed in the landing configuration with the measured centre of gravity ([[elevator-deflection-trim-touchdown-measured]]): 1 = nothing used, 0 = the whole given deflection is needed, below 0 = the trim needs more than was given, above 1 = the trim is nose-down. A number, no verdict (A10). Exists only when [[elevator-deflection-up]] is given and the measured centre of gravity is; the stops of the geometry are never read.

**Unit.** `1`

**Produced by.** [[elevator-reserve]]
