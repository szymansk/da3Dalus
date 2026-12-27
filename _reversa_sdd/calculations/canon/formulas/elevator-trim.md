---
canon: elevator-trim
entry: formula
kind: procedure
tool: AVL
shape: law
status: approved
output: elevator-deflection-trim-touchdown, elevator-deflection-trim-md, elevator-deflection-trim-cruise, elevator-deflection-trim-touchdown-measured, elevator-deflection-trim-md-measured, elevator-deflection-trim-cruise-measured
source_status: SOURCED
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/sourced
  - dim/procedural
  - shape/law
  - kind/procedure
  - status/approved
tex: \delta_{e,trim}:\; C_L(\alpha,\delta_e) = \frac{m\,g}{\tfrac12 \rho V^2 S_{ref}},\quad C_m(\alpha,\delta_e;\,x_{cg}) = 0
inputs:
  airplane: airplane
  m: aircraft-mass
  g: gravity
  rho: air-density
  x_cg: null
  v: null
  cl_max: max-lift-coefficient
outputs: {delta_e_trim: null}
applications:
  - id: touchdown
    bind: {airplane: airplane-landing, x_cg: centre-of-gravity-design, v: touchdown-speed, cl_max: max-lift-coefficient-landing}
    produce: {delta_e_trim: elevator-deflection-trim-touchdown}
    when: has_elevator
  - id: md
    bind: {x_cg: centre-of-gravity-design, v: minimum-drag-speed}
    produce: {delta_e_trim: elevator-deflection-trim-md}
    when: has_elevator
  - id: cruise
    bind: {x_cg: centre-of-gravity-design, v: cruise-speed-target}
    produce: {delta_e_trim: elevator-deflection-trim-cruise}
    given: [cruise-speed-target]
    when: has_elevator
  - id: touchdown_measured
    bind: {airplane: airplane-landing, x_cg: centre-of-gravity-measured, v: touchdown-speed, cl_max: max-lift-coefficient-landing}
    produce: {delta_e_trim: elevator-deflection-trim-touchdown-measured}
    given: [centre-of-gravity-measured]
    when: has_elevator
  - id: md_measured
    bind: {x_cg: centre-of-gravity-measured, v: minimum-drag-speed}
    produce: {delta_e_trim: elevator-deflection-trim-md-measured}
    given: [centre-of-gravity-measured]
    when: has_elevator
  - id: cruise_measured
    bind: {x_cg: centre-of-gravity-measured, v: cruise-speed-target}
    produce: {delta_e_trim: elevator-deflection-trim-cruise-measured}
    given: [centre-of-gravity-measured, cruise-speed-target]
    when: has_elevator
---

# Elevator deflection that trims level flight

**Canonical form**

```
C_L = m * g / (0.5 * rho * V^2 * S_ref)                              # level flight, n = 1
solve for alpha, delta_e:   C_L(alpha, delta_e) = C_L,   C_m(alpha, delta_e; x_cg) = 0
delta_e,trim = delta_e                                               # deg, trailing edge down positive
AVL(airplane without its fuselages, every surface of the elevator role on one control at gain +1,
    moment reference (x_cg, y_ref, z_ref), flaps of the configuration held):
    A C C_L          # alpha from the lift
    D<pitch> PM 0    # the pitch control from C_m = 0
evaluated at V = V_TD on the landing configuration, at V = V_md and at V = V_cruise,target (when given),
each with x_cg = x_cg,design and, when x_cg,meas is given, with x_cg = x_cg,meas
```

**Produces** [[elevator-deflection-trim-touchdown]] · [[elevator-deflection-trim-md]] · [[elevator-deflection-trim-cruise]] · [[elevator-deflection-trim-touchdown-measured]] · [[elevator-deflection-trim-md-measured]] · [[elevator-deflection-trim-cruise-measured]]  ·  **from** [[airplane]] · [[airplane-landing]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[centre-of-gravity-design]] · [[centre-of-gravity-measured]] · [[touchdown-speed]] · [[minimum-drag-speed]] · [[cruise-speed-target]] · [[max-lift-coefficient]] · [[max-lift-coefficient-landing]]

**Decision (maintainer, 2026-12-27, gh-1619):** "Trimmbarkeit und Höhenruderreserve in den Kanon aufnehmen" and, on the proposal: "Ich gebe die Trimmformeln frei und rechne beide Schwerpunkte. Aber beim Design eines neuen Flugzeugs gibt es dann eh nur einen Schwerpunkt bzw. einen Bereich". Both centres of gravity are computed: in the design direction only the design CG exists (one value per neutral-point world, so the result is an interval over those worlds), the measured CG only where the caller gives [[centre-of-gravity-measured]]; each is its own quantity.

**Kind: a procedure — a closure of two balances by one solver run.** Steady level flight: the lift carries the weight and the pitching moment about the centre of gravity is zero. The two unknowns are the angle of attack and one symmetric deflection of the pitch control. The result is the deflection in degrees, with the sign of `deflection_deg` of the device and of [[elevator-deflection-up]] / [[elevator-deflection-down]]: trailing edge down positive on both halves, so a nose-up trim is **negative**. Values, not verdicts (A10): no limit on the angle is stated here, and whether a given deflection suffices is [[elevator-reserve]] and the evaluation.

**The pitch control is a role, not a name.** Every surface acting as elevator — `elevator`, `elevon`, `ruddervator`, `stabilator` — is driven by the one angle, both halves `+δ_e` (the "elevator: symmetric" row of [[control-surface-hinge-moments]]). A stabilator counts (decision of the da3Dalus agent on the approval page, not objected; the hinge-moment entry left that to this formula): the whole section turns, and only the angle matters for the trim, not where the axis lies. An elevon or ruddervator is driven in its pitch role only; its roll or yaw command is zero. A tailless aircraft with elevons (flying wing, plank) is covered: the role decides, and the change of the section's camber by the elevon together with sweep and twist is the whole trim mechanism there.

**Three points, two centres of gravity.** Each quantity carries its point in its name (A2): the touchdown speed on the landing configuration ([[airplane-landing]]: the speed is built on the landing stall speed, so the flaps are at [[flap-deflection-landing]] and held there; without flaps it is the airplane itself), the minimum-drag speed and the cruise-speed target on the clean airplane. The centre of gravity is the moment reference and decides the result more than anything else ("X_cg … are used to set Xref … Hence they will affect the control deflections needed to enforce trim", `avl_doc.txt:1821-1823`).

**One world: AVL, not validated** (as the lateral derivatives, K27). The textbook form of the same two equations is Sadraey Eq. 12.84 and 12.85 with the closed form Eq. 12.90,

```
C_Lo + C_L_alpha * alpha + C_L_deltaE * delta_E = C_L1                       (Sadraey Eq. 12.84)
C_mo + C_m_alpha * alpha + C_m_deltaE * delta_E = -T * z_T / (q S c)         (Sadraey Eq. 12.85)
delta_E = -[ (T z_T/(q S c) + C_mo) * C_L_alpha + (C_L1 - C_Lo) * C_m_alpha ]
          / [ C_L_alpha * C_m_deltaE - C_m_alpha * C_L_deltaE ]              (Sadraey Eq. 12.90)
```

with Sadraey's sign the canon's (up negative). The AVL run is that solution with `T z_T = 0` and all five derivatives and `C_mo` from the vortex lattice: AVL is linear in the deflection ("linearize about zero deflection", `Avl/src/amake.f:1184-1187`), so the direct solve and Eq. 12.90 with AVL's own derivatives agree (aero tier: 1 % on a rectangular wing with a tail; the difference is AVL's forces not being exactly linear in the angle of attack). It carries what the textbook build-up of the derivatives (Eq. 12.51, 12.52) does not: the wing's downwash at the tail, the real geometry of a V-tail, and the elevon of a tailless wing. A textbook world and an AeroBuildup world are deferred (the first has no form for a tailless aircraft and needs a `C_mo` build-up; AeroBuildup models neither the flap's moment nor the downwash at the tail, ADR 0032). With one method world the spread of the result is that of the neutral-point worlds through the design CG only.

**Declared on every result, as notices (ADR 0020), none judged:**

| code | what it says |
|---|---|
| `trim_thrust_neglected` | The thrust-line moment `T z_T` and the propeller's normal force and slipstream at the tail are not in the balance (the geometry format has no thrust line); the value is that of the gliding aircraft or of one whose thrust acts through the centre of gravity. Sadraey keeps the term (Eq. 12.85) |
| `trim_inviscid_linear` | AVL is inviscid, attached and linear in the deflection; real control effectiveness is lower, so the real deflection is larger in magnitude; unbounded below chord Re 7·10⁴ and with separation behind the hinge |
| `trim_no_stall` | The lift coefficient of the point is met by a linear lift curve: near `C_L,max` the real angle of attack is higher and the tail may be stalled |
| `trim_lift_coefficient_above_maximum` | Only when it holds: the lift coefficient the point demands exceeds the canon's `C_L,max` of that configuration ([[max-lift-coefficient]], [[max-lift-coefficient-landing]]). The linear run still returns an angle; the aircraft does not fly this point (hint of the simulation agent: the three tailless plan models find no solution at 1.1·V_S in the simulation) |

Also declared: `fuselage_not_modelled` (the notice of [[neutral-point]], here for an airplane that has a fuselage) and, forwarded from the run, `avl_flap_linearised` (held flaps) and `hinge_front_strip_omitted`.

**No fuselage in the run (maintainer, 2026-12-27, gh-1619).** The design CG is placed by a neutral point that the AVL world computes without the fuselage (`fuselage_not_modelled`); a trim about that CG with a body in the run mixes two models, so the trim run has no body either. Measured on ME_163B (3.18 kg, 14.75 m/s, C_L 0.497, plan CG mark): AVL's body raises `C_L,α` by 32 % (4.18 → 5.51 /rad) and moves the neutral point 8.3 % MAC forward (0.4251 → 0.3978 m), which changes `C_m` with the control at rest from −0.041 to +0.005. The body-free value agrees with an independent inviscid vortex lattice (simulation agent: `C_m0` +0.013, ours +0.0131 without body). No figure of AVL's body is reliable (ARCHITECTURE ch. 8.2: 2–11 % MAC). The lateral-derivative and hinge-moment runs still carry bodies; the AVL body model gets its own ticket.

**Refusals.**

| case | outcome |
|---|---|
| No surface in the elevator role (an all-fixed model) | `not_applicable`, `condition_not_met` (`when: has_elevator`): no trim control exists |
| Canard, tandem wing, more than one pitch surface | `unsupported_configuration` / `unsupported_layout`, the layout check of [[neutral-point]] |
| The pitch control has no effect on the balance, or AVL reaches no state with `C_m = 0` | error `not_converged` (`avl_trim_not_converged`), never a value |
| The trimmed deflection is not the linear solution of AVL's own derivatives | error `not_converged` (`avl_trim_branch_inconsistent`) |
| A device other than a flap off its rest position | `unsupported_configuration`, as in every AVL run |
| Centre of gravity behind the neutral point | a value: the equilibrium exists, it is unstable; the static margin is its own quantity |

**Checks of the run itself.** One AVL process, two executions. First the pitch control is held at zero at the lift coefficient and the stability derivatives of that state are printed; then the control is constrained by `C_m = 0`. The trimmed state must reach the lift coefficient (`avl_cl_tolerance`) and leave no pitching moment (`avl_trim_moment_tolerance`), and its deflection must cancel the moment at rest by the derivatives of the first state, `C_m,rest + (C_m,δ − C_m,α C_L,δ / C_L,α) δ = 0`, to `avl_trim_branch_tolerance` of that moment (the roll's branch check, applied to the trim). No refined-mesh run per call (settled on the approval page; a hinge-moment run has none either). The mesh sensitivity was measured once (gh-1619, 2026-12-27; ME_163B, RCM_FLYING_WING, LITTLE_PLANK_III, BARRACUDA, ALBATROS_4, SNOOPY and ULTRA_STICK_120 at eleven states of lift coefficient 0.5 and 0.92 with the plan's CG mark): doubling the strips and the chordwise vortices changes the trimmed deflection of the body-free run by up to 0.28° on ALBATROS_4, 0.10° on ME_163B and at most 0.04° on the other five.

**Source.** 🟢 Sadraey 2013 §12.5.4, Eq. 12.84, 12.85 and 12.90 (longitudinal trim), with the thrust moment zero. 🟢 AVL manual: the indirect constraint of a control variable, "`D1 PM 0` sets the constraint on d1 (elevator) to be zero pitching moment", and `A C` for the lift coefficient (`avl_doc.txt:1460-1555`); one control variable on several surfaces at a gain per surface (`avl_doc.txt:737-780`).

**Validity in the RC/UAV regime (ADR 0028).** The two balances are scale-free and Mach ≤ 0.3 needs no correction (Anderson §1.10.3). The limit is the single tool: AVL is inviscid and attached with no stall (Budziak, Table 2.1) and linear in the deflection. At chord Re below 7·10⁴ laminar separation is the normal state (Anderson §20.3.2) and a deflected control surface loses effectiveness that AVL does not see [no source for the size of the effect]. Sadraey puts flow separation over the tail above about 20–25° of elevator and asks for a larger elevator beyond about 30° (§12.5.2, §12.5.4, Table 12.19): transport and general-aviation statements, not checked at model Reynolds number, quoted as a reference point and not applied. Not validated: no published trim deflection of an RC aircraft is in the reference data.

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/elevator_trim.py` | EXACT | 🟢 | one AVL process per application and neutral-point world (`aero_kernel/solvers/avl.py`, `trim`) at `C_L = m g / (½ ρ V² S_ref)` with the kernel's `S_ref`, on the hinge-moment mesh with every surface of the elevator role renamed to one control at gain +1 (`aero_kernel/solvers/avl_hinge.py`, `trim_mesh`: every half an explicit surface, split at the hinge line), a deflected flap as a second control held at its angle, the moment reference at the bound centre of gravity (y, z from the airplane), no body (the formula declares `fuselage_not_modelled` for an airplane with a fuselage). The value is the pitch control AVL prints for the trimmed state (five decimals of a degree) |

No register node is mapped to this entry.

## Approval

- [x] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [x] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [x] **Relation and method** — which equation it solves, and by which named method
- [x] **Assumptions** — the conditions the method requires (bracketing, continuity, range)
- [x] **Convergence** — the criterion, and what is returned and declared on failure
- [x] **Dimensions** — the check balances
- [x] **Implementations** — all agree, or each deviation is declared and justified
- [x] **Preconditions** — every binding condition holds, or the violation is ticketed
- [x] **Inputs approved** — no formula is approvable before its inputs are

> **Approved — stage 1** (maintainer, 2026-12-27, gh-1619): the trimmed elevator deflection of level flight
> from one AVL solution (`A C C_L`, `D<pitch> PM 0`) with the moment reference at the centre of gravity, at
> the touchdown speed (landing configuration), the minimum-drag speed and the cruise-speed target, at the
> design CG and at the measured CG as separate quantities. AVL world only, not validated; without the fuselage,
> as the neutral point (decided the same day after the measurement on ME_163B). Declared: thrust
> neglected, inviscid and linear in the deflection, no stall, and the demanded lift coefficient above the
> canon's C_L,max where that holds. Deferred: the thrust line in the geometry format, a textbook world,
> AeroBuildup, take-off rotation, `cg-envelope`. Stage 2 (inputs mapped to our data) follows the inputs:
> [[centre-of-gravity-design]] and the named speeds are produced by approved formulas;
> [[centre-of-gravity-measured]] is an evaluation input.
