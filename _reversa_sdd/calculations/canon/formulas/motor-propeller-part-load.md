---
canon: motor-propeller-part-load
entry: formula
kind: procedure
tool: OPT
shape: law
status: draft
output: propeller-speed-part-load, battery-current, battery-power, thrust-demand-ratio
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
  components: components
  v: flight-speed
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  u_bat: battery-voltage
  u_cell: cell-voltage-nominal
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
  eta_mot: motor-efficiency
outputs:
  n_pl: propeller-speed-part-load
  i_bat: battery-current
  p_bat: battery-power
  r_t: thrust-demand-ratio
embeds: [motor-propeller-equilibrium, advance-ratio-from-speed, propeller-table-lookup, thrust-at-airspeed-from-coefficient]
variables: [flight-speed]
optional: [r_m, i_0, p_mot_max, eta_mot, u_bat, u_cell]
postconditions:
  - {id: demand_within_full_throttle, parameter: r_t, on_violation: warning}
---

# Battery power and current in level flight, from the part-load drive train

**Canonical form**

```
solve for alpha at V:    L(V, alpha) = m * g                  D := D(V, alpha)
propeller at part load:  C_T(J) * rho * n_pl^2 * D_prop^4 = D,        J = V / (n_pl * D_prop)
shaft torque:            Q = C_P(J) * rho * n_pl^2 * D_prop^5 / (2*pi)
route B (R_m known):     I = I_0 + Q * K_v'                   (I_0 = 0 when absent)
                         K_v' = 2*pi * K_v / 60               (K_v in rpm/V -> K_v' in rad/(V*s))
                         U_m = I * R_m + 2*pi*n_pl / K_v'     P_bat = U_m * I
route A (R_m absent):    P_bat = 2*pi * n_pl * Q / eta_mot
both routes:             I_bat = P_bat / U_bat
demand against supply:   r_T = D / T_full(V)                  T_full = C_T(J) * rho * n_prop^2 * D_prop^4 at the full-throttle n_prop of motor-propeller-equilibrium
```

**Produces** [[propeller-speed-part-load]] · [[battery-current]] · [[battery-power]] · [[thrust-demand-ratio]]  ·  **from** [[airplane]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]] · [[components]] · [[flight-speed]] · [[motor-voltage-constant]] · [[motor-no-load-current]] · [[motor-circuit-resistance]] · [[battery-voltage]] · [[cell-voltage-nominal]] · [[motor-max-power]] · [[propeller-diameter]] · [[motor-efficiency]]

**Kind: a procedure with two routes, selected by data.** Flight time and range need the **battery power** at the speed flown, and in level flight the propeller does not run at full throttle: it turns where its thrust equals the drag. This entry solves that balance — the part-load counterpart of [[motor-propeller-equilibrium]], which answers only for full throttle (maintainer, 2026-10-25, #1235; "Weg 2"). It replaces the quotient 'aerodynamic power over one assumed total efficiency' (`propulsive-efficiency`, deleted, ADR 0021).

**Why a separate entry, not a second application of the equilibrium.** An application binds the same relation differently and every application binds every input. The part-load adds a condition (thrust = drag), an aerodynamic input (the drag at `V`) and four new outputs, and the nine entries that embed the equilibrium would all have to name an application and carry the new inputs. The two entries share the motor model, the propeller table and the routes; this one embeds the equilibrium for the full-throttle `n_prop`, from which [[thrust-at-airspeed-from-coefficient]] gives `T_full(V)`. Every output is a distinct quantity (ADR 0022).

**Route B — where the manufacturer publishes `R_m`.** The thrust balance fixes the propeller speed `n_pl` from the propeller table alone; the table's `C_P` gives the torque the motor must supply; Drela's model then gives the current (with `K_v' = 2π·K_v/60`, the speed constant in rad/s per volt; [[motor-voltage-constant]] holds `K_v` in rpm/V), the terminal voltage (below the pack voltage by the throttle) and the electrical power. `R_m` is the manufacturer's **winding** resistance only (`rm_ohm`; `Q-PT-6`, updated 2026-10-25): the ESC's and the cable's resistive loss are not in `U_m·I`, nor is its switching loss, so the voltage loss is slightly under-estimated (maintainer, 2026-10-25, #1251: "wie es im Modellbau üblich ist; das ist an allen Ecken keine genaue Wissenschaft, es geht um eine grobe Aussage zum bestehenden Design."); the notice of route B says so. `I_0` absent → `I_0 = 0` (BR-PT15), declared. The terminal power of an ideal chopper equals the battery power, so `I_bat = P_bat/U_bat`.

**Route A — otherwise.** Propeller shaft power from the APC table, divided by the motor efficiency [[motor-efficiency]]: the catalogue's `efficiency_pct` (read by [[airplane-components]]) where the manufacturer publishes it, else the sourced default of [[motor-efficiency]], declared with a `notice` (ADR 0020, maintainer 2026-10-25). Route A is a **declared method limitation** and a `notice` names it (`Q-PT-6`). Nothing is measured; only published values are used (#1149). The efficiency is one number for the whole load range, and the ESC's loss is not in it — both declared. The default 0.75 is the lower end of the 75–85 % peak-efficiency band of hobby brushless motors — 🟢 band: Roxxy Motoren-Fibel, Ch. 3, pp. 28–29; 🟡 the choice of the lower end, a maintainer decision (2026-10-15, E1) made for full-throttle use in [[motor-propeller-equilibrium]] and taken over here unchanged; the source's basis — the efficiency applied at `P_mot,max`, above the peak-efficiency point — does **not hold at part load**, and no source says what the efficiency is at the part load of cruise; at the lighter loads of cruise a motor usually runs closer to its peak, so route A tends to **over-state** the battery power there.

**Demand against supply — a value, not a verdict (A10).** `r_T = D/T_full(V)` is the drag over the thrust the same motor and propeller give at full throttle at this speed. `r_T > 1`: the speed cannot be held in level flight; the other three outputs then describe a demand the drive train cannot meet and are accompanied by a `warning` (`postcondition_violated`, postcondition `demand_within_full_throttle`). Whether that speed is of interest is the evaluation's business.

**Current against allowed current.** [[battery-current]] is a value next to [[battery-current-allowed]] (from [[airplane-components]]); the canon states both and compares nothing (A10). Burst ratings are not modelled.

**Source.** 🟡 PARTIAL. 🟢 for the motor model (Drela `motor1` §1.1, three-parameter DC model: `v = i·R + Ω/K_v`, `Q_m = (i − i_0)/K_Q`) and for the definitions of the table quantities `C_T`, `C_P` (Brandt & Selig 2011 §II.F); the tables themselves are APC's computed PER3 data, not measurements ([[propeller-table-lookup]]). The assembly — thrust = drag fixes `n_pl`, then the motor model supplies the electrical side — is an elementary balance with no textbook source for the battery-electric case [no source]; Sadraey treats electric propulsion only descriptively (§8.3.1) and gives only the constant-`η_P` forms for propeller aircraft (§4.2.5.2, §4.2.5.4).

**Validity in the RC/UAV regime (ADR 0028).** Part load means a lower propeller speed than the full-throttle point, hence a lower blade Reynolds number: small propellers run at Re₀.₇₅ ≈ 15–100 k (Brandt & Selig 2011 §IV), where `C_T` and `C_P` change with Reynolds number (Deters, Ananda & Selig 2014 §V.A–B), and the table block is chosen by nearest rpm — at cruise rpm the blocks are the sparsest and the coefficients the least certain. *Remark (gh-1411, undated):* a pair of covered points is bracketed only if the stretch between its ends is covered too: the lookup at a grid speed checks that block's advance-ratio range only, so a covered grid speed can have an uncovered interior next to it (the neighbour block's range ends sooner); that case is probed and the coverage edge inserted, the pair across the gap is not bisected. the implementation interpolates linearly in rpm between the two bracketing blocks instead of choosing the nearest; the difference awaits the maintainer; see decisions/propeller-table-lookup-interface-and-range.md (PR gh-1411, awaiting the maintainer). `R_m` rises with winding temperature, so a cold value understates the loss (Drela §1.1.1, §2.1); `I_0` depends on shaft speed and is meaningful only near the rpm it was measured at (Drela §1.1); the model breaks down at very high current. The drag is the solver's (ADR 0026) — AeroBuildup with the bound `ρ`, `μ` and `a`, which builds no atmosphere of its own ([[aerobuildup-evaluation]]) —, transition-sensitive at model Reynolds numbers (Anderson §4.12). Battery voltage sag under load, the usable fraction of the charge and reserve are not modelled [no source]; Mach is no concern (Anderson §1.10.3).

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/motor_propeller_part_load.py` | DEVIATES | 🟢 | **Route B** (gh-1411) and **route A** (gh-1575): the level-flight point at `V` from the kernel's one lift-equals-weight solve (`OptiAdapter.level_flight_point`, built on the machinery of `level_polar`: an alpha sweep plus secant steps bounded by the first lift peak, tolerance and step limit `opt_level_*` in `config.yaml`; `not_converged` as there), the drag there; `n_pl` by bisection of `C_T(J, n) rho n^2 D^4 = D` between neighbouring rpm blocks; `Q`, `I = I_0 + Q K_v'`, `U_m = I R_m + 2 pi n_pl / K_v'`, `P_bat = U_m I`, `I_bat = P_bat / U_bat`; `r_T = D / T_full` with `T_full` from the embedded equilibrium, thrust and lookup relations. **Routes:** both routes of the drive train, selected by the published motor data (gh-1575, `propulsion.drive_of`): route B where `R_m` is published (an absent `I_0` there is still `missing_input` naming `components.motor.io_no_load_a`; its default `I_0 = 0` is slice 2 of #1575), route A otherwise, with the published `max_power_w` as the limit and the published `efficiency_pct` or, absent, the default 0.75 of `defaults.yaml` (#1290), taken by route A alone and declared with the `notice` `catalogue_default_used`; without `R_m` and without `max_power_w` the result is `missing_input` naming both (`input_path` `components.motor.max_power_w`); route A: `P_bat = 2 pi n_pl Q / eta_mot`, `I_bat = P_bat / U_bat`, and `T_full` from the route-A speed of the equilibrium; it declares itself with the `notice` `powertrain_route_power_limit`. If no two neighbouring covered points bracket the thrust = drag crossing the result is `outside_propeller_table` ("no speed found where the table covers the advance ratio", `detail`: covered grid points and coverage edges), never an extrapolation; *remark (gh-1417, undated):* the search no longer stops at a covered/uncovered block pair: between them it locates the coverage edge (the speed at which the advance ratio `J = V/(n D)` enters the table, by bisection on coverage to `powertrain_balance_tolerance`) and brackets between the edge and the covered block, so the holes at 17.0 to 17.75, 22 and 26 to 34 m/s of the Avistar Elite that the earlier limit caused are gone; `outside_propeller_table` now means that the table has no balance; a drive train with `T_full <= 0` makes `r_T` undefined and ends as `no_thrust_at_full_throttle`. The route `notice` `powertrain_route_winding_resistance` is declared (winding resistance only, nominal pack voltage). The postcondition `demand_within_full_throttle` gives the `warning` for `r_T > 1` |

No register node is mapped to this entry (kernel implementation of the part-load chain: #1238).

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
