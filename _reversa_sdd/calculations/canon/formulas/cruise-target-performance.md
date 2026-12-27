---
canon: cruise-target-performance
entry: formula
kind: procedure
tool: OPT
shape: law
status: draft
output: endurance-at-cruise-target, range-at-cruise-target
source_status: PARTIAL
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/partial
  - dim/procedural
  - shape/law
  - kind/procedure
  - status/draft
inputs:
  airplane: airplane
  m: aircraft-mass
  g: gravity
  rho: air-density
  mu: dynamic-viscosity
  a: speed-of-sound
  e_bat: battery-capacity
  v_cruise_target: cruise-speed-target
  components: components
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  u_bat: battery-voltage
  u_cell: cell-voltage-nominal
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
  eta_mot: motor-efficiency
outputs: {t_cruise: endurance-at-cruise-target, r_cruise: range-at-cruise-target}
applications:
  - id: at_cruise_speed_target
    given: [cruise-speed-target]
embeds: [motor-propeller-part-load]
variables: [flight-speed]
optional: [r_m, i_0, p_mot_max, eta_mot, u_bat, u_cell, e_bat]
---

# Endurance and range at the mission's cruise speed

**Canonical form**

```
P_bat := battery-power of motor-propeller-part-load at V_cruise,target   (thrust = drag, level flight)
t_cruise = 3600 * E_bat / P_bat
R_cruise = V_cruise,target * t_cruise
```

**Produces** [[endurance-at-cruise-target]] · [[range-at-cruise-target]]  ·  **from** [[airplane]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]] · [[battery-capacity]] · [[cruise-speed-target]] · [[components]] · [[motor-voltage-constant]] · [[motor-no-load-current]] · [[motor-circuit-resistance]] · [[battery-voltage]] · [[cell-voltage-nominal]] · [[motor-max-power]] · [[propeller-diameter]] · [[motor-efficiency]]

**Kind: a procedure — the part-load chain at a named speed.** At the target speed the battery power
comes from [[motor-propeller-part-load]] (level-flight `α` from `L = m·g`, drag from the solver — ADR 0026
— thrust = drag, motor model, propeller table). Endurance `t = 3600·E_bat/P_bat`; range `R = V·t`. Both
factors of the range come from the **same** speed — the precondition §3.5 named. **No assumed
drive-train efficiency** (maintainer, 2026-10-25, #1235): the former `propulsive-efficiency` is deleted
(ADR 0021).

**Declared simplifications.** The battery is taken as its full rated energy, no voltage sag, no reserve.
If the thrust required at the target speed exceeds the full-throttle thrust, [[thrust-demand-ratio]] of
the embedded entry is above 1 and the part-load entry warns; the target speed cannot be held.

**Ist ≠ Soll (#1235).** Ist: `app/services/endurance_service.py` uses one constant, η ≈ 0.52 (η_prop 0.65 × η_motor 0.85 × η_ESC 0.94, all assumptions). Soll: the app **must follow** this entry (#1238).

**Measured against a target.** A UAV mission often prescribes its cruise speed (area coverage per
time, wind penetration). This entry answers *how long and how far at that speed* — the UAV purpose
names cruise speed explicitly. Not a pilot's choice as a closure (§3.5): the speed is a mission
requirement, the result is measured against it (A9).

**Source.** 🟡 PARTIAL. The battery-electric form has no textbook source; its pieces are elementary: `t = E_bat/P_bat`, `R = V·t` [no source], with the battery power of [[motor-propeller-part-load]]. Sadraey gives only the fuel-burning Breguet forms for propeller aircraft (§4.2.5.2, Eq. 4.17; §4.2.5.4, Eq. 4.23). Electric propulsion appears in Sadraey only descriptively (§8.3.1). The cruise speed is a mission input, not a closure.

**Validity in the RC/UAV regime (ADR 0028).** The energy balance is regime-independent; drag and propulsive efficiency carry the regime. Model-scale profile drag is Reynolds- and transition-sensitive (Anderson §4.12; Lennon Ch. 1–3). If the target speed lies near the stall, the wing works near `C_L ≈ 1`, where NeuralFoil flags a laminar separation bubble and low confidence at `Re_c ≈ 8·10⁴` (Sharpe 2024 §7.2.4). The drive-train side is as valid as [[motor-propeller-part-load]]: small-propeller efficiency spans 0.28–0.65 across designs and falls below a blade Re of about 10⁵ (Brandt & Selig 2011 §IV), which the propeller table carries instead of one constant. Usable battery fraction, voltage sag and reserve are not modelled [no source]. Mach is no concern (Anderson §1.10.3).

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/cruise_target_performance.py` | DEVIATES | 🟢 | `P_bat(V_cruise,target)` from the embedded relation of [[motor-propeller-part-load]] (one level-flight solve at the target speed, then the drive-train balance), `t_cruise = 3600 E_bat / P_bat`, `R_cruise = V_cruise,target t_cruise`. **Both routes:** both routes of the drive train, selected by the published motor data (gh-1575, `propulsion.drive_of`): route B where `R_m` is published (an absent `I_0` there is still `missing_input` naming `components.motor.io_no_load_a`; its default `I_0 = 0` is slice 2 of #1575), route A otherwise, with the published `max_power_w` as the limit and the published `efficiency_pct` or, absent, the default 0.75 of `defaults.yaml` (#1290), taken by route A alone and declared with the `notice` `catalogue_default_used`; without `R_m` and without `max_power_w` the result is `missing_input` naming both (`input_path` `components.motor.max_power_w`); on route A the battery power is the shaft power over `eta_mot`. The energy is the rated pack energy `E_bat` (nominal cell voltage, no usable fraction, no sag, no reserve), as the entry declares; no factor is applied. `outside_propeller_table` of the part-load search at a speed ends the evaluation of that speed (a target speed at which the table holds no balance is the declared failure of the part-load chain). Warnings forwarded: the caveats of the level-flight solve, the route `notice` (extended with the rated-energy statement: `detail.energy_basis = rated`, `detail.e_bat_wh`), and for `r_T > 1` the `warning` `postcondition_violated` (`demand_within_full_throttle`): the speed cannot be held, the values describe a demand the drive train cannot meet. Cost: one part-load evaluation, 0.9 s for the whole request on the Avistar Elite (measured gh-1415); class `seconds` |

No register node is mapped to this entry.

## Approval

- [ ] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [ ] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [ ] **Relation and method** — which equation it solves, and by which named method
- [ ] **Assumptions** — the conditions the method requires (bracketing, continuity, range)
- [ ] **Convergence** — the criterion, and what is returned and declared on failure
- [ ] **Dimensions** — the check balances
- [ ] **Implementations** — all agree, or each deviation is declared and justified
- [ ] **Preconditions** — every binding condition holds, or the violation is ticketed
- [ ] **Inputs approved** — no formula is approvable before its inputs are

> While `status: draft` this entry **cites nothing and decides nothing**.
