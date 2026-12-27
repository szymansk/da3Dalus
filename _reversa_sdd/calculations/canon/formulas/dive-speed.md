---
canon: dive-speed
entry: formula
kind: procedure
tool: OPT
shape: law
status: draft
output: dive-speed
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
  components: components
  m: aircraft-mass
  g: gravity
  rho: air-density
  mu: dynamic-viscosity
  a: speed-of-sound
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  u_bat: battery-voltage
  u_cell: cell-voltage-nominal
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
  eta_mot: motor-efficiency
  v_s: stall-speed
outputs: {v_d: dive-speed}
embeds: [motor-propeller-equilibrium, advance-ratio-from-speed, propeller-table-lookup, thrust-at-airspeed-from-coefficient]
variables: [flight-speed]
optional: [r_m, i_0, p_mot_max, eta_mot, u_bat, u_cell]
preconditions:
  - {id: stall_speed_usable, parameter: v_s, on_violation: error}
---

# Dive speed — terminal speed in a vertical dive

**Canonical form**

```
solve for V, alpha, n_prop:   L(V, alpha) = 0
                             D(V, alpha) = m * g + T(V, n_prop)
                             motor-propeller torque balance at (V, n_prop)
```

**Produces** [[dive-speed]]  ·  **from** [[airplane]] · [[components]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]] · [[motor-voltage-constant]] · [[motor-no-load-current]] · [[motor-circuit-resistance]] · [[battery-voltage]] · [[cell-voltage-nominal]] · [[motor-max-power]] · [[propeller-diameter]] · [[motor-efficiency]] · [[stall-speed]]

**Kind: a procedure — a closure by a prescribed value**, not an extremum: the speed at which a vertical dive stops accelerating. Lift is zero, so drag balances weight plus thrust. It is a property of the aircraft and an **upper bound**, and a model reaches it from ordinary flying height.

**Replaces** `V_D = 1.4 · V_max` (2026-10-01, maintainer). The factor came from FAR 23.335, where 1.40 / 1.50 / 1.55 multiply the design **cruise** speed of a certified aircraft, not `V_max`; neither Scholz/Sadraey nor the RC sources give any factor for models (ADR 0023). With the thrust table the full-throttle and the power-off dive give the same number only if the terminal speed lies beyond the propeller's zero-thrust advance ratio, where the thrust coefficient is clamped at 0; below it the full-throttle thrust adds to the weight and the full-throttle dive is the faster one.

**Remark on the clamp (#1414).** The kernel does not clamp: the propeller table is not extrapolated (decision of #1411), so a dive that leaves the table before its terminal speed is the declared failure `outside_propeller_table` naming the speed at which it left. On the Avistar Elite (APC 13x8E, table to about 42 m/s) the power-off dive speed is 109.8 m/s, Mach 0.32, so the formula has no value for any aircraft measured. Whether the thrust beyond the zero-thrust advance ratio is to be taken as 0 (this sentence) is the maintainer's decision; it would be one rule in `PoweredFlight.thrust` and one notice, and the value would lie above Mach 0.3.

**On the safe side, declared.** The drag of a windmilling or stopped propeller is not modelled (`Q-PT-10`), so the real dive speed is lower. The result says so (ADR 0020).

**Reading confirmed (maintainer, 2026-10-25).** Terminal speed in a vertical dive at full throttle, option (a), the stricter and structurally safer case: a pilot who leaves the throttle open. It is an upper bound: the drag of a windmilling or stopped propeller is not modelled, so the real value is lower, and flutter is not modelled. Status stays draft; approval follows the powertrain chain.

**Source.** 🟡 PARTIAL — physics of the vertical dive; the reading of `V_D` as terminal dive speed is the domain experts' own proposal for unregulated models, adopted by the maintainer on 2026-10-01. Not a textbook definition: Scholz knows `V_D` only from CS-25.

**Validity in the RC/UAV regime (ADR 0028).** The balance itself (zero lift, drag = weight + thrust) is regime-independent physics; the regime enters through the drag. At zero lift the drag is almost all profile drag, which depends on laminar–turbulent transition and so on the chord Reynolds number (Anderson §4.12). AeroBuildup's total drag agrees closely with lifting line on an RC sailplane at `Re_c = 1.55·10⁵` — a cross-method check, not a wind-tunnel one (Sharpe 2024 §5.4). The incompressible solver is exact only while the dive stays below M ≈ 0.3 (Anderson §1.10.3); BRYAN's 31.6 m/s is M ≈ 0.09. Small propellers lose efficiency below a blade Reynolds number of about 10⁵ (Brandt & Selig 2011 §IV), so the thrust table holds only at the Re it belongs to. `V_D` is an aerodynamic speed, not a structural one: the limit high-speed models actually meet is flutter of control surfaces and wings (RC-Network wiki, *Flattern*, *Vollgasfest*), which this entry does not model. No textbook gives a dive-speed definition for models [no source].

**What it is for.** The right-hand edge of the envelope, and the speed of the pull-out case: fully pulled at `V_D` the wing could produce `(V_D / V_S)²` g. BRYAN, power off, no propeller drag: **31.6 m/s** at α = −5.9° — a full pull there could demand about 35 g. This is the power-off value; the confirmed reading is full throttle, which equals it only beyond the zero-thrust advance ratio (above) — no full-throttle number is recorded here. Whether the aircraft survives the pull-out is decided by the pilot below [[maneuvering-speed]], not above it.

**Termination.** A failed solve returns no value (ADR 0020).

**Remark (gh-1419, undated):** the scan of the speed starts at a speed tied to the airplane, not at a fixed 2 m/s: the clean stall speed is read as the input `v_s` <- [[stall-speed]] (application `clean`; the same reading as in [[endurance-and-range-optimum]], one producer, ADR 0022). At a speed far below the stall speed the solver adapter's angle sweep can show no lift peak (very low Reynolds number); that is a failure of the solver, not a stall, and it ended the formula at a speed the aircraft cannot fly. A solver failure from `v_s` upward still ends the formula. The scan starts at `v_s`; the root `D = m g + T` lies above it only if `C_D0 / C_L,max < 1 + T(v_s) / (m g)` (the zero-lift drag at `v_s` is `C_D0 / C_L,max` of the weight). Where the surplus `D - m g - T` is already positive at `v_s` the terminal speed of the dive lies below the clean stall speed, where the scan does not look: the declared failure `no_feasible_speed` says so. The input `v_s` has the precondition `stall_speed_usable` (positive, finite, at most the scan limit).

## Implementations (4)

| node | claimed | verified | deviation |
|---|---|---|---|
| [[fe_dive_factor]] | DEVIATES | 🟢 | Ist: `V_D = 1.4 · V_max` — the factor this entry replaced on 2026-10-01 |
| [[fe_v_dive]] | DEVIATES | 🟢 | Ist: `1.4 · V_max`, with `V_max` a 28 m/s default |
| [[kpi_dive_speed]] | DEVIATES | 🟢 | Ist: `1.4 · V_max` |
| `aero_kernel/formulas/dive_speed.py` | DEVIATES | 🟢 | the root of `D(V, alpha_0) - m g - T_full(V)` (the drag at load factor 0, i.e. at the zero-lift angle), scan and Illinois. **Measured limit:** on the Avistar Elite and every other fleet aircraft tried with its drive train (16 airframes) the dive lies far beyond the advance-ratio range of the propeller table (about 42 m/s against a power-off dive speed of 110 m/s), so the value is the declared failure `outside_propeller_table`; see #1414. **Deviation:** the entry's optimisation is solved by what it reduces to: `alpha` (lift equals `n m g`) and `n_prop` (torque balance) are eliminated by the kernel's two existing solves (`OptiAdapter.level_flight_point` with a load factor, and `full_throttle_thrust`, the composition of the four embedded relations), leaving a one-dimensional search over `V`. The torque balance is a bisection on the propeller table and cannot enter an IPOPT problem, so no IPOPT problem is posed. The numerical settings are `powered_*` in `config.yaml`. Route B only (both routes of the drive train, selected by the published motor data (gh-1575, `propulsion.drive_of`): route B where `R_m` is published (an absent `I_0` there is still `missing_input` naming `components.motor.io_no_load_a`; its default `I_0 = 0` is slice 2 of #1575), route A otherwise, with the published `max_power_w` as the limit and the published `efficiency_pct` or, absent, the default 0.75 of `defaults.yaml` (#1290), taken by route A alone and declared with the `notice` `catalogue_default_used`; without `R_m` and without `max_power_w` the result is `missing_input` naming both (`input_path` `components.motor.max_power_w`); a missing propeller table is `missing_input`); the speed beyond the propeller table is the declared failure `outside_propeller_table` (no extrapolation). Warnings of the iterates are not forwarded, only those of the answer. |

**Implementation note (gh-1414).** Warnings forwarded: those of the answer's zero-lift point and the route notice. The kernel does not extrapolate the propeller table, so the full-throttle dive speed is not available for any airplane whose dive speed lies beyond the table's advance-ratio range.

**Implementation remark on method and assumptions (#1414).** Solved as the root of `D(V, alpha_0) - m g - T(V)` (scan, Illinois). Assumption: the surplus rises through zero once (drag grows with `V^2`, thrust falls). A dive that leaves the propeller table before the root is `outside_propeller_table` naming the speed.

## Approval

- [ ] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [ ] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [ ] **Dimensions** — the check balances
- [ ] **Implementations** — all agree, or each deviation is declared and justified
- [ ] **Preconditions** — every binding condition holds, or the violation is ticketed
- [ ] **Inputs approved** — no formula is approvable before its inputs are

> While `status: draft` this entry **cites nothing and decides nothing**.
