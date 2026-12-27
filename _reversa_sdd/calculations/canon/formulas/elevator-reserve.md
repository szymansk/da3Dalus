---
canon: elevator-reserve
entry: formula
kind: law
tool: APP
shape: law
status: approved
output: elevator-reserve-touchdown, elevator-reserve-touchdown-measured
source_status: SOURCED
dimensional_check: BALANCES
tags:
  - canon/formula
  - source/sourced
  - dim/balances
  - shape/law
  - kind/law
  - status/approved
tex: r_{e,TD} = 1 - \frac{\delta_{e,trim,TD}}{\delta_{e,up}}
inputs:
  delta_e_trim: null
  delta_e_up: elevator-deflection-up
outputs: {r_e: null}
applications:
  - id: touchdown
    bind: {delta_e_trim: elevator-deflection-trim-touchdown}
    produce: {r_e: elevator-reserve-touchdown}
    given: [elevator-deflection-up]
    when: has_elevator
  - id: touchdown_measured
    bind: {delta_e_trim: elevator-deflection-trim-touchdown-measured}
    produce: {r_e: elevator-reserve-touchdown-measured}
    given: [elevator-deflection-up]
    when: has_elevator
preconditions:
  - {id: deflection_up_not_zero, parameter: delta_e_up, on_violation: error}
---

# Elevator reserve at touchdown

**Canonical form**

```
r_e,TD = 1 - delta_e,trim,TD / delta_e,up
```

**Produces** [[elevator-reserve-touchdown]] · [[elevator-reserve-touchdown-measured]]  ·  **from** [[elevator-deflection-trim-touchdown]] · [[elevator-deflection-trim-touchdown-measured]] · [[elevator-deflection-up]]

**Decision (maintainer, 2026-12-27, gh-1619):** "Trimmbarkeit und Höhenruderreserve in den Kanon aufnehmen"; formula B of the approval page, approved with formula A ([[elevator-trim]]). Both centres of gravity are computed: one application at the design CG, one at the measured CG where it is given.

**Kind: a law — a definition.** The part of the given nose-up deflection that is left when the aircraft is trimmed at the touchdown speed in the landing configuration. Both angles carry the canon sign (trailing edge up negative), so their ratio is the share used, positive for a nose-up trim. `r = 1`: nothing used; `r = 0`: the whole given deflection is needed; `r < 0`: the trim needs more than was given; **`r > 1`: the trim is nose-down** (the trimmed deflection is trailing edge down). No verdict is attached (A10); a band on the reserve belongs to the evaluation, per mission.

**Only when the caller gives [[elevator-deflection-up]].** The available deflection is the existing design input in degrees; the stops of the geometry are never read (maintainer, 2026-10-14). Without it the reserve is `not_applicable` (`not_given`) and the trimmed deflection in degrees still stands. The measured application exists only where [[centre-of-gravity-measured]] is given, because its trim angle does.

**Precondition.** `delta_e,up` is not zero (`deflection_up_not_zero`, an error): the relation divides by it, and a deflection of zero is no available deflection.

**Dimensional check.** 🟢 balances — deg / deg = 1.

**Source.** 🟢 A definition, adopted on the maintainer's authority (2026-12-27, gh-1619). Sadraey has no such ratio: he compares the required `δ_E` with `δ_E,max` (§12.5.4). It is the counterpart of the simulation agent's `flare_elevator_reserve` (one minus the share of the full deflection used in the trim at 1.1·V_S): `δ_e,trim / δ_e,up` corresponds to its `trim_elevator_share`.

**Validity in the RC/UAV regime (ADR 0028).** Regime-independent: a ratio of two angles. Its value inherits every limitation of [[elevator-trim]] (AVL, inviscid and linear, thrust neglected, no stall), which make the real share used larger than the computed one.

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/elevator_reserve.py` | EXACT | 🟢 |  |

No register node is mapped to this entry.

## Approval

- [x] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [x] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [x] **Dimensions** — the check balances
- [x] **Implementations** — all agree, or each deviation is declared and justified
- [x] **Preconditions** — every binding condition holds, or the violation is ticketed
- [x] **Inputs approved** — no formula is approvable before its inputs are

> **Approved — stage 1** (maintainer, 2026-12-27, gh-1619): the elevator reserve as the share
> `1 - δ_trim,touchdown / δ_e,up` with the existing input `elevator-deflection-up`; `r > 1` means the trim
> is nose-down. A definition on the maintainer's authority, comparable to the simulation's
> `flare_elevator_reserve`.
