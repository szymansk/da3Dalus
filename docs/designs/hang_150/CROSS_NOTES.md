# HANG_150_CROSS: changes against HANG_150 (kernel of 2026-12-28, scratch DB, mass 0.768 kg)
Files: `hang_150_cross.airplane.json` (exact `get_geometry(airfoils="inline")` after `put_geometry`, 0 violations, 0 warnings,
geometry_sha256 2ff6eda5...6b74), `hang_150_cross.components.json` (byte-identical to HANG_150), `build_cross.py` (imports
`design_dryrun/build2.py` for everything unchanged), `run_cross.py`/`final.py` (put, get, compute), `results_cross.json`.
## 1. Cross tail (both ht14, TE of both at x = 0.813 m, boom ends there as before)
| | HANG_150 V-tail | CROSS |
|---|---|---|
| horizontal | (4.43 dm^2 true, 37.2 deg) | `horizontal_tail`, symmetric, half span 153 mm, chord 110 -> 65 mm, area 2.68 dm^2, z = 0 on the boom axis |
| vertical | (same) | `vertical_tail`, `symmetric: false`, height 150 mm, chord 130 -> 98 mm, area 1.71 dm^2, root z = 0 (on the boom) |
| control surfaces | ruddervator, hinge 0.65, +-15 | elevator (hinge 0.65, +-15 deg, symmetric) and rudder (hinge 0.65, +-15 deg), own servos |
| horizontal-tail-arm (kernel) | 0.489 .. 0.501 m | 0.512 .. 0.524 m |
| horizontal-tail-volume | 0.4728 .. 0.4850 | 0.4737 .. 0.4852 |
| vertical-tail-volume | 0.02670 .. 0.02739 | 0.02659 .. 0.02726 |
Servos: `tail_servo_left/right` became `elevator_servo` (y -8 mm) and `rudder_servo` (y +8 mm), 9 g each, same x, drives roles `elevator` / `rudder`.
Tail structure 22 g kept: horizontal_tail 12 g, vertical_tail 10 g (cg at TE - 60 / 55 mm; fin cg z 60 mm).
## 2. Winglet as tip sections of main_wing (winglet wing and its 6 g removed; main_wing 314 -> 320 g as in the `sections` variant of the dry run)
Tip rib unchanged in chord (41.3 mm); 4 appended ribs, `naca0008`, twist 0, no device, straight TE continued at x = 0.320 m:
| piece | length mm | dihedral of piece (2 + 20k) | chord at its outer end mm |
|---|---|---|---|
| 1 | 5 | 22 deg | 36 |
| 2 | 6 | 42 deg | 30 |
| 3 | 9 | 62 deg | 24 |
| 4 | 31.5 | 82 deg | 18 |
Height 45.0 mm, outward 17.7 mm. **To keep the overall span <= 1.500 m the flat ellipse was shortened:** b 1.520 -> 1.5089 m
(tip rib y 737.2 -> 731.8 mm, -5.4 mm per side, -10.8 mm in total; chords unchanged, ellipse stations rescaled in y).
Overall span tip to tip (max |y| of all ribs x 2) = **1.4990 m**. (HANG_150: 1.4754 flat, 1.4904 over its winglets.)
Kernel `wing-span` now = **1.5676 m** (it follows the sections along the surface, i.e. it counts the winglet height as span,
not the projection); `wing-reference-area` 20.22 dm^2 (was 20.10, winglet area is now in it); aspect ratio 12.16 (was 10.83);
MAC 143.1 mm (was 144.6). So the kernel span is NOT the class-limit span; use 1.499 m for FAI.
## 3. size_m (ESTIMATES, no dimensions in data/cots; verify against datasheet / the pack in hand)
- motor T-Motor AT2308: [0.0345, 0.028, 0.028] m (about 28 mm diameter, 34.5 mm with the shaft end; from memory of the datasheet, estimate)
- battery 3S 1300 mAh LiPo ~110 g: [0.074, 0.035, 0.026] m (typical 3S 1300 30C pack, estimate)
## 4. Mass balance
Balance CG with the first tail: 0.22020 m (target xyz_ref x 0.2211). Shifted: **battery x 0.178 -> 0.184 m (+6 mm)** -> CG 0.22106 m (z 9.8 mm).
`xyz_ref` [0.2211, 0, 0.011], `total_mass_kg` 0.768 and everything else unchanged. No cg_target was written in HANG_150's document either.
## 5. Kernel comparison (0.768 kg, v = 25 m/s where needed, aileron 20 deg, CG measured = xyz_ref 0.2211 m)
| quantity | HANG_150 | HANG_150_CROSS |
|---|---|---|
| neutral point textbook / pappas / avl (m) | 0.2356 / 0.2482 / 0.2470 | 0.2360 / 0.2485 / 0.2430 |
| static margin at xyz_ref textbook / pappas / avl | 10.0 / 18.7 / 17.9 % | 10.4 / 19.1 / 15.3 % |
| stall speed (m/s) | 7.33 | 7.35 |
| best-glide speed `minimum-drag-speed` (m/s) / L/D max | 10.08 / 19.93 | 9.97 / 20.50 |
| weathercock stability (`-md`) | 0.0538 .. 0.0558 | 0.0515 .. 0.0535 |
| dihedral effect (`-md`) | -0.1095 .. -0.1096 | -0.1066 .. -0.1067 |
| spiral doubling time (s) | 7.6 .. 7.8 | 9.8 .. 10.1 |
| elevator trim at best glide `-md` (deg), per world textbook / pappas / avl | -0.84 / 0.79 / 0.63 | -1.04 / 1.21 / 0.21 |
| elevator trim at best glide, measured CG (deg) | -0.84 | -1.15 |
| elevator trim touchdown (deg) textbook / pappas / avl | 8.6 / 11.4 / 11.2 | 12.0 / 15.7 / 14.1 |
| elevator trim touchdown, measured CG (deg) | 8.60 | 11.85 |
| roll rate at approach (deg/s, aileron 20) | 244.6 | 243.4 |
Static margin at xyz_ref in the most forward world is 10.4 %: inside 8-15 %; no CG change needed beyond the 6 mm battery shift.
## 6. Finding that needs a decision
The touchdown trim (flap 30 deg) needs 12.0 .. 15.7 deg of elevator, the pappas world exceeds the +-15 deg stop (HANG_150's ruddervator: 8.6 .. 11.4).
The conventional elevator (35 % chord, tail volume equal) is less effective than the V-tail in the kernel's model. Options: stop +-20 deg or elevator
hinge 0.60 (40 % chord) or larger horizontal tail (about +20 % area would give back about 3 deg); not changed here, stops kept as requested.
## 7. Refusals / warnings NEW against HANG_150
No refusal; `put_geometry` 0 violations/warnings. No new warning code. Differences: `notice:reynolds_bubble_sensitive` appears where HANG_150 had
`warning:reynolds_outside_band` (the 18 mm winglet surface of HANG_150 left the band; now the winglet is a section of the wing).
Unchanged in both: `avl_mesh_not_converged`, `fuselage_not_modelled`, `flap_confidence_low`, `avl_roll_rate_beyond_range`, `world_outside_validity` (roll rate).
Not computed here: sustained turn, climb over mass, `hinge-moment` (needs `flap-deflection-takeoff`; not run).
## Variant HANG_150_CROSS_TIP (2026-12-28)

`hang_150_cross_tip.airplane.json` is `HANG_150_CROSS` with one change, asked for by the construction side: the four bent-up winglet segments of `main_wing` (ribs 8 to 11) carry `x_sec_type: tip`, `tip_type: round`, the format's mark for a tip segment. Coordinates, chords, airfoils, masses and installations are identical (compared field by field; `put_geometry` accepted it with no violation and no warning). No kernel quantity was recomputed for it. The components document is the one of `HANG_150_CROSS`. A motor bolt circle is not given: the format has no field for it and no datasheet value was looked up.
