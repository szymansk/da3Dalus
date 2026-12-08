---
canon: stall-speed
entry: formula
kind: optimization
tool: OPT
shape: law
status: approved
output: stall-speed, max-lift-coefficient, angle-of-attack-stall, polar-stall, inverted-max-lift-coefficient, stall-speed-landing, stall-speed-takeoff, max-lift-coefficient-landing, max-lift-coefficient-takeoff
source_status: SOURCED
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/sourced
  - dim/procedural
  - shape/law
  - kind/optimization
  - status/approved
tex: \begin{aligned}V_S = \min_{V,\,\alpha}\; & V \\ \text{u.d.N.}\; & L(V,\alpha) = n\,m\,g\end{aligned}
inputs: {airplane: airplane, m: aircraft-mass, g: gravity, n_load: null, rho: air-density, mu: dynamic-viscosity, a: speed-of-sound}
outputs: {v_s: null, cl_max: null, alpha_s: null, polar: null}
applications:
  - id: clean
    bind: {n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed, cl_max: max-lift-coefficient, alpha_s: angle-of-attack-stall, polar: polar-stall}
  - id: takeoff
    bind: {airplane: airplane-takeoff, n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed-takeoff, cl_max: max-lift-coefficient-takeoff, alpha_s: null, polar: null}
  - id: landing
    bind: {airplane: airplane-landing, n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed-landing, cl_max: max-lift-coefficient-landing, alpha_s: null, polar: null}
  - id: inverted
    bind: {n_load: {const: -1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); inverted level flight means L = −W"}}
    produce: {v_s: null, cl_max: inverted-max-lift-coefficient, alpha_s: null, polar: null}
postconditions:
  - {id: cl_max_at_stall_reynolds_number, parameter: cl_max, on_violation: error}
  - {id: alpha_range_past_inverted_stall, parameter: polar, on_violation: error, applications: [inverted]}
  - {id: optimum_at_main_cl_peak, parameter: cl_max, on_violation: error, applications: [clean, takeoff, landing]}
  - {id: optimum_at_main_cl_trough, parameter: cl_max, on_violation: error, applications: [inverted]}
---

# Stall speed from the lift balance at C_L,max

**Canonical form**

```
minimize over V, alpha:   V
subject to:               L(V, alpha) = n * m * g
```

**Produces** [[stall-speed]] · [[max-lift-coefficient]] · [[angle-of-attack-stall]] · [[polar-stall]] · [[inverted-max-lift-coefficient]] · [[stall-speed-landing]] · [[stall-speed-takeoff]] · [[max-lift-coefficient-landing]] · [[max-lift-coefficient-takeoff]]  ·  **from** [[airplane]] · [[airplane-takeoff]] · [[airplane-landing]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]]

**One relation, two directions.** This entry is the lift balance solved for the speed at the named condition C_L = C_L,max. [[lift-coefficient-required]] is the same relation, `n·m·g = ½·ρ·V²·S_ref·C_L`, solved the other way. Wherever the sources write it at a particular speed or solve it for one, the C_L belongs to a named condition (Sadraey Eq. 4.30, stall, C_L,max; Eq. 4.80, minimum drag; Eq. 4.85, best rate of climb of a propeller aircraft; Scholz Eq. 5.8, lift-off, C_L,LOF; citations checked against the books 2026-12-07, #1438 Q7) — there is no generic lift-balance speed, which is why `lift-balance-speed` was deleted on 2026-10-01.

**Kind: an optimisation problem.** The value is the solution of a stated optimisation, solved by IPOPT through `asb.Opti` with AeroBuildup inside the constraint. The coupling through Reynolds number is not drawn as a cycle: it sits inside the constraint, because AeroBuildup forms the Reynolds number from `V` per wing section, with the bound `ρ` and `μ`
(`Re = ρ·V·c/μ`), and the Mach number from the bound `a` (#1201). Approval asks, on top of source and scale: **no bound active at the optimum**, and **what is returned when the solver fails** — never a value.

**The take-off and landing applications bind a flapped airplane (#1212).** The flap of [[airplane-takeoff]] and [[airplane-landing]] is a geometric trailing-edge deflection of the flapped panel's airfoils, evaluated by NeuralFoil inside AeroBuildup — not the `τ·δ` angle shift, which cannot raise `C_L,max` (maintainer 2026-10-26; the full premise, the measured section values and the limits are in [[airplane-configuration]]). It is a single-element plain flap; NeuralFoil's `analysis_confidence` of the flapped sections is reported as a value with the result (`control_surface_fit_range_unknown`, `detail.min_confidence`, and the area-weighted mean over each flap's span, `detail.devices`). The textbook `ΔC_L,max` of a plain flap (Scholz Eq. 8.6) is at most a cross-check, never a second value.

**Dimensional check.** ⚪ procedural — an optimisation problem, not an expression

**Source.** 🟢 SOURCED

> Sadraey §4.3.2 Eq. 4.30: L = W = 0.5*rho*V_s^2*S*C_L,max. Scholz 05_PreliminarySizing §5.1 for the landing-configuration instance. Anderson FoA 6e §4.13 for the underlying statement V_stall proportional to 1/sqrt(c_l,max).

**Validity in the RC/UAV regime (ADR 0028).** The EQUATION is exact; the INPUT is where 0.5-15 kg scale bites hardest, and this is the most important qualification in the whole register. Lennon (Basics of R/C Model Aircraft Design, Ch. 1-3, 'Reynolds Number and Scale Effect') documents NACA 0012 C_L,max falling from 1.55 at high model Rn to 0.83 at low model Rn - a 46% loss - with stall AoA dropping 17 deg to 10 deg and profile drag nearly doubling. Since V_S scales as C_L,max^-0.5, a handbook or 2D C_L,max makes V_S optimistic by up to ~35%. The 3D wing value is lower again than the section value. Any V_S the app reports must carry the Reynolds number it was evaluated at, or it is not a safety number.


## Rebuilt 2026-10-01 — an optimisation problem, not a closed form

**The stall speed is the smallest speed at which the aircraft still carries its weight.**
Written that way it needs no fixed point: the optimiser chooses `V` and `alpha` together,
and the Reynolds dependence of the polar is inside the constraint.

**The approved relation survives as the optimality condition — and as the Probe.** At the
optimum, `V_S = sqrt(2·n·m·g / (rho·S_ref·C_L))` with `C_L` the lift coefficient there.
Plugging the optimiser's `C_L` into the closed form must return its `V_S`; a mismatch is a
defect. Sadraey Eq. 4.30 is unchanged — what changed is how it is evaluated at low Re.

**The problem is not convex — approval needs the global optimum (BRYAN, 2026-10-02).** After the
stall the lift curve runs onto a post-stall plateau that can carry a second, lower local maximum
of `C_L` (BRYAN: 1.26 at 12° and 1.07 at 23°). IPOPT from a generic start found the 23° branch:
`V_S` 5.68 m/s instead of about 5.2 m/s, and **no bound was active**, so the existing check did
not catch it. The canonical evaluation therefore first locates the main `C_L` maximum by an α
sweep (re-evaluated at the resulting `V_S` for the Reynolds number) and restricts `α` to the
branch up to it. Approval adds: **the optimum must be the main `C_L` peak**, checked against the
sweep. The procedure always runs two bracketing AeroBuildup sweeps — one at the speed a first
lift-coefficient estimate implies, one at the speed the first sweep's own extremum implies, because the
main `C_L` extremum moves with the Reynolds number; this is neither a retry nor triggered by a failure,
and not a fixed point (aero_kernel ARCHITECTURE §8.8, #1201). Since #1181 the check also runs per evaluation (postcondition `optimum_at_main_cl_peak`, and
`optimum_at_main_cl_trough` for the inverted application), from K32: without it a wrong-branch value
would be returned silently (ADR 0020).

### Which maximum is the stall — the main `C_L` maximum (maintainer, #1423)

Decided 2026-11-27, 2026-12-01 and 2026-12-07. Wherever this entry or K32 says "first `C_L` peak", the
main maximum applies.

A lift curve `C_L(α)` often has more than one local maximum: a small shoulder before the real stall, a
bump in the descent behind it, or a flat plateau far behind it. The stall is the maximum behind which the
curve breaks down clearly over several degrees. It is found on the α sweep (0.25° spacing) in two steps:

1. **Candidates.** The curve is read from α = 0 upwards. A local maximum (a sample not lower than its
   predecessor and higher than its successor) is a candidate if it is **higher than every local maximum
   before it**, or, if it is not, if the curve **climbs back to it by at least the fraction `q` of the
   dip** behind the highest earlier maximum: with `valley` the lowest sample between the two,
   `C_L − valley ≥ q · (C_L,record − valley)`. A lower maximum the curve climbs back to from that dip is a
   stall that a hump before it only precedes; a bump or a ledge inside the descent behind the stall climbs
   back only a little and is no candidate.
2. **Template match.** Over each candidate the template "rise, maximum, sharp fall" is laid: over the
   offset `x` from the maximum, `ρ · x / a` for `x < 0` (a rise, `−ρ` at `x = −a`) and `−x / b` for
   `x > 0` (a fall, `−1` at `x = b`), sampled on the sweep, its mean removed and scaled to unit norm. The
   `C_L` samples in the window `[−a, +b]`, their mean removed, are multiplied with it and summed. This is a
   projection, **not a normalised correlation**: the size of the fall counts, otherwise a tiny bump of
   the right shape would beat a large stall (a correlation was measured and rejected). The candidate with
   the highest score is the stall; of two with the same score the lower angle.

`a = 2°`, `b = 6°`, `ρ = 0.3` (`opt_stall_template_rise_deg`, `opt_stall_template_fall_deg`,
`opt_stall_template_rise_weight`) and `q = 0.2` (`opt_stall_candidate_recovery_fraction`, `config.yaml`),
**chosen on a reference fleet of 36 RC aircraft, not derived**; the measurement and the sensitivity are
stated there. The margin of `q` is narrow: the lowest recovery of a maximum before the crash measured on
the fleet is 21 %, the highest of a bump inside the descent 19 %. Regime (ADR 0028): the curves are
AeroBuildup/NeuralFoil sweeps at chord Reynolds numbers of about 3·10⁴ to 10⁶ and Mach below 0.15; the
widths and `q` describe stalls as that method draws them there.

The end of the sweep is not a maximum: a curve that still rises at 25° keeps the "no peak" failure. A
window that reaches past the end of the sweep is cut there, and the template with it; a fall the sweep
does not show is not credited, and nothing is extrapolated (ADR 0020). The inverted application is the
mirror: local minima below α = 0, read downwards to −15°, the candidate condition and the template with
their sign turned.

**The window of the solve.** Where a higher maximum lies before the stall so chosen, the α window of the
optimisation starts at the dip between the two (`stall_math.dip_before`): minimising `V` would otherwise
run onto the higher hump. An optimum on that bound is refused like on every other bound (ADR 0020). The
problems that live on the whole pre-stall branch (best glide, minimum sink) keep their window.

![Which maximum is the stall: the template and five typical curve shapes](../figures/main-cl-maximum.svg)

The figure shows the template and five typical shapes (hand examples; the pick is computed by the kernel's
own function, `stall_math.main_extremum`):

| Shape | What the rule makes of it |
|---|---|
| **1 One maximum, sharp fall** | the only candidate, so the stall |
| **2 A shoulder before the stall** | The shoulder is a candidate but scores low, because the curve goes on rising behind it. The stall is the later, higher maximum. |
| **3 A higher hump before the crash** | The later maximum is lower than the hump, but the curve climbs back to it by most of the dip: a candidate, and the sharp fall behind it wins. The stall is the later maximum. |
| **4 A plateau after the stall** | The plateau is higher than the stall, so a candidate, but it barely falls behind it: low score. The stall stays in front. |
| **5 A bump inside the descent** | The bump climbs back only a small part of the dip behind the maximum and is no candidate, although the template alone would score it higher. The stall is the maximum in front. |

The main maximum is therefore not always the highest one of the sweep. Where a higher hump lies before
it, `V_S` is the speed at which the main maximum carries the weight, slightly above the speed the hump
would give: conservative by the ratio of the two maxima (SNOOPY at 1.5 times its mass: 1.420 against
1.444, 0.8 % in speed). The curve changes with the Reynolds number, so with the speed; where the
recovery of the later maximum crosses `q`, the stall switches from one maximum to another. The stall
angle and `C_L,max` step there. This is accepted (2026-12-02). Right at such a switch the procedure finds
no value today (#1484).

One rule, one function (`stall_math.main_extremum`), read by the solver's bracket and by the
postcondition (ADR 0022).
The postcondition `optimum_at_main_cl_peak` (formerly `optimum_at_first_cl_peak`; `_trough` likewise) asks
that `α_S` is at the maximum this rule picks on the sweep at `V_S` (or at another of the same height) and
that `C_L,max` is not short of it. The rule is evaluated on the sweep grid: the sample the solver adds at
`α_S` is left out, so the template counts the same samples as on the bracketing sweep. A first peak that
counts only above a minimum depth was measured and rejected: the depth is continuous in the speed, so the
jump only moves. A choice among candidates along neighbouring speeds (fewest jumps of the stall angle) was
measured and dropped on 2026-12-01: it needs 16 more sweeps per solve and only moved the jumps of SNOOPY
and SUPER_TRIDENT to about 8.5 m/s.

#### Record of the decision (#1423)

- **2026-10-05:** the first `C_L` peak from α = 0 (O3).
- **2026-11-27:** the main maximum. "Natürlich gilt hier nur das Hauptmaximum." — "Das höchste Maximum
  mit dem stärksten Einbruch über mehrere Grad dahinter." Reason: several reference aircraft have a small
  shoulder before the real maximum (AVISTAR_ELITE: a local maximum at about 8° only 3·10⁻⁴ deep in
  `C_L`, the real maximum 1.34 at 16.5°). The shoulder exists only in a range of Reynolds numbers, so the
  first peak jumped with the speed, and for a band of masses no stall speed existed (AVISTAR_ELITE
  8.5–9.4 kg; also AERONCA_CHAMP and CHEKKER). First implemented as "the largest fall behind it"
  (`opt_stall_recovery_fraction`, removed, ADR 0021).
- **2026-12-01:** the template match replaces the largest fall, because with it the pick switched between
  two maxima as the speed changed (stall angle SNOOPY 13° → 7°, SUPER_TRIDENT 14.25° → 9°, and P39).
- **2026-12-02 ("option A"):** a strict record condition in step 1 (a candidate must be higher than every
  maximum before it). It replaced the statement of 2026-11-27 on SNOOPY ("Beim Snoopy wäre es der zweite
  niedrigere Punkt."). The template alone took a lower maximum behind a higher one in three cases, and
  each left masses without a stall speed, because IPOPT, whose window of α holds both maxima, ends on the
  higher one and the postcondition refused it: SPIRIT_100 with 30° landing flap (the maximum 1.487 at
  6.75°, a bump 1.356 at 10.75° inside the descent behind it), BF109_E between 0.257 and 0.288 kg, and
  P39 at 0.74 times its mass.
- **2026-12-07:** the recovery condition replaces the record condition, and the window of the solve
  starts at the dip behind a higher hump. "Bei dem Bild 3, würde ich den Stall auf das zweite Maximum
  legen." — "Genau für den Fall haben wir ja die Schablonen-Methode eingeführt." Polar theory defines
  `C_L,max` as the highest maximum (Anderson §4.13, Sadraey §5.4.3); the double maximum of the fleet
  curves sits already in the 2D section polars at Reynolds numbers of 5·10⁴ to 10⁵ (a laminar separation
  bubble as NeuralFoil draws it, confidence 0.97 at the root, 0.80 in the outer dip). The maintainer
  chose the maximum before the crash, which is also the conservative `V_S`. Prototyped on the fleet before
  (41 configurations, 0.5 to 2.5 times the mass): a share of the highest maximum (90–97 %) only moved the
  switch of SNOOPY and SUPER_TRIDENT to a higher mass, because the hump grows with the speed; the recovery
  separates the cases (SNOOPY 30–93 %, SUPER_TRIDENT 21–50 %, the SPIRIT_100 bump 0–19 %).

#### Measured on the reference fleet (2026-12-07, through the solver, casadi 3.8.2)

Five aircraft through `compute()` at sea level, 0.5 to 2.5 times the fleet mass in steps of 0.1
(21 masses each):

- **SNOOPY** has a value at every mass and stalls at the maximum before the crash throughout: 12.4° at
  0.5 times, 12.85° at fleet mass, 13.1° at 2.5 times; `C_L,max` 1.251 to 1.421. No switch to the front
  hump (under the record condition of 2026-12-02: 7.2° from 1.5 times on, and no value at 1.40 and 1.45
  times).
- **SUPER_TRIDENT** stalls at the maximum before the crash from 0.6 to 2.5 times: 13.0° to 14.6°,
  `C_L,max` 1.237 to 1.498 (2026-12-02: 9.3° from 1.8 times on, no value at 1.65 to 1.75 times). At 0.5
  times it has no value (`optimum_at_main_cl_peak` violated, the solve ends at 17.04°): the step 17° →
  13° at its lower edge, as under every rule so far.
- **SPIRIT_100 with 30° landing flap** has a value at every mass, on the maximum in front of the bump:
  `V_S` 4.701 m/s and `C_L,max` 1.485 at fleet mass (unchanged), `C_L,max` 1.451 to 1.509 over the range.
- **P39** has a value at every mass. It stalls at 17.2° and 17.1° at 0.5 and 0.6 times (`C_L,max` 1.261,
  1.267) and at 14.2° from 0.7 times on (1.284), moving steadily to 15.95° at 2.5 times. The switch lies
  **inside** the range now, between 0.6 and 0.7 times; under the record condition it lay between 0.36 and
  0.39 times. Its two maxima are a flat top 0.007 apart, and the rear one is a candidate as long as it
  climbs back 20 % of the shallow dip.
- **BF109_E** has a value at every mass. It stalls at 12.4° to 12.8° up to 0.7 times and at 11.0° from 0.8
  times on (`C_L,max` 1.186 → 1.235), moving steadily to 13.8° at 2.5 times. The switch lay between 0.61
  and 0.67 times under the record condition.

The masses between two tabulated ones were not measured; right at a switch the procedure may find no
value (#1484). The fleet-mass values of SNOOPY, SUPER_TRIDENT, P39 and BF109_E are unchanged.

Examples of the shapes in the fleet: a shoulder (AVISTAR_ELITE, SNOOPY at fleet mass); a ledge or a
bump in the descent, which is no candidate (EXTRA_300_EP: 1.130 at 13°, the ledge 1.087 at 14.5°, a
recovery of 4 %; SPIRIT_100 with landing flap, 0–19 %); a flat post-stall plateau higher than the stall
(WINDFREAK: the stall 0.860 at 9.5° falling to 0.744, the plateau 0.885 at 22° falling 0.011); a hump
higher than the maximum before the crash, to which the curve climbs back (SNOOPY above 1.5 times its
mass, 30–93 %; SUPER_TRIDENT, 21–50 %). The BRYAN case above is unchanged: its first peak (1.26 at 12°)
is the stall, not the 23° plateau (1.07).

### Further outputs

**Third output: `α_S`, the stall angle** (maintainer, 2026-10-14, D2) — the optimum α at the main
`C_L` peak, clean application. α is a decision variable of this optimisation, so the stall angle comes
from the nonlinear polar at the correct Reynolds number; a second producer would violate one authority
per quantity (ADR 0022).

**Second output: `C_L,max,stall`.** The lift coefficient at the optimum *is* the maximum
lift coefficient at the stall condition — exactly the quantity the precondition below
asks for, and exactly what A2 says its name must carry. It replaces `clmax-from-polar`,
which took a maximum over a velocity grid and so returned the value at the wrong speed.
One authority for C_L,max.

**Fourth output: `polar-stall`, the published sweep** (maintainer, 2026-10-14, D4). The α sweep that
brackets the main `C_L` peak (K32: sweep, then IPOPT restricted to the branch up to it) is **published**,
not only an internal step: the sampled whole-aircraft polar (α, `C_L`, `C_D`; the solver's drag, not
the parabola — ADR 0026) at the clean stall condition `V_S`, `n = 1`. Its `C_D` is the kernel's drag over
`q·S_ref`, `(D_profile + k_e,D0 · D_induced) / (q·S_ref)` (#1346, [[aerobuildup-evaluation]]); `C_L` is
AeroBuildup's. It carries no `C_m`: no formula reads one (removed with the static-margin probe, #1347). The bracketing sweeps read `C_L` only. [[stall-break]] reads it,
so the sweep must run far enough past the peak for that scan. Take-off, landing and inverted return their
sweeps without exposing them (`polar: null`), and their stall angle the same way (`alpha_s: null`): no
quantity nobody reads (architect, 2026-10-14).

**Verified** on a 1.5 kg trainer (NACA 2412, 1.4 m span): optimiser 8.4888 m/s at
alpha = 15.8°, C_L = 1.191; fixed-point iteration 8.4891 m/s after three sweeps —
0.004 % apart. The fleet comparison is the aero_kernel run of #1202 (BRYAN, JAGUAR; see Approval).

**Configuration bindings** (take-off, landing) are the same problem with the configured
aircraft inside the constraint — the flap is in the geometry, not a factor on C_L,max.
**If the geometry has flaps, they are used as constructed for that configuration; if it has
none, there is no configuration** (maintainer, 2026-10-02): the landing and take-off
stall speeds are then the clean stall speed — the same aircraft, not a fallback. The
multiplicative flap factor `C_L,max,cfg = f · C_L,max,clean` (`high-lift-clmax`) and its
`flap-clmax-factor` are deleted.

## ⚠️ Conflict

(a) TWO LIFT-BALANCE IMPLEMENTATIONS THAT DISAGREE ON DENSITY. flight_envelope_service:314 and analysis_service:524 both apply this law, but the first receives rho from a parameter defaulted to 1.225 that its only caller never passes, while the second uses rho at the requested altitude. Above sea level the same aircraft gets two stall speeds. Verified.

(b) NOT A CONFLICT — a declared cold start. operating_point_generator_service:346 sets V_S1 = max(3.0, V_cruise / 1.20) when the context carries no polar. The extraction called this a third law; it is not. It sets provenance = 'cold_start' (:351), and _stamp_stale_no_polar (:367, invoked at :1115) appends STALE_NO_POLAR to every target. It declares itself, as ADR 0020 requires. It needs renaming, not deciding — it is currently indistinguishable by name from a computed stall speed.

(c) THE REAL ONE — the configuration fallback. field_length_service:367-368 and operating_point_generator_service:355-356 substitute the clean V_S when the per-configuration value is absent, asserting C_L,max,LDG := C_L,max,clean. Seven lines earlier, at field_length_service:361, the same function multiplies C_L,max by up to 1.6 for that same configuration. One function assumes the flaps work and do not work at once; on the fallback branch the approach speed is up to 26 % too high while the landing distance is computed with the raised C_L,max. Verified.

The applications above dissolve (c) structurally rather than by correction: `stall-speed-landing` always exists and comes from this problem with the airplane in its landing configuration ([[airplane-landing]]); without flaps that configuration is the same aircraft, so it equals the clean stall speed by definition, not by a fallback (maintainer, 2026-10-14). (a) is **decided** (maintainer, 2026-10-24): the density is `air-density` from [[air-density-isa]] at the given altitude, as the canon binds it; the app's fixed 1.225 default is an Ist defect against the canon.

> Decided 2026-10-24 — no open conflict remains; the departures above are declared deviations of the legacy app.

## Inverted application — `C_L,min` (maintainer, 2026-10-14, D4)

The same problem at `n = −1` (inverted level flight, `L = −m·g`): its lift coefficient at the optimum is
the negative maximum lift coefficient [[inverted-max-lift-coefficient]], the mirror of `C_L,max,stall`.
It replaces the former formula entry `inverted-max-lift-coefficient`, which read the trough off a sampled
polar and would have been a second producer of the same quantity (A7, ADR 0022).

**Bracketing — K32 mirrored.** The α sweep runs to the **main negative-`C_L` trough** (the mirror of the rule above, below α = 0: of the local minima lower than every one before them, the one that matches the mirrored template best; maintainer 2026-11-27, 2026-12-01 and 2026-12-02, #1423) before IPOPT, and
`α` is restricted to that branch. The trough must lie strictly inside the sampled range: the default
sweep starts at −15°, and a cambered section can stall inverted beyond that; a range chosen for the
upright polar is not automatically sufficient for the inverted one (postcondition
`alpha_range_past_inverted_stall`). If the trough sits on the boundary, there is **no value** — a
boundary sample is never passed off as `C_L,min` (ADR 0020). Two sweeps for two named conditions are not
two authorities for one polar.

**What it replaced, and why (decided 2026-09-30).** `C_L,min = −0.8 · C_L,max` is gone, for two reasons,
either sufficient. *No source:* searched Scholz, Sadraey, Anderson, Lennon, the RC-Network Wiki and
rcplanedesigner; 14 CFR 23.337 fixes a negative **load factor**, not a negative lift coefficient, and
nothing gives −0.8 or any other fixed ratio. *No camber dependence:* a symmetric aerobatic section flies
inverted at nearly the same magnitude (ratio ≈ 1.0), a strongly cambered trainer or glider section far
below 0.8 — both inside 0.5–15 kg. The optimisation carries the camber, because the polar is computed
for **this** section.

**Naming (A2).** Like the positive branch, the value belongs to an evaluation condition and its
Reynolds number; the quantity name `inverted-max-lift-coefficient` does not carry it yet (finding,
STAND §10).

## Applications (4)

One law, bound differently. Each application is approved separately, **after** the formula.

| application | binds | produces | exists when | implementations |
|---|---|---|---|---|
| `clean` | `airplane` = [[airplane]], `rho` = [[air-density]] | [[stall-speed]] · [[max-lift-coefficient]] · [[angle-of-attack-stall]] · [[polar-stall]] | always | [[fe_v_stall]] · [[v-stall]] |
| `takeoff` | `airplane` = [[airplane-takeoff]], `rho` = [[air-density]] | [[stall-speed-takeoff]] · [[max-lift-coefficient-takeoff]] | always — without flaps equal to the clean stall speed | [[v-stall-to-fl]] |
| `landing` | `airplane` = [[airplane-landing]], `rho` = [[air-density]] | [[stall-speed-landing]] · [[max-lift-coefficient-landing]] | always — without flaps equal to the clean stall speed | [[v-stall-ldg-fl]] |
| `inverted` | `n` = −1, `rho` = [[air-density]] | [[inverted-max-lift-coefficient]] | always | — |

Since the rebuild of 2026-10-01 `C_L,max` is an output of the problem, so the applications bind
the **configured airplane** ([[airplane-configuration]]), not a `C_L,max` (#1181, architect
2026-10-14). Take-off and landing are **configurations, not flight phases**: their stall speeds always
exist and feed the speeds that use them — approach and touchdown from `V_S0`, take-off from `V_S,TO`;
without flaps the configured airplane is the same aircraft, so they equal the clean stall speed
(maintainer, 2026-10-14).

## Preconditions on the bindings

The formula is exact. These are the conditions its **inputs** must satisfy for an
application of it to mean what it claims. A violated precondition is a defect of the
path, not of the law.

### `cl_max` — ⚪ (a postcondition since #1181: `cl_max` is an output of the problem)

**Requirement.** Evaluated at the Reynolds number of the stall condition itself, not at cruise and not from a 2D table at Re ~ 1e6.

**Why it decides the answer.** C_L,max is a function of Reynolds number, steeply so in the model range: at low Re the boundary layer stays laminar further aft, separates against the adverse gradient and forms a laminar separation bubble that caps the suction peak. Lennon (Basics of R/C Model Aircraft Design, ch. 1-3) documents NACA 0012 falling from C_L,max 1.55 to 0.83 across the model Re range, with the stall angle dropping 17 deg to 10 deg. Since V_S ~ C_L,max^-0.5, the binding decides the answer.

**Consequence.** V_stall is therefore an IMPLICIT equation at model scale: V_S depends on C_L,max(Re) and Re depends on V_S. (Ist finding; resolved in the Soll by the optimisation above, which carries the Reynolds coupling inside the constraint — no fixed point needed.)

**In the code.** _fine_sweep_cl_max (app/services/assumption_compute_service.py:1141-1209) sweeps a velocity x alpha grid from v_stall_approx = max(v_cruise*0.5, 3.0) to v_max and then takes cl_max = float(np.max(cl_arr)) — the maximum over ALL velocities. AeroBuildup gets its section data from NeuralFoil, which IS Reynolds dependent, so the low-speed samples genuinely carry a lower C_L. Taking the max picks the FASTEST sample and uses it to compute the speed at the SLOWEST point of the envelope.

**Direction.** UNSAFE — C_L,max too high, so V_stall is reported too low: the aircraft stalls sooner than the app says.

**Also.** MEASURED across the fleet, 2026-08-18 (scripts/measure_clmax_reynolds_spread.py, 26 aircraft): every single spread is POSITIVE — the reported stall speed is always the low one. Median 2.9 %, maximum 33.2 %, above the 2 % tolerance in 20 of 26.

The governing factor is whether the velocity grid brackets the stall point. Within the 0.5-15 kg class (18 measurements): where it brackets (7), median +2.3 %, worst +4.2 %; where it does not (11), median +4.2 %, worst +33.2 %.

And it misses often because the lower bound is not a property of the aircraft: grid_lo = max(v_cruise*0.5, 3.0) evaluated to 9.00 m/s for EVERY aircraft measured, i.e. the default cruise speed of 18 m/s. A slow model — saal_flug stalls at 3.7 m/s, negatiV at 8.2 m/s — has its stall point entirely outside the sampled range.

**Test that settles it.** Sweep C_L,max(V) instead of max-over-all and compare the value at the low end of the range against the high end. If they diverge, the fixed-point iteration is required; if they do not, today's simplification is evidenced rather than assumed.

### `rho` — guaranteed by the binding (#1201); no precondition

**Requirement.** The density of the altitude the speed is evaluated at.

**Soll.** `rho`, `mu` and `a` are bound to [[air-density]], [[dynamic-viscosity]] and
[[speed-of-sound]], whose one producer is [[air-density-isa]] at the one [[altitude]]; a caller cannot
supply a derived quantity (`not_an_input`, aero_kernel ARCHITECTURE §8.11). The requirement therefore
holds by construction and the former precondition `rho_at_evaluation_altitude` is deleted: a check that
can never fire is inert (ADR 0021). The Ist finding below is what the binding resolves.

**Why it decides the answer.** The V-n curve and the speed polar otherwise report two different stall speeds for one aircraft above sea level.

**In the code.** compute_vn_curve(rho: float = 1.225) — the only caller never passes rho (flight_envelope_service.py:288, :689).

**Direction.** The V-n envelope is always a sea-level result, silently.

## Implementations (8)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/stall_speed.py` | EXACT | 🟢 | one function for all four applications; the sweep, IPOPT and the re-sweep run in the OPT adapter (`ctx.solvers.opti.stall`, K32) in the bound air state |
| [[fe_v_stall]] | EXACT | 🟢 |  |
| [[v-stall]] | EXACT | 🟢 |  |
| [[vs_clean]] | DEVIATES | 🟢 | Cold-start branch abandons the lift balance entirely: V_S1 = max(3.0, V_cruise / min_speed |
| [[vs_ldg]] | DEVIATES | 🟢 | Does not compute V_S0. Reads a supplied v_s0_mps, else silently returns the clean V_S1 (C_ |
| [[vs_to]] | DEVIATES | 🟢 | Does not compute V_S,TO. Reads a supplied v_s_to_mps, else silently returns the clean V_S1 |
| [[v_stall_ldg]] | DEVIATES | 🟢 | Does not compute V_S0. Reads aircraft.v_s0_mps, else falls back to the clean v_stall -- wh |
| [[v_stall_to]] | DEVIATES | 🟢 | Does not compute V_S,TO. Reads aircraft.v_s_to_mps, else falls back to the clean v_stall,  |

## Approval

- [x] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [x] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [x] **Dimensions** — the check balances
- [x] **Implementations** — all agree, or each deviation is declared and justified
- [x] **Preconditions** — every binding condition holds, or the violation is ticketed
- [x] **Inputs approved** — no formula is approvable before its inputs are

> **The relation was approved** (Sadraey Eq. 4.30). **The method is approved too** (maintainer,
> 2026-10-24): the optimisation agreed with the former fixed-point iteration to 0.004 % on a 1.5 kg
> trainer (ANFORDERUNGEN §3.4.1, 2026-10-01), and the reference-fleet comparison is the aero_kernel run of
> #1202 (BRYAN V_S 5.2454 m/s, JAGUAR 6.2992 m/s; against the prototype's 5.2894 m/s for BRYAN the 0.8 %
> difference is the NeuralFoil model size, xlarge vs small) — regression, not validation against flight.
> This is the relation and the method the implementations are measured against.

> **Reopened for approval (2026-11-03, #1346).** Only the `C_D` column of the published polar `polar-stall`
> changed: it is now the kernel's drag (`D_profile + k_e,D0 · D_induced`) over `q·S_ref`, no longer AeroBuildup's
> `C_D`. `V_S`, `C_L,max`, `α_S`, the take-off, landing and inverted applications, the bracketing and the
> postconditions read lift only and are unchanged (their goldens did not move). The result carries **no**
> `induced_drag_viscous_factor_removed` notice: none of its values reads drag, and a notice on `V_S` and its
> subtree would declare a correction they do not carry (ADR 0020). The formula that reads the polar's `C_D`
> declares it (Soll: [[parabolic-polar-fit]] when implemented). The entry is back to `draft` because the
> computation of one of its outputs changed.

> **Approved again** (maintainer, 2026-11-07) with the kernel's drag in the `C_D` column of `polar-stall` (#1346)
> and no `C_m` column (#1347). Reference value since the canopy merge (#1355, PR #1361): BRYAN `V_S` 5.2638 m/s,
> `C_L,max` 1.2461 (before 5.2454 m/s, 1.2548; +0.35 %, the canopy `Haube` merged into the fuselage); regression,
> not validation against flight.
