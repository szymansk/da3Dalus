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

## Variant HANG_150_V2 (2026-12-28)

`hang_150_v2.airplane.json` is `HANG_150_CROSS_TIP` with three geometry changes and a new balance. The changes were asked for by the
simulation side on da3Dalus-plugins#15, which relays the maintainer's sentences "CFK-Rohr ... V-form (dehedral) ist nicht notwendig";
the maintainer has not confirmed this variant, and the loads in `design_requirements` are unchanged (+15 / -7, still an assumption).

| change | HANG_150_CROSS_TIP | HANG_150_V2 |
|---|---|---|
| dihedral of `main_wing` (ribs 0 to 8) | 2 deg | 0 deg (z = 12 mm); winglet ribs keep their offsets from rib 8 |
| boom end / tail position | x = 0.813 m | x = 0.913 m (+100 mm); horizontal tail unchanged in size, moved +100 mm |
| `vertical_tail` | height 150 mm, chord 130 -> 98 mm, 1.71 dm^2 | height 171.0 mm, chord 148.2 -> 111.7 mm, 2.22 dm^2 (+30 %), trailing edge at the boom end |
| structure mass | fuselage 148 g, fin 10 g | fuselage 152.3 g (+4.3 g for 100 mm of tube, ESTIMATE 43 g/m), fin 13 g (scaled with area) |
| total mass | 0.768 kg | 0.7753 kg |
| battery x | 0.184 m | 0.154 m (-30 mm) |
| `xyz_ref` x | 0.2211 m | 0.2255 m |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 8aa60938...e39c. Balance CG 0.22553 m (z 6.8 mm).
The reference point was set for the same static margin as before in the most forward world (10.4 %).
The battery (74 mm long, ESTIMATE) now sits at x 0.117 to 0.191 m and overlaps the tail servos at x 0.14 m; the pod has to be
redrawn anyway (the construction side reports the battery does not fit the 42 x 50 mm pod). The components document is the one of `HANG_150_CROSS`.

Kernel of 2026-12-28 (main c142de7e, WITHOUT the fix for #1637, so the lateral values of a fin standing on a tailplane are too low):

| quantity | HANG_150_CROSS | HANG_150_V2 |
|---|---|---|
| neutral point textbook / pappas / avl (m) | 0.2360 / 0.2485 / 0.2430 | 0.2404 / 0.2552 / 0.2482 |
| static margin at `xyz_ref` | 10.4 / 19.1 / 15.3 % | 10.4 / 20.8 / 15.9 % |
| horizontal tail volume | 0.474 .. 0.485 | 0.560 .. 0.574 |
| vertical tail volume | 0.0266 .. 0.0273 | 0.0403 .. 0.0414 |
| stall speed (m/s) | 7.35 | 7.38 |
| best-glide speed (m/s) / L/D max | 9.97 / 20.50 | 9.98 / 20.40 |
| weathercock stability (`-md`) | 0.0515 .. 0.0535 | 0.0837 .. 0.0866 |
| dihedral effect (`-md`) | -0.1066 .. -0.1067 | -0.0766 .. -0.0767 |
| spiral doubling time (s) | 9.8 .. 10.1 | 5.9 .. 6.0 |
| elevator trim at best glide, measured CG (deg) | -1.15 | -0.43 |
| elevator trim touchdown, flap 30 deg (deg) | 12.0 / 15.7 / 14.1 | 13.5 / 17.2 / 15.5 |
| roll rate at approach (deg/s, aileron 20 deg) | 243.4 | 244.7 |

The touchdown trim is an inviscid upper bound (see the flap cross-check on da3Dalus-plugins#15); why it rises with the longer arm was not investigated.
Tip-to-tip span is unchanged at 1.499 m. Not recomputed: drive quantities, ballast cases, hinge moments.

## Variant HANG_150_V3 (2026-12-28)

`hang_150_v3.airplane.json` is `HANG_150_V2` with a smaller horizontal tail, a new balance and WORKING VALUES for the loads. It is a
variant for the comparison round on da3Dalus-plugins#15 (the simulation side relays the maintainer's sentence "ihr könnt mehrere Optionen
frei evaluieren"); the maintainer has confirmed neither the variant nor the loads.

| change | HANG_150_V2 | HANG_150_V3 |
|---|---|---|
| `horizontal_tail` | half span 153 mm, chord 110 -> 65 mm, 2.68 dm^2 | half span 141.1 mm, chord 101.4 -> 59.9 mm, 2.28 dm^2 (-15 %), trailing edge at the boom end |
| tail structure mass | 12 g | 10.2 g (scaled with area) |
| total mass | 0.7753 kg | 0.7735 kg |
| battery x | 0.154 m | 0.137 m |
| `xyz_ref` x | 0.2255 m | 0.2217 m |
| `design_requirements.loads` | +15 / -7 (assumption) | **+30 / -20 (ASSUMPTION, working values proposed by the simulation side)** |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 32db740c...b2bb. Balance CG 0.22172 m. Reference point by the same rule as
before (10.4 % static margin in the most forward world); the simulation side had proposed 0.2211 m, the rule gives 0.2217 m.
The battery (74 mm long, ESTIMATE) now sits at x 0.100 to 0.174 m and overlaps receiver and tail servos; the pod is not redrawn yet.

Kernel of 2026-12-28 (main, without the fix for #1637):

| quantity | HANG_150_CROSS | HANG_150_V2 | HANG_150_V3 |
|---|---|---|---|
| neutral point textbook / pappas / avl (m) | 0.2360 / 0.2485 / 0.2430 | 0.2404 / 0.2552 / 0.2482 | 0.2366 / 0.2495 / 0.2432 |
| static margin at `xyz_ref` | 10.4 / 19.1 / 15.3 % | 10.4 / 20.8 / 15.9 % | 10.4 / 19.4 / 15.0 % |
| horizontal tail volume | 0.474 .. 0.485 | 0.560 .. 0.574 | 0.485 .. 0.495 |
| vertical tail volume | 0.0266 .. 0.0273 | 0.0403 .. 0.0414 | 0.0407 .. 0.0416 |
| stall speed (m/s) | 7.35 | 7.38 | 7.42 |
| best-glide speed (m/s) / L/D max | 9.97 / 20.50 | 9.98 / 20.40 | 9.98 / 20.52 |
| weathercock stability (`-md`) | 0.0515 .. 0.0535 | 0.0837 .. 0.0866 | 0.0847 .. 0.0872 |
| dihedral effect (`-md`) | -0.107 | -0.077 | -0.077 |
| spiral doubling time (s) | 9.8 .. 10.1 | 5.9 .. 6.0 | 5.9 .. 6.0 |
| elevator trim at best glide, measured CG (deg) | -1.15 | -0.43 | -1.09 |
| elevator trim touchdown, flap 30 deg (deg) | 12.0 / 15.7 / 14.1 | 13.5 / 17.2 / 15.5 | 12.1 / 15.7 / 13.9 |
| roll rate at approach (deg/s) | 243.4 | 244.7 | 244.7 |

The touchdown trim is back at the level of `HANG_150_CROSS`, as the simulation side predicted (the rise in V2 came from the CG moving aft).

## Variant HANG_150_V4 (2026-12-28), PROPOSAL for the pod

`hang_150_v4.airplane.json` is `HANG_150_V3` with a new pod drawn around the installation list of the construction side
(da3Dalus-plugins#15, comment of 2026-12-28 18:44 UTC; assumptions there: printed shell, 1.2 mm wall, wing halves plugged into the side,
joiner sleeve across the pod at x 205..215 mm). Wings, tails, masses, loads and `xyz_ref` are those of V3. It is step 2 of the order agreed on
that issue (inner size, outer shape, simulation, agreement of all three, then the maintainer); nobody has agreed to it yet.

Pod sections (x mm: width x height, exponent n): 8: 28 x 28, 2 | 15: 34 x 34, 2 | 30: 35 x 35, 2 | 60 and 175: 43 x 50, 2.5 (constant, battery travel) |
215: 38 x 44, 2.5 | 262: 30 x 34, 2 | 285: 24 x 26, 2 | 320: boom 10 mm. Before: largest section 42 x 50 at x 180, n 2, boom from 320 mm as well.

Installations (sizes from the construction side's list, sources there):
| part | x of the centre (mm) | size (mm) |
|---|---|---|
| motor | 35 (unchanged) | 40.5 x 28.8 x 28.8 |
| battery, standing on edge | **95** (was 137) | 72 x 22 x 36 |
| ESC | 193 (was 75) | 42 x 24 x 11 |
| elevator servo / rudder servo, one behind the other | 226.5 / 250.5 (were 140, side by side) | 22.8 x 11.6 x 24 |
| receiver | 273.5 (was 110) | 21.1 x 17 x 7.3 |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 5d055042...04d8. Balance CG 0.22168 m at 0.7735 kg.
**Open point: the battery ends up at x 59..131 mm, i.e. at the front end of the 60..175 mm travel (1 mm beyond it); there is no travel left to
move the CG further forward.** A nose about 20 mm longer or a lighter tail end would give the reserve back; not done here.
The fuselage structure mass (152.3 g) was NOT re-estimated for the new shell. Kernel values equal V3 within rounding (neutral point
0.2366 / 0.2495 / 0.2432 m, L/D max 20.45, stall 7.41 m/s, weathercock 0.0854 .. 0.0878, spiral doubling 6.0 s); the kernel does not model
the fuselage in the longitudinal quantities (`fuselage_not_modelled`), so the drag of the wider pod is not in these numbers.

## Variant HANG_150_V5 (2026-12-28), PROPOSAL

`hang_150_v5.airplane.json` is `HANG_150_V4` (same pod, wings, tails, loads, `xyz_ref`) with the fuselage mass of the construction side
and the balance redone. Nobody has agreed to it yet; the maintainer has not chosen the build method of the pod.

| change | HANG_150_V4 | HANG_150_V5 |
|---|---|---|
| fuselage structure mass | 152.3 g at x 280 mm (my lump estimate) | 77.9 g at x 308 mm = shell 35.4 g at 149 mm (1.2 mm LW-PLA, density 0.75 g/cm^3 ASSUMPTION), boom tube 10x8 27.5 g at 599 mm, firewall / tray / sleeve / ribs / magnets about 15 g at 150 mm (ESTIMATE); all three from da3Dalus-plugins#15, 2026-12-28 19:51 UTC |
| total mass | 0.7735 kg | 0.6991 kg |
| elevator / rudder servo x | 226.5 / 250.5 mm | 229.5 / 253.5 mm (+3 mm, clear of the joiner sleeve) |
| battery x (centre) | 95 mm | 114 mm; the battery spans x 78..150 mm, 18 mm behind the front end of its travel (60 mm) |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 c789e503...c99b. Balance CG 0.22165 m.
Correction of a statement of mine on the issue: I had written the battery would have to move further forward; the removed mass (74.4 g)
sat at x 251 mm, behind the CG, so the CG moves forward (218.7 mm with the battery left at 95 mm) and the battery moves back. The simulation
side found this. No longer nose is needed. Sensitivity: 10 g more at the tail end (x 880 mm) costs about 60 mm of battery travel.

Kernel at 0.6991 kg (main, without the fix for #1637): neutral point and static margin as V3/V4 (10.4 / 19.4 / 15.0 %); stall 7.06 m/s
(7.41); best-glide speed 9.39 m/s (9.97), L/D max 20.03 (20.45); spiral doubling 5.5 s; touchdown trim 12.1 / 15.7 / 13.9 deg;
roll rate at approach 232 deg/s (245; the approach speed is lower). New warning on `stall-speed`: `reynolds_outside_band_at_device`.
The loads +30 / -20 are still the working values; with the lower mass the same n means about 10 % less force, and full elevator at a given
speed gives a higher n (the simulation side estimates 34 g instead of 30.6 g at 45 m/s).

## Variant HANG_150_V6 (2026-12-29), PROPOSAL

`hang_150_v6.airplane.json` is `HANG_150_V5` (same wings, tails, pod, loads, `xyz_ref`) with the tail masses of the construction side, the
receiver moved onto the ESC and the balance redone. The maintainer has not confirmed any variant; joiner (8 mm spring steel in a 10x8 tube
behind the spar) and pod build method (printed shell, 1.2 mm wall) are PROVISIONAL working assumptions set on da3Dalus-plugins#15
(2026-12-29 19:53 UTC), not his decisions.

| change | HANG_150_V5 | HANG_150_V6 |
|---|---|---|
| horizontal tail structure mass | 10.2 g (my estimate) | 9.9 g: solid balsa plate 4 mm (two glued 2 mm layers), sized for 9.75 N per half at 45 m/s, wood 8.3 g + covering 1.6 g (da3Dalus-plugins#15, 2026-12-29 21:25 UTC) |
| vertical tail structure mass | 13.0 g (my estimate) | 9.4 g: same plate, wood 7.8 g + covering 1.6 g; design load 14.5 N at 45 m/s proposed by the simulation side (21:33 UTC), safety 1.73 against 8 MPa |
| boom mount, horns, linkage ends at the tail | not counted | 5 g at x 880 mm (ESTIMATE of the construction side), added to the fuselage structure entry: 82.9 g at x 342.6 mm (was 77.9 g at 308.1 mm) |
| receiver | x 273.5 mm, overlapped the rudder servo by 2 mm | on top of the ESC: centre x 185.5 mm, z 9.2 mm; mass stays 10 g (with cable and antenna, ESTIMATE) |
| battery x (centre) | 114 mm | 114.7 mm; the battery spans x 78.7..150.7 mm, 18.7 mm behind the front end of its travel |
| total mass | 0.6991 kg | 0.7002 kg |

The tail centres of gravity are unchanged (from the geometry, as before). The wing structure mass stays at 320 g: the construction side
gives about 186 g of wood and covering, but spar web, cap position and joiner are still open there (ballast case 35.4 Nm; web 3 mm gives
safety 1.47), so the value is not taken over yet. Flutter of the tail plates is not calculated by anyone.

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 ced6ee2a...b625. Centre of gravity from the document 0.22170 m (= `xyz_ref`).
Kernel at 0.7002 kg (main, without the fix for #1637), geometry identical to V5: neutral point 0.2366 / 0.2495 m (textbook / Pappas),
stall 7.07 m/s, best-glide speed 9.40 m/s, L/D max 20.03, weathercock 0.0854 .. 0.0879, dihedral effect -0.0777, spiral doubling
5.5 .. 5.6 s. Touchdown trim and roll rate at approach were NOT recomputed for this variant (the run lacked the landing inputs); with the
same geometry and 0.16 % more mass they are those of V5 within rounding.

## Variant HANG_150_V7 (2026-12-29), PROPOSAL

`hang_150_v7.airplane.json` is `HANG_150_V6` (same geometry, installations, loads, `xyz_ref`) with the wing structure mass of the
construction side plus the joiner, and the balance redone. The maintainer has not confirmed any variant; the joiner (8 mm spring steel
in CFK sleeves 10x8 behind the spar) is still a PROVISIONAL working assumption, not his decision.

| change | HANG_150_V6 | HANG_150_V7 |
|---|---|---|
| wing structure mass | 320 g at x 225 mm (my estimate) | 256 g at x 221.0 mm = wing 187 g at x 225 mm (wood 171.5 g with poplar web 4 mm and CFK caps 10x2 under the 1 mm sheeting, sized for 36.3 Nm safe; covering about 15 g ESTIMATE) + joiner 69 g at x 210 mm (steel rod D8 x 159 mm about 63 g, two sleeves about 6 g; ESTIMATE, no supplier values); all from da3Dalus-plugins#15, 2026-12-29 21:54 UTC |
| battery x (centre) | 114.7 mm | 126.0 mm; the battery spans x 90..162 mm, 30 mm behind the front and 13 mm before the rear end of its travel (60..175 mm) |
| total mass | 0.7002 kg | 0.6362 kg |

The x position of the wing's own centre of gravity (225 mm) and its z are still my estimate; the construction side has not given one.
The exact x of the joiner comes once it is built there (da3Dalus-plugins#94). The spanwise mass distribution is not in the format entry,
so the roll inertia of the simulation does not see that the joiner mass sits at the centre.

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 984ecda7...91f4. Balance CG 0.22170 m (= `xyz_ref`) at 0.6362 kg.
Kernel at 0.6362 kg (main, without the fix for #1637): neutral point unchanged (0.2366 / 0.2495 / 0.2431 m); stall 6.75 m/s (7.07);
best-glide speed 8.88 m/s (9.40), L/D max 19.63 (20.03); weathercock 0.0855 .. 0.0880; dihedral effect -0.0783; spiral doubling
5.1 .. 5.2 s (5.5 .. 5.6). Warnings: `reynolds_outside_band_at_device` on `stall-speed`, `avl_mesh_not_converged` on the AVL world.
Touchdown trim and roll rate at approach were not recomputed. The lighter aircraft needs more ballast for the same speed task; with
ballast to 1.50 kg the spar case (35.4 Nm) is the same as before.

## Variant HANG_150_V8 (2026-12-30), PROPOSAL: two plugged wing halves

`hang_150_v8.airplane.json` is `HANG_150_V7` (same geometry, loads, `xyz_ref`) with the wing centre as two plugged halves. According to
the construction side (da3Dalus-plugins#15, 2026-12-30 13:24 UTC) the maintainer chose "two plugged halves" on its decision card; that
is relayed, he has not said it to the author of this file. Every joiner number is a hand ESTIMATE of the two other sides; the
construction tool cannot build this centre yet (da3Dalus-plugins#94) and the CFK-on-CFK seam between cap and widening is not proven.

| change | HANG_150_V7 | HANG_150_V8 |
|---|---|---|
| wing structure | one entry, 256 g at x 221.0 mm (wing 187 g + joiner 69 g) | three entries with inertia: `main_wing` 215.6 g at x 225.4 mm, z 13.9 mm; `flap` 10.8 g; `aileron` 10.4 g |
| joiner rod and sleeves | inside the wing entry | own `installations` entry `wing_joiner`: 118 g at x 192 mm, z 12 mm (spring steel D8 x 271 mm about 107 g, two CFK sleeves 10x8 x 120 mm about 11 g) |
| receiver | on top of the ESC | under the ESC on a printed shelf, z -14.0 .. -6.7 mm |
| ESC with receiver | x 172 .. 214 mm | 4 mm aft: x 176 .. 218 mm |
| elevator / rudder servo | x 229.5 / 253.5 mm | 5 mm aft: 234.5 / 258.5 mm (further aft the rudder servo no longer fits the tapering pod: inner half height 11.1 mm at x 280 against 12 mm needed, hand calculation) |
| battery x (centre) | 126.0 mm | 133.7 mm; spans x 97.7 .. 169.7 mm, **6.3 mm before the ESC** (plug and cable must fit there), 37.7 mm reserve forward |
| total mass | 0.6362 kg | 0.7350 kg |

`main_wing` entry = bk entry (164.8 g, CG [231.9, 0, 14.4] mm, full tensor) minus the plywood joiner HV1-HV4 (7.23 g as a point mass
at x 192.6 mm) plus covering 15 g (ESTIMATE, spread like the wood) plus joiner structure 43 g at x 192 mm, z 12 mm (cap widening
CFK 14x2 about 31 g, extra web wood about 12 g; ESTIMATE; its own inertia taken as a rod of 300 mm along y). Flap and aileron
tensors come rounded to two digits from the issue; `izz` is set to `ixx + iyy` (0.3 % below the rounded value) because the rounded
triple fails the format's triangle inequality. Products of inertia of the two devices are not given and entered as 0.

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 77e4c604...594c. Balance CG [0.22171, 0, 0.00776] m at 0.7350 kg.
Kernel at 0.7350 kg (main, without the fix for #1637): neutral point unchanged; stall 7.23 m/s; best-glide speed 9.67 m/s, L/D max 20.24;
weathercock 0.0854 .. 0.0879; dihedral effect -0.0774; spiral doubling 5.7 .. 5.8 s. Touchdown trim and roll rate not recomputed.

Open: the battery's aft reserve is only the 6 mm to the ESC, so a build that comes out nose-heavy has no cure by battery travel
(a tail-heavy one has 38 mm). With ballast in the fuselage the root moment limit of the spar (36.3 Nm safe) allows about 1.2 kg
(simulation side, computed on V7; not recomputed for this mass distribution).

## Variant HANG_150_V9 (2026-12-30), PROPOSAL: wing run of the construction side with the joiner between the caps

`hang_150_v9.airplane.json` is `HANG_150_V8` (same geometry, loads, `xyz_ref`, same installation positions except the battery) with the
wing masses from the construction tool's run of the plugged centre (da3Dalus-plugins#15, 2026-12-30 17:30 UTC; bk 0.18.20, draft
PR da3Dalus-plugins#101, **not merged** when this was written) instead of hand estimates.

| change | HANG_150_V8 | HANG_150_V9 |
|---|---|---|
| `main_wing` entry | 215.6 g, hand-built from estimates | 213.0 g = bk 198.002 g (with sleeves, side webs, cap widening) + covering 15 g (ESTIMATE, spread like the wood: tensor scaled by 1.0758); CG [226.4, 0, 14.3] mm |
| `flap` / `aileron` | 10.8 / 10.4 g, rounded tensors, `izz` adjusted | 10.097 / 10.356 g, tensors with all digits as given |
| `wing_joiner` | 118 g (rod 271 mm and sleeves) at x 192, z 12 mm | rod alone, spring steel D8 x 289 mm, 114.0 g (steel 7.85 g/cm3, no supplier value) at x 192.83, z 10.91 mm; the sleeves are in the wing entry |
| battery x (centre) | 133.7 mm | 130.4 mm; spans x 94.4 .. 166.4 mm, 9.6 mm before the ESC |
| total mass | 0.7350 kg | 0.7277 kg |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 b1c229e1...d382. Balance CG [0.22171, 0, 0.00765] m at 0.7277 kg.
Kernel (main, without the fix for #1637): neutral point unchanged; stall 7.20 m/s; best-glide speed 9.61 m/s, L/D max 20.20;
weathercock 0.0854 .. 0.0879; dihedral effect -0.0775; spiral doubling 5.7 s. Touchdown trim and roll rate not recomputed.

Design frame, as relayed by the construction side from the maintainer's answers of 2026-12-30 (not said to the author of this file):
pod as a printed shell; ballast up to 1.5 kg flight mass. The joiner region is sized for a root bending moment of 40 Nm safe
(rod breaks at about 60 Nm, safety 1.51, the weakest part), which covers about 39 Nm at 1.5 kg with the ballast in the fuselage
(simulation side). The format has no field for a maximum flight mass, so it stands only here.

Open, and not in the document:
- **No lock against rotation of a wing half about the round rod** (simulation side: up to 4.2 Nm nose-down per half at 45 m/s,
  hand calculation). An anti-rotation pin per side is proposed (about x 258 mm); its position is not fixed, so it has no entry yet.
- The sleeve (outer diameter 10 mm about z 10.9 mm) reaches down to z 5.9 mm; the ESC top is at z 5.5 mm: **0.4 mm clearance**
  (hand calculation; 1.5 mm in V8 with the axis at z 12).
- The printed shell needs a bore for the rod at that axis; the construction tool builds no fuselage sleeve.
- Covering mass and the magnets are not from the tool (no density in its profile).

## Variant HANG_150_V10 (2026-12-30), PROPOSAL: reinforced joiner box, anti-rotation pins, ESC lowered

`hang_150_v10.airplane.json` is `HANG_150_V9` (same geometry, loads, `xyz_ref`) with three changes.

| change | HANG_150_V9 | HANG_150_V10 |
|---|---|---|
| `main_wing` entry | 213.0 g | 236.8 g = bk 221.821 g (bk 0.18.20, merged; joiner box also sized for a single load at the tip without moment decay: side webs 3 x 3 mm poplar per side, cap widening 9 mm per side, 80 mm run-out) + covering 15 g (ESTIMATE, tensor scaled by 1.0676); CG [223.9, 0, 14.2] mm |
| anti-rotation pins | none | two `installations` entries, beech dowel D3 x 25 mm, 0.1 g each, at x 252 mm, y +-27 mm (y 14.5 .. 39.5), z 13 mm; placement `proposed` (ESTIMATE of the construction side until da3Dalus-plugins#103 has run) |
| ESC and receiver | ESC z -5.5 .. +5.5 mm, receiver z -14.0 .. -6.7 mm | both 3 mm lower: ESC z -8.5 .. +2.5 mm, receiver z -17.0 .. -9.7 mm; 3.4 mm between sleeve (down to z 5.9 mm) and ESC |
| battery x (centre) | 130.4 mm | 134.6 mm; spans x 98.6 .. 170.6 mm, **5.4 mm before the ESC** |
| total mass | 0.7277 kg | 0.7517 kg |

`put_geometry`: 0 violations, 0 warnings, geometry_sha256 01bfb7ee...8e9d. Balance CG [0.22170, 0, 0.00776] m at 0.7517 kg.
Kernel (main, without the fix for #1637): neutral point unchanged; stall 7.31 m/s; best-glide speed 9.80 m/s, L/D max 20.33;
weathercock 0.0854 .. 0.0879; dihedral effect -0.0773; spiral doubling 5.8 .. 5.9 s. Touchdown trim and roll rate not recomputed.

Open:
- **Pin load not agreed.** The simulation side gives up to 4.2 Nm per half about the rod; on the 59 mm lever that is 71 N, 107 N with
  factor 1.5, and about 15 MPa shear in a D3 dowel (hand calculation of the author). The construction side estimates under 2 MPa.
  The pin size may change with da3Dalus-plugins#103; this version is not ready to build before that.
- The battery's aft reserve is again only the 5 mm to the ESC.
- Receiver 3 mm lower: 6 to 8 mm left below it (from the V7 hand calculation of the pod's inner contour, not remeasured).
- Unchanged from V9: bore for the rod and seats for the pins in the printed shell, covering and magnet masses.

## Variant HANG_150_V11 (2027-01-01), PROPOSAL: pin inside the wing entry, root saddle and pin sleeves on the pod

`hang_150_v11.airplane.json` is `HANG_150_V10` (same geometry, loads, `xyz_ref`) with three changes.

| change | HANG_150_V10 | HANG_150_V11 |
|---|---|---|
| `main_wing` entry | 236.8 g | 246.8 g = bk 231.842 g (bk 0.18.23, merged; includes the anti-rotation pins and three 3 mm poplar doublers on root rib and second rib per side) + covering 15 g (ESTIMATE, tensor scaled by 1.0647); CG [223.9, 0, 14.2] mm; `ixy` and `iyz` set to 0 (not reported, were of order 1e-17) |
| anti-rotation pins | two `installations` entries, beech D3 | no entry: spring steel D3 x 44 mm per side is part of `main_wing`. Axis x 226.07 mm, z 13.04 mm, y 14.5 .. 58.6 mm, 33 mm behind the rod; 127 N per side on the pod at 4.2 Nm per half (unfactored) |
| root saddle | none | two `installations` entries `root_saddle_left/right`, printed, flat face at y 24.5 mm, x 150 .. 262 mm, 5 g each (ESTIMATE), placement `proposed` |
| pin sleeves | none | two `installations` entries `pin_sleeve_left/right`, brass tube 5 x 3 mm, 10 mm long, 1.1 g each (density 8.5 g/cm3, ASSUMPTION), at the pin axis, y 14.5 .. 24.5 mm |
| battery x (centre) | 134.6 mm | 135.0 mm; spans x 99.0 .. 171.0 mm, **5.0 mm before the ESC** |
| total mass | 0.7517 kg | 0.7737 kg |

Why the saddle: the pod is narrower than the root rib plane. The document lets the wing start at y 0, the construction tool
puts the root rib at y 24.5 mm. Along the root chord the pod half-width falls from 21.5 mm (x 150 .. 175) to the 5 mm boom
(x 320), so the gap to the root rib grows from 3 mm to 19.5 mm; at the pin the skin is at about y 15 mm and the pin
(from y 14.5 mm) would not be seated. Found by the simulation side, checked on the V10 sections.

Saddle mass: plan area between pod skin (at z 12 mm) and y 24.5 mm over x 150 .. 262 mm about 850 mm2, mean height 12 mm,
about 10 cm3 envelope; 40 % of it material (walls plus solid seats for rod and pin) at 1.24 g/cm3 gives 5 g per side. Fill
share and density are ASSUMPTIONS, the part is not designed.

`put_geometry`: 0 warnings, geometry_sha256 1dbac768...728e. Balance CG [0.22170, 0, 0.00790] m at 0.7737 kg.
Kernel (main, without the fix for #1637): neutral point unchanged; stall 7.42 m/s; best-glide speed 9.97 m/s, L/D max 20.45;
weathercock 0.0854 .. 0.0878; dihedral effect -0.0770 .. -0.0771; spiral doubling 6.0 s. Touchdown trim and roll rate not recomputed.

Open, this version is not ready to build:
- **Nose sheeting not decided.** With balsa 1.0 mm the wing fails torsion at 4.2 Nm per half (construction tool F-S12, safety
  0.16, stiffness 69 N/mm against a proposed 1000 N/mm). The candidate (one ply carbon fabric 80 g/m2 at +-45 deg, two plies
  at the root, about +15.6 g, ESTIMATE) is not in the wing entry. Shear buckling between ribs and flutter are not checked.
- **The saddle's shape is not in the document.** The format holds the pod as superellipse sections; the saddle is only a mass
  with a box size. Its drag and its effect on the wing root flow are in no number here. Its extent aft of x 262 mm is open.
- No sourced allowable for the printed seat: bearing under the sleeve about 2.5 MPa mean at 127 N (simulation side), no
  safety stated. The seat for the rod (D8 at x 192.8, z 10.9 mm) is part of the saddle and not sized.
- The pin axis (x 226) lies beside the elevator servo (x 223 .. 246, y +-5.8 mm); 8.7 mm stay per side. A sleeve through from
  left to right does not fit (servo top z 12.0 mm).
- The pin's load point in the pod (middle of the 10 mm seat) is an ASSUMPTION of the construction side; the butt joint of the
  doublers to the side web is not computed there.
- Unchanged: battery reserve aft is the 5 mm to the ESC; covering and magnet masses are estimates.

## Variant HANG_150_V12 (2027-01-01), PROPOSAL: carbon fabric on the nose sheeting, reworked root saddle

`hang_150_v12.airplane.json` is `HANG_150_V11` (same geometry, loads, `xyz_ref`) with two changes.

| change | HANG_150_V11 | HANG_150_V12 |
|---|---|---|
| `main_wing` entry | 246.8 g | 268.8 g = bk 253.846 g (bk 0.18.24, merged) + covering 15 g (ESTIMATE, tensor scaled by 1.0591); CG [221.8, 0, 14.1] mm. New in the bk part: carbon fabric 80 g/m2 at +-45 deg on the 1 mm balsa D-box sheeting, in one piece from cap to cap around the nose, two plies up to s 150 mm, one ply outboard; 11.0 g per half with resin |
| root saddles | 5 g each, z 6 .. 18 mm, one 40 % fill share | 6.1 g each (ESTIMATE), z 3.9 .. 18 mm so that 3 mm stay below the D8 bore (proposal of the simulation side, not proven); solid material around the rod seat and the pin sleeve |
| battery x (centre) | 135.0 mm | 135.0 mm, NOT moved (see below) |
| total mass | 0.7737 kg | 0.7979 kg |

Saddle mass in three parts per side, PLA 1.24 g/cm3 (ASSUMPTION): rod seat 14 x 10 x 14 mm minus the D8 bore, 1.46 cm3, 1.8 g;
pin seat 11 x 10 x 11 mm minus the 5 mm sleeve bore, 1.01 cm3, 1.3 g; shell 0.8 mm over top, bottom (about 850 mm2 each) and
the flat face (112 x 12 mm), 2.4 cm3, 3.0 g. The part is not designed; wall thickness and seat sizes are the author's choice.
A run-out behind x 262 mm to the trailing edge (x 320 mm, gap 12 .. 19.5 mm) would add about 1.8 g per side as a shell
(hand calculation); it is NOT in this version.

**CG is 0.65 mm ahead of `xyz_ref`.** The wing became heavier and its CG moved 2.1 mm forward. Balancing to x 221.70 mm needs the
battery centre at 139.7 mm; it would then end 0.3 mm before the ESC (x 176 mm). The battery therefore stays at 135.0 mm
(5.0 mm before the ESC) and the balance gives CG [0.22105, 0, 0.00804] m at 0.7979 kg. 0.65 mm is 0.4 % of the root chord,
toward the stable side. The kernel takes `xyz_ref` (221.70 mm) as the reference point, so its stability values below do not
contain this shift.

`put_geometry`: 0 warnings, geometry_sha256 bad93037...8307.
Kernel (main, without the fix for #1637): neutral point unchanged; stall 7.53 m/s; best-glide speed 10.15 m/s, L/D max 20.58;
weathercock 0.0853 .. 0.0878; dihedral effect -0.0768 .. -0.0770; spiral doubling 6.1 .. 6.2 s. Touchdown trim and roll rate not recomputed.

Torsion (construction tool, F-S12, 4.2 Nm per half): fabric safety 2.93 at the root, 4.07 at s 157 mm; stiffness G t 2739 N/mm
against the proposed 1000 N/mm. Fabric shear modulus 30 GPa from a manufacturer table for heat-cured laminate at 50 % fibre
volume; shear strength 100 MPa is an ASSUMPTION of the construction side.

Open, this version is not ready to build:
- Hand-laid laminate reaches less fibre volume than the table values (assessment of the construction side's reviewer, no source);
  shear buckling of the thin skin and flutter are not checked.
- The battery has no room to trim the CG aft; the CG sits 0.65 mm ahead of the design point. Moving the ESC or the servos, or a
  few grams at the tail, would restore it. Not decided.
- The saddle's shape is not in the document (mass and box only); its drag is in no number. No sourced allowable for the printed
  seats: rod seat at most 233 N per side on 10 mm (106 N lift at 1.5 kg and 20 g plus 127 N from the couple with the pin,
  whether they add is unchecked, simulation side), pin sleeve 127 N.
- Unchanged: the covering mass is an estimate; pin load point in the pod is an assumption of the construction side.

### Addendum to HANG_150_V12 (2027-01-02): requirements from the flutter and buckling estimates

The version file is unchanged. These are requirements on the build that the geometry format has no field for; they apply to
the two aileron servos (`installations`, 9 g each at y +-0.50 m) and their linkages.

- **Aileron linkage: at least 0.5 Nm/rad per aileron, measured at the surface with the servo holding, and free of play.**
  Source: flutter estimate of the simulation side (da3Dalus-plugins#15, 2027-01-02; own code, beam elements with Theodorsen
  strips, p-k iteration; an estimate, not a clearance to fly). With the aileron free or inside its play the estimate shows a
  growing oscillation from about 14 m/s (12 m/s at 1.5 kg with 30 % less torsional stiffness); with 0.5 Nm/rad the lowest
  value is 74 m/s without damping (58 / 48 m/s with 30 / 50 % less torsional stiffness), against 54 m/s = 1.2 x 45 m/s.
  1 mm of play at a 10 mm horn is 5.7 deg.
- Option, not in the document: about 3 g of balance weight 10 mm ahead of the hinge per aileron. Not decided.
- Wing bending and torsion with the aileron fixed: flutter at 116 m/s (symmetric) and 130 m/s (antisymmetric), 78 m/s with
  half the torsional stiffness; no divergence. The winglet block (7.2 g, 50 mm behind the axis) costs about 40 m/s and should
  not get heavier.
- Not covered by the estimate: flaps (taken as fixed), elevator, rudder, tail boom.
- Buckling of the nose skin under shear and spanwise compression together (construction side, flat plate, curvature not
  counted): load factor 1.44 in the bay s 221 .. 259 mm against 1.5 wanted, at least 1.65 elsewhere. Open; nose ribs in
  mid-bay are the proposed remedy and would change the wing mass.
- Hand-laid laminate at 35 % fibre volume: strength per width unchanged by the rule of mixtures (ASSUMPTION of the construction
  side), about +7.6 g on the wing (ESTIMATE), not in `structure_mass`.
