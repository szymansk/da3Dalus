---
canon: minimum-sink-speed
entry: formula
kind: optimization
tool: OPT
shape: law
status: approved
output: minimum-sink-speed, angle-of-attack-minimum-sink, lift-coefficient-minimum-sink
source_status: SOURCED
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/sourced
  - dim/procedural
  - shape/law
  - kind/optimization
  - status/approved
tex: \begin{aligned}V_mp = \operatorname*{arg\,min}_{V,\,\alpha}\; & D(V,\alpha)\,V \\ \text{u.d.N.}\; & L(V,\alpha) = n\,m\,g\end{aligned}
inputs: {airplane: airplane, m: aircraft-mass, g: gravity, n_load: null, rho: air-density, mu: dynamic-viscosity, a: speed-of-sound}
outputs: {v_mp: minimum-sink-speed, alpha_mp: angle-of-attack-minimum-sink, cl_mp: lift-coefficient-minimum-sink}
applications:
  - id: level_flight
    bind: {n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
---

# Minimum-sink speed as the argmin of the computed sink rate

**Canonical form**

```
minimize over V, alpha:   D(V, alpha) * V      D = D_profile + k_e,D0 * D_induced  (aerobuildup-evaluation)
subject to:               L(V, alpha) = n * m * g
```

**The drag `D` (#1346, maintainer decision 2026-11-03).** `D(V, α)` is the kernel's drag of AeroBuildup, `D_profile + k_e,D0 · D_induced`, the same function as in [[aerobuildup-evaluation]] (`solvers/aerobuildup.py:kernel_drag`) applied to the outputs of the airplane's model function (`solvers/aero_model.py`, which offers `D_profile` and `D_induced` and not AeroBuildup's total): the full-scale viscous factor `k_e,D0` (rule `aerobuildup-induced-drag`) is taken out of AeroBuildup's induced drag, because NeuralFoil's section polars already contain the lift-dependent profile drag. The result carries the `notice` `induced_drag_viscous_factor_removed`. Measured on the fleet (#1346, sea level): V_mp −0.3 … −2.0 % against AeroBuildup as is.

**Produces** [[minimum-sink-speed]] · [[angle-of-attack-minimum-sink]] · [[lift-coefficient-minimum-sink]]  ·  **from** [[airplane]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]]

**Autorität.** Einziger Erzeuger dieser Größe, seit die Faustformel gestrichen ist. Eine geschlossene Gegenprobe wie bei der Geschwindigkeit geringsten Widerstands gibt es hier nicht.

**Kind: an optimisation problem.** The value is the solution of a stated optimisation, solved by IPOPT through `asb.Opti` with AeroBuildup inside the constraint. The coupling through Reynolds number is not drawn as a cycle: it sits inside the constraint, because AeroBuildup forms the Reynolds number from `V` per wing section. Approval asks, on top of source and scale: **no bound active at the optimum**, and **what is returned when the solver fails** — never a value.

**Optimum angle of attack (maintainer, 2026-10-14, D2).** α is a decision variable of this optimisation, so the angle of attack at the optimum comes from the nonlinear polar at the correct Reynolds number; it is an output here, and a second producer would violate one authority per quantity (ADR 0022). `C_L,mp` at the optimum is output too.

> 🔴 **An assumption of this entry is broken in the code.**
>
> 1) analysis_service.py:514-515 with :685-702 - same defect as V_md and worse here: the polar is computed once at a single velocity (default 10 m/s) and then re-used across the whole speed range, and the min-sink point sits at the lowest speed of the characteristic points (V_ms ~= 0.76*V_md), i.e. where the relative Reynolds error against the 10 m/s polar is largest. The sink rate being minimised is built from CD values that do not belong to the speed they are multiplied by. 2) ADR 0022 - three producers again: the argmin here (:521,543-544), speed_polar_service.py:156-158 plus 178-182 (closed form + Picard, served at api/v2/endpoints/aeroplane/speed_polar.py:170), and assumption_compute_service.py:1946-1969. 3) speed_polar_service.py:163-171 clamps CL_ms to cl_max and V_min_sink to V_stall when the closed-form optimum exceeds CL_max (high-AR / low-CD0 gliders - the RC/UAV thermal-glider case this app targets) and emits no DesignWarning; the sampled path cannot clamp because CL_max bounds its samples by construction. For that whole aircraft class the two authorities differ systematically and neither declares it.

### The procedure

> A procedure is not invented here. It has **two origins**, and both are citable:
> the **relation** it solves, and the **method** it solves it with. Its assumptions and
> its convergence behaviour are then properties of that method — published, not chosen.

**Relation solved.** Minimum of the steady-glide sink rate w = V*CD/CL; at minimum power the induced drag is three times the parasite drag, giving CL_mp = sqrt(3*pi*e*AR*CD0). Cited in-code as 'Anderson section 6.7.2' at assumption_compute_service.py:1957-1959 and restated at speed_polar_service.py:11-12. Citation passed through as written in the code; not independently verified.

**Method (Ist, today's code).** Exhaustive search over a sampled discretisation: i_min_sink = int(np.argmin(w)) at analysis_service.py:521, over w = v*(cd_pos/cl_pos) computed at :515 for the positive-CL alpha-sweep samples, co-sorted by V at :517-519. v_min_sink and w_min are read out at that index (:543-544).

**Assumptions.** (1) The sampled CL range brackets CL_ms = sqrt(3)*CL_md - unchecked. CL_ms sits close to CL_max, so this is a demand on the high-CL (low-speed) end of the alpha sweep specifically. (2) The polar is still physically valid there: with the default alpha_end = 20 deg the samples run past CL_max, so the argmin is taken over a set that includes post-stall points, where AeroBuildup/NeuralFoil is least reliable and where no steady glide exists. (3) The spacing resolves a minimum that is flatter than the L/D maximum in CL, while V ~ CL^(-1/2) - so, as for V_md, grid error is first-order in the published speed. (4) CD(CL) valid at the speed it is assigned to - see violation.

**Convergence.** None. Exhaustive search: exact on the 36-sample grid, blind between grid points, single pass, no tolerance, no refinement. Note the contrast with the sibling implementation, which does have an iterative scheme - one Picard pass, _PICARD_PASSES = 1 at speed_polar_service.py:34, itself a fixed pass count with no convergence test.

**On failure — three cases (Soll, the optimisation; maintainer 2026-10-25, #1268).** (1) *Interior optimum*: the value, no warning. (2) *Boundary optimum*: the sink power `D·V` is still falling at the main C_L peak (of the local maxima above α = 0 that are higher than every one before them, the one that matches the template "rise, maximum, sharp fall" best, [[stall-speed]]; maintainer 2026-11-27, 2026-12-01 and 2026-12-02, #1423), where the window of α ends, so the minimum is limited by the stall; the value is returned at the stall boundary — `V`, `α` and `C_L` at the main C_L peak, **no safety margin** (a circling margin belongs to the evaluation, A10) — with the declared warning `minimum_sink_stall_limited` (`notice`, ADR 0020), which carries the boundary `α` and `C_L` and says that `D·V` is still falling there. (3) *Not bracketed at all* (the sweep has no C_L peak), IPOPT failing, or `V` or the lower bound of `α` active: `not_converged`, no value, as before. The postcondition is therefore: a value is returned exactly in cases (1) and (2), and only (2) carries a warning.

**On failure (Ist, today's code).** argmin always returns an index; an endpoint minimum (the sweep stopped before the sink minimum) is reported as v_min_sink/w_min with nothing in the response to distinguish it. Empty curve with v_min_sink = None only for the degenerate-geometry branch at :493-512. Whole polar returned as null on any exception (:667-669). No DesignWarning in the file - undeclared, ADR 0020.

**Shape: a law, a single producer.** Ist: the code reaches this quantity in several ways (the three producers named in the broken assumption above); Soll: this optimisation is the only producer (ADR 0022), so the shape is *single*, not *route* — a route is one quantity legitimately reached two ways that must agree (canon README, "The four shapes"), and here the other producers are to be removed, not kept as a second route. (Wording corrected 2026-10-25: this paragraph said "a route", which contradicted the front matter `shape: law` and the Autorität paragraph.)

**Test that follows.** For a parabolic polar the optimum agrees with the closed form, `V_mp = V_md / 3^(1/4)` (Sadraey 4.3.5.2); where it does not, the polar is not parabolic — which is a statement about the aircraft, not a defect. The kernel's aero tier checks the identity on a parabolic polar.

**Dimensional check.** ⚪ procedural — not an algebraic law

**Source.** 🟢 SOURCED

> Sadraey, Aircraft Design: A Systems Engineering Approach, §4.3.5.2, Eq. 4.85: V for minimum power = sqrt( 2W / (rho*S*sqrt(3*C_Do/K)) ), identified as the speed for maximum rate of climb of a PROP-DRIVEN aircraft, explicitly distinguished from the jet's minimum-drag speed. Sadraey's supporting text gives C_L at minimum power = sqrt(3*C_Do/K) and the resulting 1.155 = sqrt(4/3) factor in Eq. 4.89.

**The source writes it as**

```
Sadraey gives the closed form; the proposal's argmin over computed sink rate is the numerical equivalent of the same condition. Sadraey also fixes the exact ratio: V_mp = V_md/3^0.25 = V_md/1.316, and (L/D) at minimum power = 0.866*(L/D)_max.
```

**Validity in the RC/UAV regime (ADR 0028).** Valid and directly RC-relevant: Sadraey's statement that the minimum-power speed is the best-climb speed for a PROPELLER aircraft applies to essentially every 0.5-15 kg electric model. The V_mp = V_md/1.316 identity is a free consistency assertion the app should enforce between its two speeds - if the computed argmin and argmax disagree with it by much, the polar fit is bad, not the physics.


## Rebuilt 2026-10-01 — an optimisation problem

The speed for minimum sink and maximum endurance is the solution of the problem above, not the arg-extremum of a
sampled sweep. The sweep version picked a grid point and needed a polar evaluated at the
right Reynolds number for each sample; the optimisation does both at once and enforces
`L = n·m·g` exactly rather than to the nearest grid point.

**Verified** on the same 1.5 kg trainer: 11.13 m/s, sink 0.656 m/s. A dense-sweep cross-check agreed to
1–2 %, the remainder sitting in the sweep's snapping to `L ≈ W` on a flat minimum.

**Observed:** `V_mp / V_md` = 0.70 there, against 0.76 for a parabolic polar. The polar at
Re ≈ 100 000 is not parabolic — which is the argument for solving the problem on the real
polar instead of a closed form.

## Implementations (4)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/minimum_sink_speed.py` | EXACT | 🟢 | the OPT adapter (`ctx.solvers.opti.min_sink`) brackets the main C_L peak and minimises the sink power `D·V` with the kernel's drag subject to the lift balance, in the bound ISA air state; the stall-limited optimum carries `minimum_sink_stall_limited` |
| [[i-min-sink]] | DEVIATES | 🟢 | Ist: argmin of `V·C_D/C_L` over a sampled polar computed at one fixed speed (the broken assumption above), not this optimisation |
| [[v-min-sink]] | DEVIATES | 🟢 | Ist: the speed read at that argmin index of the fixed-Re sampled polar |
| [[w-min]] | DEVIATES | 🟢 | Ist: the sink rate at that argmin index; the minimum sink rate is not an output of this entry |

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

> **Approved** (maintainer, 2026-10-24, approval block 1). This is the relation the implementations are measured against.
>
> Stall-limited optimum returns the boundary value with a warning (maintainer 2026-10-25).

> **Approval confirmed** (maintainer, 2026-10-25) with the inputs `dynamic-viscosity` (μ) and `speed-of-sound`
> (a) from air-density-isa — the Reynolds and Mach numbers of the polar, as in stall-speed and
> minimum-drag-speed (added with the kernel implementation, #1230).

> **Reopened for approval (2026-11-03, #1346).** The sink power the optimisation minimises, `D·V`, now uses the
> kernel's drag (`D_profile + k_e,D0 · D_induced`, see "The drag `D`" above), no longer AeroBuildup's total, so
> `V_mp`, `α_mp` and `C_L,mp` change. The problem, the method, the stall-limited case and the convergence are
> unchanged. The entry is back to `draft` because its computation changed.

> **Approved again** (maintainer, 2026-11-07) with the kernel's drag (#1346). Reference since the canopy merge
> (#1355, PR #1361): BRYAN `V_mp` 6.413 m/s, `α_mp` 3.72°, `C_L,mp` 0.840 (before 6.023 m/s, 5.15°, 0.952);
> regression, not validation against flight. Renamed from `minimum-sink-speed-from-polar` to `minimum-sink-speed`
> (maintainer 2026-11-07: the entry reads no polar); a rename only, the computation is unchanged.
