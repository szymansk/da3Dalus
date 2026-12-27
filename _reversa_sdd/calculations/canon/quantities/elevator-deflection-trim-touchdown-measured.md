---
canon: elevator-deflection-trim-touchdown-measured
kind: quantity
symbol: delta_e,trim,TD,meas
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

# Elevator deflection that trims level flight at touchdown, measured CG · `delta_e,trim,TD,meas`

The symmetric deflection of the pitch control (every surface acting as elevator: `elevator`, `elevon`, `ruddervator`, `stabilator`) that makes the pitching moment about the centre of gravity zero in steady level flight at the touchdown speed [[touchdown-speed]] in the landing configuration ([[airplane-landing]], flaps held at their landing deflection), with the measured centre of gravity [[centre-of-gravity-measured]] — exists only when it is given. Sign as `deflection_deg` of the device and as [[elevator-deflection-up]]: trailing edge down positive on both halves, so a nose-up trim is negative. Thrust is not in the balance, the method is inviscid and linear in the deflection, and no stall is modelled: declared as notices on every result.

**Unit.** `deg`

**Produced by.** [[elevator-trim]]

**Used by.** [[elevator-reserve]]

**Autorität.** AVL, nicht validiert (gh-1619, 27.12.2026).
