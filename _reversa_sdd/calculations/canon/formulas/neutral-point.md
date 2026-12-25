---
canon: neutral-point
entry: formula
kind: procedure
uncertainty: interval
tool: AVL
shape: law
status: approved
output: neutral-point
source_status: SOURCED
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/sourced
  - dim/procedural
  - shape/law
  - kind/procedure
  - status/approved
inputs:
  airplane: airplane
  m: aircraft-mass
  g: gravity
  rho: air-density
  v_md: minimum-drag-speed
  eta_h: tail-efficiency
outputs: {x_np: neutral-point}
worlds: [textbook, pappas, avl]
worlds_by_fact:
  fact: has_horizontal_tail
  when_true: [textbook, pappas, avl]
  when_false: [textbook, avl]
---

# Neutral point of the airplane — an interval over method worlds (A11)

**Canonical form**

```
tail:            the horizontal tail (S_h, AR_h), or the V-tail as S_h,eff = sum_i S_i*cos^2(nu_i), AR_h = b_true^2/S_true  (#1208)
world textbook:  x_NP = (S_w*x_ac,w + K*S_h*x_ac,h) / (S_w + K*S_h),  K = eta*(1 - 4/(AR_w+2)) * [AR_h/(AR_h+2)]/[AR_w/(AR_w+2)],  eta = eta_h
world Pappas:    the same barycentre with K = (1 - 3.24/AR_w) * [1/(1+2/AR_h)]/[1/(1+2/AR_w)]
world AVL:       solve for alpha at V_md:  L = m*g;   x_NP := AVL(airplane, alpha).Xnp   (CLAF by ASB's thickness rule)

tailless (no horizontal_tail, no v_tail; has_horizontal_tail false — #1206, ADR 0031, ADR 0032):
world textbook:     x_NP = x_le,MAC,w + 0.25*c_MAC,w                        (the barycentre without a tail)
world AVL:          as above
x_NP := [ min over worlds, max over worlds ]          (an interval, no core — A11)
```

**Produces** [[neutral-point]]  ·  **from** [[airplane]] · [[aircraft-mass]] · [[gravity]] · [[air-density]] · [[minimum-drag-speed]] · [[tail-efficiency]]

**Kind: a procedure with declared uncertainty (A11, maintainer 2026-10-03).** No single method captures
the physics at Re 30k–300k (`scripts/canon_checks/reference_fleet/NP_NIEDRIGE_RE.md`). The neutral point
is therefore the **interval** spanned by the accepted methods (three for a tailed aircraft, two for a tailless one), each a self-consistent *world* that is
carried through the whole downstream chain (A11 rule 4). One entry, one producer (ADR 0022, ADR 0027).

- **Textbook world:** the barycentre form is the exact form of `h_n = h_ac + eta*V̄_H*(a_h/a)*(1 - de/da)`
  with `K = eta*(a_h/a_w)*(1 - de/da)`, surface lift slopes `a_w`, `a_h` `= 2 pi AR/(AR+2)`, downwash `de/da = 2 a_w/(pi AR_w)`;
  the `a` in `h_n` is the lift slope of the whole airplane, `a = a_w*(1 + K*S_h/S_w)`, and only with it is the barycentre exact
  (**derived from** Sadraey Eq. 6.67, §6.7.12 — the barycentre is a rearrangement, not the printed form);
  `eta` is the input [[tail-efficiency]] (`eta_h`, default **0.65**, `basis: start`; Lennon, *Basics of
  R/C Model Aircraft Design* Ch. 7/8, conventional tail near the wing wake 0.65; Sadraey Eq. 6.28 §6.2.1 gives
  0.85–0.95 conventional and 1 for a T-tail, full-scale; maintainer decision 2026-10-24, #1205). It is **not
  checked at RC Reynolds number (ADR 0028)**: the wing wake is thicker at low Re, unquantified. Pappas and AVL
  are unchanged: they imply `eta = 1`, so part of the textbook–Pappas gap is the choice of `eta_h`.
  Aerodynamic centres at 25 % of each surface's MAC.
- **Geometry of the textbook and Pappas worlds (maintainer 2026-10-25, #1253).** Area, aspect ratio and MAC of
  the main wing and of the horizontal tail are AeroSandbox's: `Wing.area(type="planform", include_centerline_distance=True)`,
  `AR = b²/S` with `b = Wing.span(type="yz", include_centerline_distance=True)`, and `Wing.mean_aerodynamic_chord()`
  (#1262: the flags are set in code, for both surfaces: each is a mirrored surface carried through the fuselage
  to the centreline, as the reference wing is, and for a root on y = 0 the flag changes nothing); the leading edge of the MAC is
  `x_le,MAC = x_AC − 0.25·c_MAC` with `x_AC` from `Wing.aerodynamic_center()` (the same MAC definition), so the
  surface's aerodynamic centre is ASB's. The same route as [[airplane-geometry]] (one producer, ADR 0022); the
  kernel's earlier own integration of the sections is gone. Quote: "Um ASB-konform zu sein, rechnen wir aus dem
  ASB-Wert entsprechend zurück."
- **Pappas world:** Dean Pappas, "If It Flies", *Model Aviation* 10/2009 (after von Mises/Prager/Kuerti),
  verbatim barycentre with downwash factor `1 - 3.24/AR_w` and aspect-ratio correction `1/(1 + 2/AR)`.
- **AVL world:** vortex lattice with the wing's downwash at the tail; Drela's CLAF thickness rule as
  written by AeroSandbox.

**Mach 0.** All worlds are evaluated incompressible, Mach 0: the RC/UAV regime has M ≤ 0.3
(ADR 0028), and the regime warnings inherited from [[minimum-drag-speed]] cover the Mach band.

**V-tail (maintainer decision 2026-10-27, #1208, option (a)).** In the textbook and Pappas worlds a V-tail
counts as the horizontal tail. Per panel `i` (a segment between two neighbouring sections of the V-tail),
`nu_i` is the panel's angle to the horizontal, `tan(nu_i) = dz_i/dy_i` of its leading-edge line:

- **effective area** `S_h,eff = sum_i S_i cos^2(nu_i)`, with `S_i` the true area of the panel (not its
  projection); this replaces `S_h` in the barycentre. The same `cos^2` share is the area of
  [[horizontal-tail-volume]], and the fin share `sum_i S_i sin^2(nu_i)` of [[vertical-tail-volume]] is its
  complement: the two shares add up to the true area `S_true = sum_i S_i`;
- **lift slope `a_h`** from the true panel aspect ratio `AR_h = b_true^2 / S_true` with `b_true` the summed y-z
  lengths of the panels (`Wing.span(type="yz")` of each panel) and `S_true` the summed true areas: the slope of the
  panel is a property of the panel, not of its projection. The old projection (`S cos(nu)`, `AR cos(nu)`) has no
  source and is dropped;
- **aerodynamic centre** of the tail: the V-tail's quarter-chord MAC from AeroSandbox `Wing.aerodynamic_center()`,
  the same route as a horizontal tail (one producer, ADR 0022); `c_MAC` is `Wing.mean_aerodynamic_chord()`.

*Where the values come from.* AeroSandbox gives the panel's true planform area
(`Wing.area(type="planform", include_centerline_distance=False)`), the y-z span (`Wing.span(type="yz",
include_centerline_distance=False)`), the MAC and the aerodynamic centre, every flag passed in code. ASB has no
panel-angle accessor, so `nu_i` comes from the geometry sections (`xyz_le` of the two sections of the panel);
`cos^2(nu_i) = dy_i^2 / (dy_i^2 + dz_i^2)`. Each panel is measured as a wing of its own two sections, and the **root is carried to the centreline at its
angle** (maintainer decision 2026-10-28, #1208, option (a)): for a mirrored V-tail whose root section is off `y = 0`
an extension panel from the centreline to the root, with the root chord and the angle `nu` of the first panel,
counts like every other panel, in `S_h,eff`, in the fin share and in the true-panel aspect ratio. This is the
convention of the horizontal tail and of the reference wing (#1262, a surface carried through the fuselage), so
`nu -> 0` reproduces the horizontal tail exactly (area, span, aspect ratio; tested against the horizontal-tail
path in the fast tier and against AeroSandbox in the aero tier). The aspect ratio is the **developed** one of the
panel pair laid flat, `AR_h = (total developed span)^2 / S_true` with both halves and the extension summed.
The **AVL world** takes the real geometry (the panels at their `y` and `z`, mirrored); nothing is projected there.

*Source — derived and approved.* 🟢 The V-tail rule is **derived in `derivations/vtail_equivalence.pdf`** (source
`derivations/vtail_equivalence.tex`; approved by the maintainer 2026-10-28, #1208): `cos^2(nu)` / `sin^2(nu)` are
exact in linear theory, and one lift slope of the developed pair is assumed (in reality `a_anti < a_sym`, the
interference NACA 823 measured). The equivalence itself is the *simplified vee-tail theory* of Purser and Campbell,
NACA Report 823 (1945), which Drela's *Design Rules* uses; that report is **not in the expert vaults searched**
(aerodynamics-expert, aircraft-design-scholz, rc-aircraft-designer), so no printed equation or figure number is
quoted and none was checked against the print. In short: a panel at the angle `nu` meets the flow with the angle of
attack `alpha cos(nu)` normal to it, and the lift is the vertical component of the normal force, so
`L = a_panel S alpha cos(nu) cos(nu) = a_panel S cos^2(nu) alpha`; the lift slope `a_panel` is that of the panel's own
(developed) aspect ratio. The side force is the same argument with `sin^2(nu)`. The barycentre then uses
`a_h S_h,eff` in place of `a_h S_h`. The factors are exact in linear theory: one `cos` from the projection of the
incidence, one from the projection of the force; the cross terms cancel for a mirror-symmetric pair. The assumption
is one lift slope for pitch and for sideslip; in reality the antisymmetric slope is below the symmetric one, so the
fin share is the optimistic one. The ruddervator **control** power carries a single `cos(nu)` / `sin(nu)`, not the
square (nothing computes it today; relevant for a future control-power entry). The share check
`S_h,eff + S_v,eff = S_true` holds for every `nu` (tested).

**Tailless aircraft (maintainer decision 2026-12-24, #1206; ADR 0031; AeroBuildup world dropped 2026-12-25, #1559, ADR 0032).** One `main_wing` and **no** `horizontal_tail`
or `v_tail`, with any `vertical_tail` (centre fin, tip fins) and `winglet` surfaces: a flying wing or a plank. The world
set is chosen from the geometry fact `has_horizontal_tail` before the run (`worlds_by_fact`); for a tailless aircraft it
is false, and the worlds are:

| World | Method | Source |
|---|---|---|
| `textbook` | quarter point of the main wing's MAC, `x_le,MAC + 0.25 c_MAC`, from the same AeroSandbox route as the tailed worlds (`Wing.aerodynamic_center()`, `Wing.mean_aerodynamic_chord()`, #1253) — the barycentre with no tail | Scholz 07_WingDesign §7.1; Sadraey §11.4 |
| `avl` | AVL at `C_L = m g / (q S_ref)`, as for tailed aircraft | AVL primer; lifting surface |

`pappas` has no meaning without a tail and is not a world there. **AeroBuildup is not a world either** (maintainer
2026-12-25, #1559, ADR 0032, amending ADR 0031 which had admitted it on #1206): its `x_np` from the stability
derivatives depends on the moment reference point `xyz_ref` (WINDFREAK 0.33419–0.33588 m for three reference points)
and on the flight condition (ME_163B +11.2 mm = 3.4 % MAC from a mass change alone, textbook unchanged, AVL +0.8 mm),
AeroBuildup has no wing-to-tail interaction at all (AeroSandbox 4.2.9, `aero_buildup.py:261-270`), and on
LITTLE_PLANK_III it put the neutral point 3.25 % MAC ahead of the designer's flown CG mark. The interval of a tailless
aircraft is therefore spanned by two worlds; ADR 0027 needs no third (one remaining world is an interval of width
zero, point 8), and the interval stays a lower bound of the true uncertainty. Measured on the two flying plan models
(#1206): VOODOO (swept, pointed tip) AVL 22–23 % MAC, quarter point 25 %; WINDFREAK (plank) AVL 23.4 %, quarter
point 25 %. **Winglets and fins** enter only through the real geometry AVL models (AVL meshes every surface; the
textbook world takes the main wing alone); no own contribution is computed or claimed.
`fuselage_not_modelled` is declared in every world, tailless included. **Not in this entry** (named by the expert pass,
own tickets when needed): trim as a flyability condition (`C_m0` at the design lift coefficient, reflex, sweep with
washout), the static-margin target for tailless aircraft, and the contribution of winglets and pods.

**Refused configurations.** The worlds cover **one main wing with one pitch surface**, a horizontal tail or a V-tail,
or with **none** (tailless, above), any fins and winglets in both. Canard and tandem layouts, and a layout with more
than one pitch surface (a horizontal tail and a V-tail, two V-tails), are `unsupported_configuration`, decided from
`surface_type` (#1187), never from the planform; open in #1207 (canard, tandem).

**Not used:** AeroBuildup for an aircraft with a horizontal tail or V-tail (no wing–tail downwash, about 10 % MAC aft — GH #1154), and for a tailless one (`x_np` depends on `xyz_ref` and on the flight condition — GH #1559, ADR 0032); the flat rules with a
fixed tail weight (rcplanedesigner K = 0.5 and −5 % MAC, Harding, Krauss), because they ignore aspect
ratio and miss by 5–11 % MAC on the reference fleet; Lennon's fixed 35 %.

**Not validated (A11 rule 5).** The interval is a **lower bound** of the true uncertainty: all
worlds share blind spots, above all the fuselage (only rcplanedesigner's flat −5 % and Lennon's "up to
15 %" are sourced; Raymer's formula is unchecked). A validation margin needs flown CGs of the reference
fleet. **No fuselage in any world** (maintainer, 2026-10-23, #1203; decided 2026-10-24, #1205): the kernel
models none, deliberately (KISS), and every result carries the declared warning `fuselage_not_modelled`
(`notice`, a declared simplification, ADR 0020). A fuselage moves the neutral point forward, typically by
a few percent MAC, so the interval is biased aft and the computed static margin is optimistic; the warning
says so and advises choosing the CG rather forward for the first flight. **It claims no number**
(maintainer 2026-11-05, #1347): the comparison of 2026-11-04 on #1347 gave a fuselage effect of 2–11 % MAC
with AVL bodies and 0.4–11 % with AeroBuildup, and the models disagree per aircraft, so no figure is
reliable; for an RC aircraft the CG is set in flight, so the question is not investigated further. Earlier
estimate, kept for the record (superseded as a stated magnitude): USAF DATCOM 1978 §4.2.2.1 Method 1 (Multhopp,
Eq. 4.2.2.1-a; Hoak et al., AFWAL-TR-83-3048, DTIC ADB072483, printed pp. 4.2.2.1-1 to -4) gives about
1.5–2.1 % MAC forward for BRYAN and 0.7–1.0 % for JAGUAR, inside Sadraey's "about ±5 % c̄" (§6.2.1
footnote). That is smaller than the spread of the tailed worlds and outweighed by the η default 0.65
(3–5 % MAC forward against 0.9). It is larger for a fat fuselage or a long nose, hence the warning.
DATCOM Method 1 is a possible later extension, not scheduled.
Reference fleet (np_methods.py): BRYAN [32.9, 36.9] % MAC, e-Hawk [48.8, 52.9] % MAC.

**Source.** 🟢 derived from Sadraey Eq. 6.67, §6.7.12 (textbook); η from Lennon Ch. 7/8 and Sadraey Eq. 6.28, §6.2.1; Pappas, *Model Aviation* 10/2009; Drela, AVL. Review of the
uncertainty procedure: `reference_fleet/UNSCHAERFE_PRUEFUNG.md`.

**Validity in the RC/UAV regime (ADR 0028).** All worlds are evaluated incompressible (Mach ≤ 0.3). The textbook world's tail efficiency is the input [[tail-efficiency]] (default 0.65 from Lennon, *Basics of R/C Model Aircraft Design*, Ch. 7/8, for a conventional tail near the wing wake); Sadraey's 0.85–0.95 conventional and 1 for a T-tail (Eq. 6.28, §6.2.1, p. 276) are full-scale practice and state no Reynolds number. Lower efficiency moves the neutral point forward. At low Re the wing's laminar separation and transition (Anderson §20.3.2) can thicken its wake and change the downwash at the tail [no source for the magnitude]. The lift slopes `2πAR/(AR+2)` assume a 2π section slope, which falls at low Re (Anderson §20.3.2, qualitative); the smaller-chord tail, at lower Re, is affected more [no source]. The fuselage is not modelled by decision (above, #1205), declared as `fuselage_not_modelled`.

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/neutral_point.py` | EXACT | 🟢 | the world set is chosen by `has_horizontal_tail` before the run (ADR 0031, `graph.Subtree.for_facts`); tailless: textbook = the main wing's quarter-chord MAC point from the GEO adapter, and AVL (#1206; no AeroBuildup world since #1559, ADR 0032); tailed: textbook (with the input `eta_h`) and Pappas barycentres as written, with the surfaces measured by the GEO adapter (AeroSandbox, `aero_kernel/solvers/geometry.py`); a `v_tail` surface comes back from the adapter as `S_h,eff`, the true panel aspect ratio and ASB's MAC and aerodynamic centre (`asb_airplane._v_tail_surface`, #1208); the AVL world calls the AVL adapter at C_L = m·g/(q·S_ref); every world declares `fuselage_not_modelled`; the interval over the worlds is formed by the engine (A11) |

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

> **Approved** (maintainer, 2026-10-25): the neutral point as an interval over the textbook (Sadraey Eq. 6.67,
> η_h a sourced starting value 0.65, Lennon), Pappas and AVL worlds, the surfaces' geometry from AeroSandbox
> (#1253, #1262); fuselage not modelled (#1205, DATCOM ≈ 1–2 % MAC); the interval is a lower bound of the
> uncertainty, not validated (A11 rule 5); conventional tails, and the V-tail added by the maintainer decisions of
> 2026-10-27 and 2026-10-28 (#1208: S_h,eff = Σ S_i cos²ν_i with the root carried to the centreline, developed panel aspect ratio, AVL real geometry); tailless/canard/tandem
> post-MVP (tailless added 2026-12-24, below). "Mit nur 4–8 mm Abweichung ist das Intervall nicht so riesig. Am Ende wird er ja erflogen, und so
> hat man schon einen guten Startwert."
>
> **Tailless aircraft** (maintainer 2026-12-24, #1206, ADR 0031): flying wings are in scope; the world set textbook
> (quarter point of the MAC), AeroBuildup and AVL, chosen by `has_horizontal_tail` false; Pappas is not a world there.
> Recorded under the existing approval, as the V-tail of 2026-10-27/28 was.
>
> **AeroBuildup dropped for tailless aircraft** (maintainer 2026-12-25, #1559, "2 ok", ADR 0032): the tailless worlds
> are textbook and AVL. Recorded under the existing approval.
