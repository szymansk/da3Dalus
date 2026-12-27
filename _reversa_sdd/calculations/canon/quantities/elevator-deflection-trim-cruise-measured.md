---
canon: elevator-deflection-trim-cruise-measured
kind: quantity
symbol: delta_e,trim,cruise,meas
unit: deg
role: output
tags:
  - canon/quantity
  - discipline/longitudinal
  - point/cruise-target
  - role/output
type: scalar
figure: elevator-trim
---

# Elevator deflection that trims level flight at cruise, measured CG · `delta_e,trim,cruise,meas`

The symmetric deflection of the pitch control (every surface acting as elevator: `elevator`, `elevon`, `ruddervator`, `stabilator`) that makes the pitching moment about the centre of gravity zero in steady level flight at the cruise-speed target [[cruise-speed-target]], clean — exists only when that target is given, with the measured centre of gravity [[centre-of-gravity-measured]] — exists only when it is given. Sign as `deflection_deg` of the device and as [[elevator-deflection-up]]: trailing edge down positive on both halves, so a nose-up trim is negative. Thrust is not in the balance, the method is inviscid and linear in the deflection, and no stall is modelled: declared as notices on every result.

**Unit.** `deg`

**Produced by.** [[elevator-trim]]

**Autorität.** AVL, nicht validiert (gh-1619, 27.12.2026).
