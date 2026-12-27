---
canon: static-thrust-to-weight
entry: formula
kind: law
tool: APP
shape: law
status: draft
output: static-thrust-to-weight
source_status: SOURCED
dimensional_check: BALANCES
tags:
  - canon/formula
  - source/sourced
  - dim/balances
  - shape/law
  - kind/law
  - status/draft
tex: \frac{T_0}{W} = \frac{T(V = 0)}{W}
inputs:
  w: weight
  components: components
  rho: air-density
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  u_bat: battery-voltage
  u_cell: cell-voltage-nominal
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
  eta_mot: motor-efficiency
outputs: {t0_w: static-thrust-to-weight}
embeds: [motor-propeller-equilibrium, advance-ratio-from-speed, propeller-table-lookup, thrust-at-airspeed-from-coefficient]
variables: [flight-speed]
optional: [r_m, i_0, p_mot_max, eta_mot, u_bat, u_cell]
---

# Static thrust-to-weight ratio

**Canonical form**

```
T_0/W = T / W
```

**Produces** [[static-thrust-to-weight]]  ·  **from** [[weight]] · [[components]] · [[air-density]] · [[motor-voltage-constant]] · [[motor-no-load-current]] · [[motor-circuit-resistance]] · [[battery-voltage]] · [[cell-voltage-nominal]] · [[motor-max-power]] · [[propeller-diameter]] · [[motor-efficiency]]

**Kind: a law.** `T` is the static thrust, evaluated inside this entry at `V = 0`: it embeds the
motor-propeller balance and the APC propeller table (`embeds:`) and reads no thrust value — the
computed static thrust over the weight. A common RC figure: above 1 the model can climb
vertically and hang on the propeller (BRYAN, route A power-limited: 2.0).

**Replaces** (2026-10-02, maintainer) `thrust-to-weight` with `T_mean = f_T · T_static`:
a blanket factor without source on a nameplate thrust that names neither voltage nor
propeller (`mean-thrust-derate`, `mean-thrust`, `static-thrust` deleted). §3.9 had already
stated *"we need no factor for this"*.

**Not the matching-chart ordinate.** For propeller aircraft Sadraey (§4.3.3.2, §4.3.5.2) and RC
practice size on power loading `W/P`, not `T/W` — that belongs to the design direction (O12).

**Source.** 🟢 Definitional (Scholz §5.2 `T_TO/(m·g)`; Sadraey Eq. 4.47).

**Validity in the RC/UAV regime (ADR 0028).** The ratio is exact; what it is worth depends on the static thrust, read from the `J = 0` row of the propeller table at the balanced rpm. Static coefficients differ from those in advancing flight, and the blade Reynolds number is lowest there (Brandt & Selig 2011 §II.B, §III); at Re₀.₇₅ ≈ 15–100 k `C_T` changes with rpm (Deters, Ananda & Selig 2014 §V.A–B). Static thrust is the relevant number for hand launch and for hanging on the propeller. On route A it inherits the free-run-rpm overestimate (loaded brushless motors run at about 85 % of no-load rpm, Roxxy Motoren-Fibel Ch. 1 pp. 9–10) unless the power limit binds. For propeller aircraft Sadraey sizes on `W/P`, not `T/W` (§4.3.5.2, Eq. 4.89), as the entry says.

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/static_thrust_to_weight.py` | DEVIATES | 🟢 | `T_0 / W` with `T_0` from the four embedded relations at `V = 0`, obtained through `ctx.embedded` (the first embedder; the engine hands out the registered relations of the canon's `embeds`). **Deviation:** as `motor-propeller-equilibrium` (both routes of the drive train, selected by the published motor data (gh-1575, `propulsion.drive_of`): route B where `R_m` is published (an absent `I_0` there is still `missing_input` naming `components.motor.io_no_load_a`; its default `I_0 = 0` is slice 2 of #1575), route A otherwise, with the published `max_power_w` as the limit and the published `efficiency_pct` or, absent, the default 0.75 of `defaults.yaml` (#1290), taken by route A alone and declared with the `notice` `catalogue_default_used`; without `R_m` and without `max_power_w` the result is `missing_input` naming both (`input_path` `components.motor.max_power_w`); the table-range failures propagate); the route notice of the equilibrium is declared on this quantity as well. The weight is positive by the canon (`aircraft-mass` and `gravity` are `positive: true`) |

No register node is mapped to this entry.

## Approval

- [ ] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [ ] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [ ] **Dimensions** — the check balances
- [ ] **Implementations** — all agree, or each deviation is declared and justified
- [ ] **Preconditions** — every binding condition holds, or the violation is ticketed
- [ ] **Inputs approved** — no formula is approvable before its inputs are

> While `status: draft` this entry **cites nothing and decides nothing**.
