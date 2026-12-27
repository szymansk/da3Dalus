---
canon: control-surface-hinge-moments
entry: formula
kind: procedure
tool: AVL
shape: law
status: approved
output: hinge-moment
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
  n_load: load-factor
  rho: air-density
  v: flight-speed
  mu: dynamic-viscosity
  a: speed-of-sound
  delta: null
  role: null
outputs: {h: hinge-moment}
applications:
  - id: aileron
    bind: {delta: aileron-deflection, role: {const: 1, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_aileron
  - id: elevator_up
    bind: {delta: elevator-deflection-up, role: {const: 2, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_elevator
  - id: elevator_down
    bind: {delta: elevator-deflection-down, role: {const: 2, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_elevator
  - id: rudder
    bind: {delta: rudder-deflection, role: {const: 3, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_rudder
  - id: flap_takeoff
    bind: {delta: flap-deflection-takeoff, role: {const: 4, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_flap
  - id: flap_landing
    bind: {delta: flap-deflection-landing, role: {const: 4, source: "role code of this entry: 1 aileron, 2 elevator, 3 rudder, 4 flap (Roles by function, below); the application names the role it evaluates"}}
    when: has_flap
---

# Hinge moment of every control surface at its role's deflection

**Canonical form**

```
for each applicable application (role r, deflection delta = the role's input):
  solve for alpha at V:   L = n * m * g               (AVL: A C CL,  CL = 2 n m g / (rho V^2 S_ref))
                          pitch NOT trimmed — only this role's surfaces are deflected, by delta
  every surface s acting in role r is its own AVL control at gain 1 (internal name; key `<wing>.<device>[_left|_right]`)
  C_hinge,s := AVL(airplane, V, alpha, delta).HM      (deflection sign per role: table below)
  if s turns about an axis ahead of a leading edge (a negative hinge, format version 6, gh-1544):
    C_hinge,s += -sum_j( dx_j * (h . s_j) * N_j ) / (S_ref * c_ref)     (strips j of s; see below)
  H[s][r]   = q * S_ref * c_ref * C_hinge,s,      q = 0.5 * rho * V^2
hinge-moment = { s: { application id: H } }  — the union over the applicable applications
            (positive: aerodynamic moment in the +deflection sense, right-hand rule about the hinge vector)
```
**Produces** [[hinge-moment]]  ·  **from** [[airplane]] · [[aircraft-mass]] · [[gravity]] · [[load-factor]] · [[air-density]] · [[dynamic-viscosity]] · [[speed-of-sound]] · [[flight-speed]] · [[aileron-deflection]] · [[elevator-deflection-up]] · [[elevator-deflection-down]] · [[rudder-deflection]] · [[flap-deflection-takeoff]] · [[flap-deflection-landing]]

**Kind: a procedure — one AVL solution per role, read at every hinge.** Maintainer decisions
2026-10-19 (#1174): the construction side sizes servos from it. The output is **one quantity with one
value per control surface** (type `per_control_surface`), keyed by `<wing>.<device>[_left|_right]`
(Surface keys, below): left and right separate, twin fins separate; a dual-role surface gets one value per role. Every application
binds its role's existing deflection input and contributes the entries of its surfaces; the quantity is
the union of the applicable applications. A role without surfaces makes its application not
applicable (`when`); when no application applies, the quantity is not applicable (README `when` rule).
The operating point — speed and load factor — is the caller's: which point a servo is sized for (`V_D`,
`V_max`, full throw) is an evaluation decision (A10). `n_load` is not inert: it sets the lift the solve
balances and so the angle of attack, which enters the hinge moment through `C_hα`. No design load
factor and no safety factor is applied here.

**Roles by function.** A surface counts in the role it acts in: aileron — `aileron`, `flaperon`,
`elevon`; elevator — `elevator`, `elevon`, `ruddervator`, `stabilator`; rudder — `rudder`, `ruddervator`; flap —
`flap`, `flaperon`. A dual-role surface is evaluated once per role, with only that role's deflection
applied. **A stabilator** (all-moving tail, role `stabilator`) acts as an elevator: it is driven by the
elevator applications (`elevator_up`, `elevator_down`), with the elevator's sign convention (both halves
`+δ_e`, trailing edge down positive), and its result is keyed like every other device. Its axis is the one
the document gives — ahead of the leading edge for a negative hinge, at it for 0. The earlier exclusion
("a stabilator has no hinge in AVL's sense", #1174) predates geometry format version 6, which gives an
all-moving surface its real axis (gh-1544). Decision: da3Dalus agent 2026-12-24, gh-1561 (scope delegated
by the maintainer). It holds for this formula only: no other canon formula reads the elevator role today
(the `has_elevator` term is read by this entry's applications alone); a trim or CG-envelope formula that
reads it later decides for itself. Since gh-1619 (2026-12-27) [[elevator-trim]] reads the elevator role too and decided the same: a stabilator is the pitch control. A device whose hinge is at 0 of the chord on some or every rib (a rudder over the whole chord above the fin, a horn-balanced elevator) is covered: the section turns as a whole and `H` is the moment about its leading edge (gh-1541). A negative hinge (geometry format version 6, gh-1544) is a section that turns as a whole about an axis `|hinge|` chords ahead of its leading edge (a rudder above the fin, a stabilator-like all-moving surface, a pendulum rudder): `H` is the moment about that real axis, which must be one straight line through all ribs of the device (`hinge_axis_kinked` otherwise, rule `hinge-moment-axis-straight`); a device hinged inside the chord on the fin and all-moving above it is one device on one axis. A hinge at exactly 0 on a device without a negative value is declared (`hinge_axis_at_leading_edge_assumed`, notice, one per device): a document before version 6 cannot say whether the real axis lies ahead, and then `H` is an underestimate. **A control that tapers to zero chord at a rib** (gh-1561): a hinge of exactly 1 at the first or the
last rib of a device says that the hinge line meets the trailing edge there and the control chord is
zero, while the wing chord is normal (a rudder or an elevator that ends in a rounded tip). It is covered:
the tapering strip is part of the control. A hinge above 1 is no chord position, a device with the hinge at
1 on every rib has no control chord anywhere, and a hinge at 1 on a rib inside a device makes it two
surfaces that touch at a point: these are refused (`hinge_outside_chord`, the message says which case).

**Deflection sign per role.** The axes follow the geometry: a dual-role surface combines a symmetric
and an antisymmetric axis on one surface (`app/schemas/aeroplaneschema.py:42-48`). Positive is the
`+deflection` sense on each side as the per-side AVL model below orients it: for aileron, elevator
and flap surfaces trailing edge down on the right and on the left half alike; each side's `H` is
reported in that sense.

| role | deflection applied | dual-role surfaces in this role |
|---|---|---|
| aileron | antisymmetric: right `−δ_a` (trailing edge up), left `+δ_a` (trailing edge down) — a positive δ_a commands a roll to the right, as [[aileron-deflection]] defines (±δ_a) | elevon, flaperon — antisymmetric |
| elevator | symmetric: both sides `+δ_e` | elevon, ruddervator — symmetric |
| rudder | every fin `+δ_r` | ruddervator — antisymmetric |
| flap | symmetric: both sides `+δ_f` | flaperon — symmetric |

*Remark (implementation, #1399).* The rows above fix no sense for a positive rudder command. The kernel takes
`+δ_r` as a rudder to the right (yaw to the right): on a fin the trailing edge towards +y of the AVL frame, on
a V-tail the right panel trailing edge down and the left one up, on a mirrored fin pair the stored fin towards
+y and its image towards +y as well. Each side's `H` is reported in the sense of a positive deflection of that
side: trailing edge down on a surface that spreads in y, trailing edge towards +y on one that stands up (the
image of a mirrored fin: towards −y). The sense is an open decision for the maintainer (#1399); the other way costs one sign.

**Surface keys.** The output key of a surface is `<wing>.<device>[_left|_right]` (maintainer,
2026-10-19): the wing's name, which is required and unique; the device's `name` from the geometry —
derived exactly as the geometry format derives it when omitted (from `role` or `label`,
`TrailingEdgeDevice.name`); and `_left` / `_right` for a mirrored device, e.g.
`Seitenleitwerk_links.rudder`. Twin fins are separate devices. The key has no length limit. Two
surfaces with the same key are an invalid input (`invalid_input`). The keys are **not** tied to the
mixing names of #955.

AVL's `HM` gives one coefficient per **control name**, summing all surfaces that share it
(`aero.f:411-420`, `amake.f:545-549`), and a control name is `CHARACTER*16` (`DNAME`,
`Avl/src/AVL.INC:58`). The kernel therefore gives each surface its own control at gain 1 under a
short internal name (`c01`, `c02`, …) when it builds the AVL input, and maps each `HM` entry back to
the surface key. The internal name never appears in a result (ADR 0019). This is part of the
procedure, not an input.

**Per-side AVL model.** `YDUPLICATE` cannot give per-side values: the image surface keeps the same
control index, so `HM` sums both sides (`amake.f:812-822`), and AVL negates the hinge vector's
y-component and multiplies the image's deflection by `SgnDup` (`amake.f:863-865`, `avl_doc:755-757`).
The kernel therefore writes **every left half as its own explicit `SURFACE`**, without
`YDUPLICATE`, with its own internal control per device. Its sections run left → right like every
AVL surface (`avl_doc:615-625`), i.e. **tip → root** on a left half. The left hinge vector is
oriented so that `+δ` has the same physical sense as on the right — the mirror image of the right
side's sense, for aileron, elevator and flap trailing edge down (`+` rotation about the hinge vector by
the right-hand rule, `avl_doc:752-753`). Each side's `H` is reported in that sense, and the deflection
sign table above refers to it (aileron, for a positive δ_a: the right half gets `−δ_a`, i.e. trailing edge up, the left half `+δ_a`, trailing edge down). This
AVL model differs on purpose from [[spanwise-loads]], which requires `YDUPLICATE` with the sections
root → tip so that `VM` integrates from the tip; the two procedures build separate AVL inputs.

**Pitch untrimmed, declared (ADR 0020).** α comes from `L = n·m·g` alone; no other control trims the
pitching moment (maintainer, 2026-10-19). The hinge moment is that of the deflected surface at that α,
not of a trimmed flight state.

**What AVL returns (avl-advisor).** `C_hinge` is referred to `S_ref·c_ref` (not to the surface's own
area and chord); positive is the aerodynamic moment in the +deflection sense (`avl_doc:752-753`); for
an elevator with hinge vector `(0,1,0)` + is trailing edge down, so a restoring load gives
`C_hinge < 0`. `H = q·S_ref·c_ref·C_hinge` holds because each surface is one control at gain 1. `HM`
excludes trailing-leg and viscous forces (`aero.f:621-640, 719-725`). A converged `X` run is required.
The moment reference `Xref` is the AVL file's reference point, a procedure detail: α comes from the
`C_L` constraint and there are no rates, so `Xref` only moves the reference of the overall pitching
moment and does not change a hinge moment — the CG is no input (ADR 0021). No pull-up pitch rate is
modelled.
The control surface must be resolved by the chordwise panels — best modelled as its own `SURFACE`
(`avl_doc:1110-1119`).

**An axis ahead of the leading edge (gh-1544, avl-advisor and the AVL source).** AVL cannot place a
hinge ahead of the leading edge: `Xhinge < 0` is a leading-edge control (`amake.f:420-427`). Such a
station is given `Xhinge = 0` (the whole chord turns, `amake.f:418-423`) and the **hinge vector of
the real axis** (`XYZhvec`), so `HM` is the moment of the strip's bound-vortex forces about the line
through the strip's leading edge `PHINGE` parallel to the axis (`aero.f:411-420`, `amake.f:455-458`).
The moment about the real axis adds per strip `j` the moment of the strip force about that shift:
`(dx_j x̂ × F_j)·h = −dx_j·(h·s_j)·N_j`, with `dx_j` the distance in x from the axis to the strip's
leading edge at mid strip (the two are straight between stations), `s_j` the strip's unit spanwise
direction (its y-z part), and `N_j = c_cl·Area/Chord` the strip's normal force over `q` along AVL's
strip normal `x̂ × s_j` (`CNC`, `aero.f:358`; full precision from the `MRF` strip file,
`aoutmrf.f:238-316`). Only the normal force has an arm: the axis lies in the strip's plane, and the
force on a bound vortex is perpendicular to it. The force is that of the deflected surface: the run
is at the deflection, and AVL tilts the normals, not the lattice, so the arm is the undeflected one,
consistent with `HM` itself (linear theory). The forces on the trailing legs are switched off in the
run (OPER option `T`): `HM` excludes them but the strip forces would include them; at zero sideslip
and rotation they carry no lift, so `CLtot` and `HM` are unchanged. **Measured** (real AVL): a
rectangular all-moving wing with the moment reference on an axis 0.5 and 1.0 chord ahead, at 5° and
10°: the transferred moment equals AVL's `Cmtot` about the axis to 1·10⁻⁵ (`Cmtot` prints five
decimals); a swept tapered wing with the axis not parallel to its leading edge, to 1·10⁻⁵; a swept
tapered all-moving fin against `Cntot`, to 2·10⁻³ (with the trailing-leg forces left on, 2.5 % off).

**A control tapering to zero chord (gh-1561, the AVL source and a measurement).** AVL carries a strip
whose bounding sections both declare the control, one with `Xhinge = 1`, without a special case: the
strip's hinge is the linear interpolation of the two sections' absolute hinge positions,
`XHD = c_L·x_h,L·(1−f) + c_R·x_h,R·f` at the strip's centre (`amake.f:418-419`), so the strip's control
chord is the mean of the two ends — the triangle between hinge line and trailing edge, strip by strip;
the chordwise vortices that straddle the hinge are deflected by the fraction of their element behind it
(`amake.f:542-548`); and `HM` is the moment about `PHINGE` along `VHINGE`, normalised by
`S_ref·c_ref`, with no division by the control chord (`aero.f:408-416`, `amake.f:450-459`). In the kernel's
split mesh (Drela's rule 3) the aft piece then has no chord at that station: it is written without an
`AFIL` range there, because `AFIL 1 1` would normalise a camber line of zero length (`NRMLIZ`,
`sgutil.f:222-224`); the station's camber and `CLAF` enter its strips with the weight
`chord / strip chord` = 0 (`amake.f:487-528`). Every rib of such a device is a station, and off the device
the aft piece takes the cut of the nearest station that has a control chord, so no strip without chord at
both ends is written. **Measured** (real AVL): a rectangular fin (chord 0.1 m, height 0.15 m) with a
rudder hinged from 0.6 at the root to 1 at the tip, at 10° and `C_L` 0.3, against the same rudder cut off
at 0.9, 0.99 and 0.999 of the height: −1.3861·10⁻³, −1.3955·10⁻³, −1.3955·10⁻³ against −1.3955·10⁻³ N·m
(`Chinge` prints four significant digits): the value at exactly 1 is the limit, and it is linear in δ.

**Convergence and fuselage (implementation remark, #1399).** The mesh is the kernel's AVL mesh
(`N_CHORD` 10, `N_SPAN` 24, the hinge-split chordwise counts `SPLIT_N_CHORD` 12 and 8; solver settings of
the AVL adapter): the mesh settings are the source of this limit, and no refinement run is made. Measured once
on BRYAN, JAGUAR and RV7 (NACA 0012 stand-in contour), doubling strips and chordwise vortices changed a hinge
moment by 1.5–2.2 % for ailerons and elevators and by 3.5–4.1 % for the RV7's flap and rudder; on a thin
aspect-ratio-40 wing at zero lift AVL agrees with thin-airfoil theory within 2 %. The fuselages are in the run
as round bodies of equal area, as in the lateral-stability run, and declared (`avl_body_equivalent_round`).

**The hinge moment as the sources define it.** `H = ½·ρ·V²·S_c·c̄_c·C_h` with the control surface's
own area and mean chord, `C_h = C_h0 + C_hα·α + C_hδ·δ` (Sadraey §12.7.1, Eq. 12.147–12.148). AVL's
`C_hinge` is the same moment referred to `S_ref·c_ref`; `H` is identical.

**Validity in the RC/UAV regime (ADR 0028), declared (ADR 0020).** Inviscid, steady, attached flow,
linear in δ (`amake.f:1184-1187`). Missing: boundary-layer displacement over the hinge (Anderson §17.2),
the real trailing-edge Kutta condition (§4.5), gap flow [no source in Anderson], separation behind
hinge or trailing edge (§1.10.2, §4.13) and laminar bubbles (§20.3.2). In attached flow the magnitude
is typically **over-estimated** [no source] — an upper estimate; under separation, at large deflection
(§5.5 "not valid for very large deflections"; beyond about 10–15° [no source]) or at chord Re below
7·10⁴ it is **unbounded**. A blunt trailing edge can reverse the hinge-moment slope (overbalance) [no
source]. Reliable as an estimate at chord Re ≳ 2·10⁵ [no source], degraded at 7·10⁴–2·10⁵ (the regime edges
3·10⁴, 7·10⁴ and 1·10⁶ come from ADR 0028; the 2·10⁵ edge has no source). Mach ≤ 0.3: no correction (§1.10.3). **It is not a servo torque requirement** —
that adds friction, linkage geometry and the evaluation's margins.

**Source.** 🟢 Sadraey §12.7.1, Eq. 12.147–12.148 (hinge moment); AVL user guide and source
(`avl_doc.txt:752-753`, `aero.f:411-420`, `amake.f:545-549`) for `HM`. 🔴 No source for the servo
sizing point — that is the evaluation's (A10).

**Application constants and the regime inputs (implementation, #1399).** An application names its role to the
formula by the constant `role` (1 aileron, 2 elevator, 3 rudder, 4 flap): a formula never sees its application,
and `elevator_up` and `elevator_down` differ only in the deflection they bind. The air state `μ` and `a` are
inputs so that the regime of ADR 0028 (chord Reynolds number, Mach number) is declared per surface and device
as the other AVL-based formulas' inputs declare it; they enter no moment.

## Implementations (1)

`aero_kernel/formulas/control_surface_hinge_moments.py` — AVL, one run per role on a mesh that models every
half of every wing explicitly (`aero_kernel/solvers/avl_hinge.py`). One implementation, six applications.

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

> **Approved** (maintainer, 2026-10-25): the hinge moment of every control surface per role, one AVL
> solution per role at `L = n·m·g`, `H = q·S_ref·c_ref·C_hinge` (AVL normalises `HM` by the aircraft's
> reference area and chord), with the declared limits — an upper estimate in attached flow (inviscid),
> unbounded beyond about 10–15° deflection or below chord Re 7·10⁴, no servo sizing (lever ratios,
> linkage and safety factor belong to construction and evaluation, A10). AeroSandbox has no hinge
> moments, so AVL is the tool. The implementation checklist item holds vacuously: there is no aero_kernel
> formula yet.
