# HANG_150: first-cut design document, every number and its basis

> **Status: first cut, not a validated design.** Written on 2026-12-27/28 by the da3Dalus agent for the maintainer's
> first design conversation (wishes, in his words: a small handy fast slope soarer, span at most 1.50 m, a
> short-burst electric drive to escape the lee, a sporty elliptical outline with a straight trailing edge, small
> printed winglets, a carbon boom with a pod like Belemnitos). Every mass, position and deflection is an estimate;
> section 10 lists what is assumed without basis. The simulation and the construction read this folder.


Files (all in `docs/designs/hang_150/`):

- `hang_150.airplane.json`: the geometry exactly as `get_geometry(aircraft_id, airfoils="inline")` hands it out (format version 8, airfoils as coordinates). State hash `geometry_sha256 = 23573fce44f71f1d13adcbe069fd7c2fcd4e3eb8e4597a60b43a36895a35eeff`.
- `hang_150.components.json`: motor, battery, propeller as the kernel's components document (`aero_kernel/components.py`, schema_version 3). The same data are in the geometry document's `installations`, which is where `compute` reads them.

Status of this document: a first cut made by an agent in a dry run. Nothing here is validated by a flight or by a second method. The kernel judges nothing; "basis" below says where a number comes from, not that it is right.

## 1. Sizes

| quantity | value | basis |
|---|---|---|
| span (kernel `wing-span`) | 1.475 m | maintainer: at most 1.50 m. The ellipse has b = 1.52 m and is cut at 97 % of the half span so the tip rib keeps a chord of 41 mm |
| span over the winglet tips | 1.4904 m | the separate winglet surface is NOT counted in `wing-span`; FAI B.4.27 measures between the outermost points, so this is the number for a class limit of 1500 mm |
| wing area (kernel `wing-reference-area`) | 20.10 dm^2 | elliptical chord, root chord 170 mm; S = pi/4 b c_root |
| aspect ratio | 10.83 | BAENDER.md §2 slope row: 11.4 [10.1 to 13.7] |
| mean aerodynamic chord | 144.6 mm | kernel |
| flying mass, no ballast (`total_mass_kg`) | 0.768 kg | sum of the masses in sections 6 and 7 (all estimates). BAENDER fit for slope gliders m = 0.31 b^1.88 gives 0.65 kg at 1.48 m without a drive; plan model FORCE_FOUR (1.55 m slope soarer) 0.68 kg; BELEMNITOS (1.50 m, pod and boom) 0.28 kg estimated |
| wing loading | 38.2 g/dm^2 on the wing area (37.46 N/m^2) | BAENDER slope band 31 [24 to 40] g/dm^2: inside, upper third (the drive adds 0.18 kg) |
| FAI loading (wing + projected tail = 23.6 dm^2, my own sum, not a kernel quantity) | 32.5 g/dm^2 | F3F limit: less than 75 g/dm^2 |
| ballast range | 0 to 0.30 kg suggested (to 53 g/dm^2); the F3F limit of 75 g/dm^2 FAI loading would be 1.77 kg flying mass | assumption; the pod has no room for the 1.00 kg the limit would allow |

## 2. Wing

- Planform: elliptical chord distribution c(y) = 0.170 m * sqrt(1 - (y / 0.76 m)^2), **straight trailing edge** at x = 320 mm perpendicular to the flight direction, the whole curvature in the leading edge (maintainer). 9 ribs per half wing, spaced as the sine of equal angle steps so the rounded tip is resolved.
- Consequence: the leading edge and the quarter-chord line sweep **aft** toward the tip (quarter chord at the root x = 192 mm, at the tip rib x = 289 mm). (With a straight trailing edge the quarter chord moves aft, not forward; a straight leading edge would sweep it forward.)
- Dihedral 2 deg per side: assumption (aileron model; BELEMNITOS and DARDO have about 1.5 to 2 deg).
- Twist (the format's twist is the rib's incidence): 1.5 deg at the root (BAENDER/Urmodell prototype: slope incidence 1.5 deg), linear in span to 0.53 deg at the tip rib, i.e. 1 deg washout: assumption, chosen because the small tip chords run at low Reynolds numbers.
- Airfoil: **RG 15** (`rg15` in the airfoil table) on every rib. Reason: 8.9 % thick, 1.8 % camber, the classic F3B/F3F section of this size class, designed for Re 1e5 to 4e5; it is also the slope default of the Urmodell prototype (`scripts/canon_checks/reference_fleet/urmodell/generate.py`, D1). Not optimised; `mh32`, `rg14`, `hq1510` and others are in the table.

| rib | y mm | chord mm | x_le mm | z_le mm | incidence deg | device starting here | hinge x/c |
|---|---|---|---|---|---|---|---|
| 0 | 0.0 | 170.0 | 150.0 | 12.0 | 1.50 | flap | 0.75 |
| 1 | 125.3 | 167.7 | 152.3 | 16.4 | 1.34 | flap | 0.74653045 |
| 2 | 247.2 | 160.8 | 159.2 | 20.6 | 1.17 | flap | 0.73562253 |
| 3 | 362.3 | 149.4 | 170.6 | 24.7 | 1.02 | aileron | 0.71559731 |
| 4 | 467.5 | 134.0 | 186.0 | 28.3 | 0.88 | aileron | 0.68289735 |
| 5 | 559.9 | 114.9 | 205.1 | 31.6 | 0.76 | aileron | 0.63026117 |
| 6 | 637.0 | 92.7 | 227.3 | 34.2 | 0.66 | aileron | 0.54162577 |
| 7 | 696.6 | 68.0 | 252.0 | 36.3 | 0.58 |  |  |
| 8 | 737.2 | 41.3 | 278.7 | 37.7 | 0.53 |  |  |

- Control surfaces: **flap** on ribs 0 to 3 (y 0 to 362 mm), **aileron** on ribs 3 to 7 (to y 697 mm), none on the last segment. Hinge line straight, parallel to the trailing edge, 42.5 mm ahead of it (25 % of the root chord), so the relative hinge position differs per rib (0.75 at the root to 0.375 at rib 7). Each rib has one hinge value written on both adjoining segments: the kernel's `hinge-line-continuity` rule did not refuse it.
- Deflection stops (ASSUMPTIONS, not from a source): aileron +20 / -20 deg; flap 45 deg down, 5 deg up (reflex / speed position). At the full 20 deg the kernel gives `roll-rate-cruise` 644 deg/s at 25 m/s (p b / 2V = 0.28, AeroBuildup world only; the AVL world is outside its validity and is not used): the stops are mechanical travel, the transmitter rates for a first flight should be well below them (about 8 deg gives p b / 2V near 0.1).

## 3. Winglets

- A separate surface `winglet` (`surface_type: winglet`, mirrored), as the format guide §4.0 names it. Root = the wing's tip rib (chord 41 mm), tip chord 18 mm, 8 mm further out, 45 mm higher, 12 mm aft; height 45 mm = 3 % of the span, cant about 80 deg from the horizontal, no toe. Airfoil `naca0008`. All ASSUMPTIONS (the maintainer asked for "small printed winglets"; no size was given).
- The kernel does not count it in span, area or aspect ratio.

## 4. Tail

- **V-tail** (`surface_type: v_tail`), 37.2 deg from the horizontal, panel length 210 mm, chords 121 / 90 mm, true area 4.43 dm^2, airfoil `ht14` (Drela's tail section for low Reynolds numbers, 7.5 % thick).
- Why a V-tail: two surfaces instead of three on a 10 mm boom, clear of the ground on a slope landing; it is what BELEMNITOS has (37.6 deg) and what the kernel supports as the one pitch surface. Angle from Drela's rule tan^2(nu) = S_v / S_h as in the Urmodell prototype.
- Sizing: Urmodell prototype / BAENDER §3b: horizontal tail volume 0.45 (Drela 0.40 to 0.45 for gliders), vertical 0.025 with ailerons, tail arm 0.53 m (0.6 L with L = 0.6 b). The first sizing gave 0.43 to 0.44 and 0.024 to 0.025 in the kernel; the tail was then enlarged by 5 % in length (10 % in area) for margin.
- Kernel values now: `horizontal-tail-volume` [0.4728 .. 0.485], `vertical-tail-volume` [0.0267 .. 0.02739].
- One control surface per side, role `ruddervator`, hinge at 65 % chord, stops +15 / -15 deg (ASSUMPTION).

## 5. Fuselage: pod and carbon boom

One body `fuselage` (role `fuselage`), round sections (superellipse n = 2):

| x mm | width mm | height mm |
|---|---|---|
| 0 | 0 | 0 |
| 8 | 20 | 20 |
| 30 | 32 | 34 |
| 80 | 40 | 46 |
| 180 | 42 | 50 |
| 190 | 38 | 44 |
| 290 | 24 | 26 |
| 320 | 10 | 10 |
| 813 | 10 | 10 |

- Pod 0 to 290 mm, at most 42 x 50 mm; boom 10 mm diameter to x = 813 mm (ASSUMPTIONS; boom diameter not sized for stiffness).
- **Designed around a refusal:** the first version had the step from pod to boom as two sections at the same x (as the fleet document BELEMNITOS has it). `put_geometry` accepted it and most quantities computed, but every lateral quantity (`dihedral-effect-*`, and the others that use the AVL body) answered `unsupported_configuration: the fuselage 'fuselage' has two sections at the same x`. The junction is now a 30 mm taper.
- Nose radius: the document starts with a point (a = b = 0); the 7.5 mm (F3F) / 5 mm radius rules are not represented.

## 6. Drive (short bursts)

| part | choice | data used | basis |
|---|---|---|---|
| motor | T-Motor AT2308 KV1450, 47 g | K_v 1450 rpm/V, R_m 0.09 ohm, I_0 0.8 A, max power 250 W | repository snapshot `data/cots` (catalogue). `efficiency_pct` = 80 is **NOT published** for any motor of the snapshot; it is a declared assumption (the kernel's own tests use the same test value). Checked afterwards with a variant without it: thrust, climb, top speed and endurance come out the same (the kernel's route B uses R_m and I_0), only `motor-efficiency` then has no value; the format guide §10.1/§10.6 says the chain needs all five motor fields, which this run did not confirm |
| battery | Generic LiPo 3S 1300 mAh 30C, 110 g | 3 cells, 3.7 V per cell, 1300 mAh, 30C | `data/cots/generic_batteries.json` (a generic entry, not a product). The snapshot has no smaller pack (the brief asked for a few hundred mAh); a hand-specified 3S 450 mAh pack was considered and dropped because it is not a catalogue entry |
| propeller | APC 7x4F (folding), 12 g assumed | diameter 7 in, APC's PER3 table (C_T, C_P over J per rpm) | `data/cots/apc_props.json.gz`; the table is in the document. A folded propeller's drag in the glide is not modelled |
| ESC | Antares 12A BEC, 10 g | not read by the kernel | `data/cots/dpower.json` |

Kernel values for this drive at 0.768 kg: static thrust to weight 0.844; best rate of climb 7.193 m/s at 15.37 m/s; steepest climb 42.98 deg; level top speed 28.7 m/s; battery energy 14.43 Wh, allowed current 39 A.
Expected motor run: the kernel has no quantity for the full-throttle current or the run time at full throttle (`battery-current` and `endurance-*` are level-flight part load). Hand estimate, NOT a kernel value: about 100 W shaft power at the static point, 10 to 12 A, so 80 % of 1300 mAh lasts about 5 to 6 minutes of full throttle, i.e. many 10 s bursts. At the kernel's best rate of climb a 10 s burst gains about 72 m and a 30 s burst about 216 m (rate times time, steady climb, no acceleration phase). The 12 A ESC is at its limit with that current: take a 20 to 25 A ESC in the build (the ESC is not read by the kernel).

## 7. Masses and positions (all estimates, status `proposed`)

| installation | kind | part | g | x, y, z mm | placement |
|---|---|---|---|---|---|
| motor | motor | T-Motor AT2308 KV1450 | 47 | 35, 0, 0 | fixed |
| propeller | propeller | APC 7x4F | 12 | 0, 0, 0 | fixed |
| esc | esc | Antares 12A BEC | 10 | 75, 0, 0 | fixed |
| battery | battery | Generic LiPo 3S 1300 30C | 110 | 178, 0, 0 | proposed |
| receiver | receiver |  | 10 | 110, 0, 0 | fixed |
| linkage_and_wiring | other |  | 35 | 240, 0, 0 | fixed |
| flap_servo_left_0 | servo |  | 9 | 210, -150, 14 | fixed |
| flap_servo_right_0 | servo |  | 9 | 210, 150, 14 | fixed |
| aileron_servo_left_1 | servo |  | 9 | 210, -500, 14 | fixed |
| aileron_servo_right_1 | servo |  | 9 | 210, 500, 14 | fixed |
| tail_servo_left | servo |  | 9 | 140, -8, 0 | fixed |
| tail_servo_right | servo |  | 9 | 140, 8, 0 | fixed |

| airframe assembly | g | cg x mm |
|---|---|---|
| main_wing | 314 | 225 |
| v_tail | 22 | 763 |
| winglet | 6 | 305 |
| fuselage | 148 | 263 |

Sum 768 g = `total_mass_kg`. `balance` says complete, CG x = 221.1 mm.

## 8. Centre of gravity and `xyz_ref`

- Neutral point per method world (kernel `neutral-point`, x in m from the nose): textbook 0.2356, pappas 0.2482, avl 0.2470. Conservative (most forward) world: 0.2356 m. Declared by the kernel: the fuselage is not in the neutral point (`fuselage_not_modelled`, moves it forward by typically a few percent MAC), and `avl_mesh_not_converged` for the AVL world.
- **Target static margin 10 % MAC against the most forward world.** Why: BAENDER §3b gives slope gliders 5 / 8 / 12 % (low / typical / high) and the Urmodell start value is 8 %; 10 % is on the safe side of the typical value for a first flight, and the forward world plus the fuselage notice both argue for forward. `evaluate(mission='slope')` gives: start value 8 % (mission preset `slope_soarer`); published first-flight values 15 % (RC-Network wiki for gliders; Model Aviation 2004), i.e. a CG at x = 0.2139 m in the forward world, 7 mm ahead of this design CG; Drela 2009: 5 to 15 %. The design CG of 10 % lies between the start value and the first-flight value; for the very first flight the battery can go 50 mm forward (dx = 0.0072 m * 0.768 kg / 0.110 kg) to reach 15 %.
- `xyz_ref` = [0.2211, 0, 0.011] m: x = 0.2356 - 0.10 * 0.1446. That is 71 mm behind the root leading edge (42 % of the root chord). z = 0.011 m is the z of the mass sum, an ASSUMPTION with no measured basis.
- Static margin at this CG per world (kernel `static-margin-measured`): textbook 0.100, pappas 0.187, avl 0.179.
- `design_requirements.cg_target`: x from 0.2182 to 0.224 m (12 % to 8 % against the forward world).
- How the masses were made to meet it: the nose length (wing root leading edge at x = 150 mm) and the battery position (x = 178 mm, under the wing's leading edge) were chosen so that the mass sum lands on the target. With the first layout (wing at x = 300 mm, battery in the nose) the model was 32 % MAC nose-heavy: 180 g of drive on a long nose. The nose is therefore short (150 mm ahead of the wing).

## 9. Requirements written into the document (assumptions)

`design_requirements.loads`: +15 g / -7 g at 45 m/s. Invented for the dry run so the field is not empty; they are not read by `compute` today and are not a structural statement.

## 10. What is assumed without basis (summary)

Flying mass and every single mass and position; motor efficiency 80 % (not used by the results); all deflection stops; dihedral 2 deg; washout 1 deg; winglet size, cant and section; boom diameter; pod cross-section; z of the CG; the design loads; propeller mass. The airfoil choice is by reputation, not by a comparison in the tool.

## 11. Warnings the kernel attaches to this design (see REPORT.md for all)

- `notice:avl_body_equivalent_round` (first seen at `weathercock-stability-md`): AVL's body is round and axisymmetric on a straight axis, so each fuselage is replaced by the round body of the same cross-section area at every section, on the axis through the area-weighted centre of its sections; AVL's slender-body model of a fuselage has 'relatively limited' experience behind it (avl_doc.txt:99-119).
- `notice:avl_flap_linearised` (first seen at `roll-rate-approach`): AVL turns a deflected flap into a rotation of the panel normals, linear in the deflection (amake.f:1184-1187), with no flow separation and no change of the section's maximum lift; the value is the linear flap model's.
- `notice:control_surface_fit_range_unknown` (first seen at `max-lift-coefficient-landing`): AeroBuildup models an aileron deflection as tau * delta added to the angle of attack of the clean airfoil, with a Hoerner drag factor; the delta range of the tau fit is unknown and flow separation is not modelled; a deflected flap is the rotated contour behind its hinge (a plain, single-element flap) evaluated by NeuralFoil, whose analysis_confidence at such a contour can be low at large deflections, and the flap is 
- `notice:default_target_used` (first seen at `horizontal-tail-volume`): `static-margin-target` was not set; the canon default 0.1 1 is used (Drela, Basic Aircraft Design Rules (MIT 16.Unified Lab 11, 2009), Eq. (2): S.M. = 0.05...0.15; maintainer 2026-10-25 (#1258): 0.10 as the starting value, the designer sets the target per airplane).
- `notice:fuselage_not_modelled` (first seen at `neutral-point`): The fuselage is not included in the neutral point (a declared simplification). The fuselage moves the neutral point forward, typically by a few percent MAC, so the computed static margin is optimistic; choose the CG rather forward for the first flight.
- `notice:hinge_line_averaged` (first seen at `max-lift-coefficient-landing`): AeroBuildup holds one hinge per segment: the device 'flap' of 'main_wing' uses the mean 0.748265 of 0.75 (root) and 0.74653 (tip)
- `notice:hinge_moment_inviscid_estimate` (first seen at `hinge-moment`): The hinge moment is AVL's: inviscid, steady, attached flow and linear in the deflection. In attached flow it is typically an over-estimate; with flow separation behind the hinge or the trailing edge, at large deflection, or at a chord Reynolds number below 7e4 it is unbounded (the Reynolds warnings of the surfaces say where). It is not a servo torque: friction, linkage and margins are not in it.
- `notice:hinge_moment_pitch_untrimmed` (first seen at `hinge-moment`): The angle of attack follows from the lift L = n m g alone; no other control trims the pitching moment. The hinge moment is that of the deflected surface at this angle of attack, not of a trimmed flight state.
- `notice:induced_drag_viscous_factor_removed` (first seen at `minimum-sink-speed`): the drag is AeroBuildup's with its induced part divided by AeroBuildup's full-scale viscous factor k_e,D0 = 0.83625 (Nita & Scholz 2012): D = D_profile + k_e,D0 * D_induced, because NeuralFoil's section polars already contain the lift-dependent profile drag that the factor adds; 16.4% of AeroBuildup's induced drag is removed
- `notice:polar_fit_residual` (first seen at `sink-rate`): The parabola C_D0 + k C_L^2 was fitted to 48 level-flight points of the solver polar (C_L 0.114 to 0.969); the solver C_D differs from it by 8.93e-04 (RMS) and 3.56e-03 (largest).
- `notice:powered_limit_declared` (first seen at `max-climb-angle`): The optimum lies on the stall corner: at 6.879 m/s on a climb of 42.98 deg the wing carries the lift m g cos(gamma) = 0.732 m g at C_L = 0.946, and a slower speed would need more lift than the wing gives. The climb is limited by the wing at this speed, not by the thrust; the speed may lie below the level-flight stall speed because a steep path needs less lift (level flight was possible down to 7.528 m/s among the eva
- `notice:powered_speeds_skipped` (first seen at `max-rate-of-climb`): 2 speeds from 5.366 to 6 m/s were skipped by the upward scan, below the first speed with a value: the wing cannot carry the lift of the state before its first lift peak.
- `notice:powertrain_route_winding_resistance` (first seen at `static-thrust-to-weight`): Route B ran (Q-PT-6): the manufacturer's winding resistance R_m and no-load current I_0 balance the torque. R_m is the winding only; ESC and cable resistance are not in it, so the voltage loss is slightly under-estimated, and the nominal pack voltage is used (no sag under load).
- `notice:reynolds_bubble_sensitive` (first seen at `max-lift-coefficient`): Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 53294, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 45290 at x_secs[1], 0% of the area below 30000).
- `notice:spanwise_loads_scope` (first seen at `spanwise-bending-moment`): The loads are those of the right half of the main wing from one vortex lattice solution at L = n m g with the controls undeflected: aerodynamic load only (no inertial relief, which is conservative for upward load and not for downward load or heavy masses near the tip), normal force only, attached flow. The pitch is not trimmed, so the share of the load the wing carries depends on the lift coefficient: the tail load i
- `notice:spiral_halving_time_reported` (first seen at `dihedral-effect-app`): The spiral is stable: a bank halves and never doubles. The reported time is the time to halve, ln 2 / |lambda_s|, with a negative sign.
- `notice:world_outside_validity` (first seen at `roll-rate-cruise`): The AVL world gives p b / 2V = 0.27705, outside AVL's stated range of |p b / 2V| <= 0.1 (AVL is linear in the deflection). It is not used: the interval is the AeroBuildup world alone.
- `warning:avl_mesh_not_converged` (first seen at `neutral-point`): The neutral point changes by more than the tolerance when the vortex lattice is refined; the value is mesh-dependent.
- `warning:avl_roll_rate_beyond_range` (first seen at `roll-rate-cruise`): AVL's primer gives -0.10 < pb/2V < 0.10 as the practical limit for roll rates, beyond which results should be interpreted with caution.
- `warning:flap_confidence_low` (first seen at `max-lift-coefficient-landing`): NeuralFoil's analysis confidence over the span of the device 'flap' of the wing 'main_wing' is 0.0362 (area-weighted), below 0.85: 100% of its span lies below, the lowest section 0.0208. The deflected contour lies outside what the net was trained on. The value is computed; validate it with another method.
- `warning:reynolds_outside_band` (first seen at `max-lift-coefficient`): Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 15645, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 9028 at x_secs[1], 100% of the area below 30000).
