---
canon: elevator-deflection-trim-touchdown
kind: quantity
symbol: delta_e,trim,TD
unit: deg
role: derived
tags:
  - canon/quantity
  - discipline/longitudinal
  - stage/stability-structure
  - role/derived
type: scalar
figure: elevator-trim
---

# Elevator deflection that trims level flight at touchdown · `delta_e,trim,TD`

The symmetric deflection of the pitch control (every surface acting as elevator: `elevator`, `elevon`, `ruddervator`, `stabilator`) that makes the pitching moment about the centre of gravity zero in steady level flight at the touchdown speed [[touchdown-speed]] in the landing configuration ([[airplane-landing]], flaps held at their landing deflection), with the design centre of gravity [[centre-of-gravity-design]] (one value per neutral-point world). Sign as `deflection_deg` of the device and as [[elevator-deflection-up]]: trailing edge down positive on both halves, so a nose-up trim is negative. Thrust is not in the balance, the method is inviscid and linear in the deflection, and no stall is modelled: declared as notices on every result.

**Unit.** `deg`

**Produced by.** [[elevator-trim]]

**Used by.** [[elevator-reserve]]

**Interval.** An interval over the neutral-point worlds: the design CG, the moment reference, differs per world. One trim method (AVL), not validated.
