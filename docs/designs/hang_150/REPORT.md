# Readiness dry run of the da3Dalus agent interface with a new design: HANG_150

Date 2026-12-27/28. Everything was called in-process through the MCP tools of `app/mcp_agent_server.py` (`fastmcp.Client` on the server object, as `app/tests/test_mcp_agent_put_geometry.py::call` does), against a new empty SQLite database in this directory (alembic head, airfoil seed: 1772 airfoils). No repository file was changed, `db/` was not touched, no server was started. Repository `main` at `e581dc4c` when the run began; `e2510b4f` (trim quantities, gh-1619) was merged during the run and the trim section below was computed on it.

This is a test of the tool. Nothing here judges the design.

Files in `docs/designs/hang_150/`:
`hang_150.airplane.json`, `hang_150.components.json`, `hang_150.md` (the delivered design, do not change), `candidate.airplane.json` / `candidate.components.json` (the same aircraft as written before `put_geometry`), `build2.py` (writes the document and all variants), `results.json` (all raw results in one file: `quantities` = every quantity of HANG_150, `trim`, `more` = mass sweep, powered points and variants, `evaluate_and_balance`, `urmodell`; the same data are also in `results_more.json`, `results_trim.json`, `results_eval.json`, `results_urmodell.json`), `results_first_attempt_step_fuselage.json`, `quantities_v2.json` (list_quantities), the run scripts and logs.

Superseded: 2.5 m. The 2.5 m candidate of the first brief was never computed; the span was corrected to at most 1.50 m before the first full run. Only a 1.48 m trapezoid pass exists from that phase (first database `dryrun_first_attempt.db`), not reported.

## 0. The candidate in one paragraph

HANG_150: span 1.475 m (1.490 m over the winglet tips), wing area 20.1 dm^2, aspect ratio 10.8, elliptical chord with straight trailing edge on 9 ribs per half, RG 15, flap inboard and aileron outboard, small winglets as a separate surface, V-tail (HT 14), pod and 10 mm boom, 0.768 kg with a T-Motor AT2308 KV1450, a generic 3S 1300 mAh pack and an APC 7x4F folding propeller. All choices and their basis: `hang_150.md`.

## 1. First findings for the conversation (kernel facts, no verdicts)

1. **Static margin at the document's CG** (x = 0.2211 m, 71 mm behind the root leading edge): textbook 0.100, pappas 0.187, avl 0.179. Neutral point: textbook 0.2356, pappas 0.2482, avl 0.2470 m. The kernel declares: fuselage not in the neutral point (`fuselage_not_modelled`), AVL value mesh-dependent (`avl_mesh_not_converged`). `evaluate(slope)`: start value 0.08 (mission preset), published first-flight value 0.15 (RC-Network, Model Aviation 2004), Drela 0.05 to 0.15.
2. **Trim (ruddervator as elevator, trailing edge down positive, AVL, gliding, no fuselage, no thrust):**

| speed m/s | trim at the design CG (static-margin-target 0.10 per world) deg | trim at x = 0.2211 m (`-measured`) deg |
|---|---|---|
| 7.5 | textbook -3.47, pappas -0.52, avl -0.81 | -3.47 |
| 8.0 | textbook -2.73, pappas -0.14, avl -0.39 | -2.73 |
| 9.0 | textbook -1.64, pappas 0.40, avl 0.21 | -1.64 |
| 10.0 | textbook -0.89, pappas 0.76, avl 0.60 | -0.89 |
| 12.0 | textbook 0.05, pappas 1.20, avl 1.09 | 0.05 |
| 15.0 | textbook 0.79, pappas 1.53, avl 1.46 | 0.79 |
| 20.0 | textbook 1.35, pappas 1.77, avl 1.73 | 1.35 |
| 25.0 | textbook 1.61, pappas 1.88, avl 1.85 | 1.61 |
| 28.0 | textbook 1.70, pappas 1.91, avl 1.89 | 1.70 |

   At V_md (10.08 m/s): textbook -0.84, pappas 0.79, avl 0.63 deg; measured CG -0.84 deg. At touchdown (7.74 m/s, flap 30 deg down): textbook 8.60, pappas 11.44, avl 11.17 deg; measured CG 8.60 deg. `elevator-reserve-touchdown` with `elevator-deflection-up` = -15 deg (the assumed stop): textbook 1.57, pappas 1.76, avl 1.74; measured 1.573.
   Reading: over the clean speed range the trim angle runs from -3.5 deg (trailing edge up) at 7.5 m/s to +1.7 to +1.9 deg at 28 m/s; the nose-up deflection the kernel needs at low speed stays far inside the assumed -15 deg stop. With the flap at 30 deg the trim is +8.6 to +11.4 deg (trailing edge DOWN), i.e. 57 to 76 % of the assumed +15 deg stop in the other direction: that is the number to look at when flap travel and ruddervator travel are set. Notices on every trim value: `trim_inviscid_linear` (real deflections are larger; unbounded below Re 7e4), `trim_no_stall`, `trim_thrust_neglected` (no thrust line in the geometry), `fuselage_not_modelled`. The three `-measured` values equal the textbook world because the document's CG was set from that world.

3. **Stall and approach speeds over the ballast range** (kernel; `aircraft-mass` passed in `values`, the notice `conflicting_mass` names the difference to the stored 0.768 kg):

| mass kg | wing loading g/dm^2 | stall clean m/s | stall flap 30 deg m/s | approach (1.3 V_S0) m/s | min-sink speed m/s | best-glide speed V_md m/s | L/D max | max rate of climb m/s | static T/W |
|---|---|---|---|---|---|---|---|---|---|
| 0.768 | 38.2 | 7.33 | 7.04 | 9.15 | 8.56 | 10.08 | 19.9 | 7.19 | 0.84 |
| 0.918 | 45.7 | 7.99 | 7.66 | 9.95 | 9.41 | 11.22 | 20.7 | 5.98 | 0.71 |
| 1.068 | 53.1 | 8.59 | 8.23 | 10.70 | 10.20 | 12.27 | 21.3 | 5.11 | 0.61 |
| 1.700 | 84.6 | 10.76 | 10.32 | 13.42 | 13.07 | 16.03 | 23.2 | 3.05 | 0.38 |

   1.70 kg is near the F3F loading limit (75 g/dm^2 on wing plus projected tail area, 23.6 dm^2 by my own sum: 1.77 kg); 0.3 kg of ballast is what `hang_150.md` suggests.

4. **Climb with the drive at 0.768 kg:** `max-rate-of-climb` 7.19 m/s at `best-rate-of-climb-speed` 15.4 m/s; `max-climb-angle` 43.0 deg at 6.88 m/s (the kernel notes that this optimum lies on the stall corner); `static-thrust-to-weight` 0.84; `max-level-speed` 28.7 m/s. Height per burst is not a canon quantity. Estimate from the steady climb rate times time, nothing subtracted (no acceleration, no pull-up, constant pack voltage): **72 m in 10 s, 216 m in 30 s**.
5. **Motor run at full throttle:** not a canon quantity (`battery-current`, `battery-power`, `endurance-*` are level-flight part load: `battery-current` 4.6 A at 25 m/s, `endurance-estimate` 5501 s). Derived by me from the kernel's full-throttle `motor-torque` Q with I = Q K_v pi/30 + I_0 (the motor model the kernel's route B states), 80 % of 1300 mAh usable (my assumption):

| speed m/s | thrust N | propeller speed 1/s | motor torque N m | current A (derived) | electrical power W (derived, 11.1 V) | run time s (derived) |
|---|---|---|---|---|---|---|
| 0.0 | 6.36 | 244 | 0.0685 | 11.2 | 124 | 334 |
| 5.0 | 5.75 | 243 | 0.071 | 11.6 | 129 | 323 |
| 10.0 | 4.98 | 243 | 0.0708 | 11.6 | 128 | 324 |
| 12.0 | 4.63 | 244 | 0.0696 | 11.4 | 126 | 329 |
| 15.0 | 4.08 | 244 | 0.0669 | 11.0 | 122 | 342 |
| 20.0 | 3.06 | 247 | 0.0591 | 9.8 | 109 | 383 |
| 25.0 | 1.98 | 251 | 0.0475 | 8.0 | 89 | 467 |
| 30.0 | 0.873 | 256 | 0.0325 | 5.7 | 64 | 652 |

   `battery-current-allowed` is 39 A; the 12 A ESC of the document is not read by the kernel.
6. **The three largest uncertainties of this document:**
   - Reynolds number at the tip and the winglet: the kernel attaches `warning:reynolds_outside_band` to every aerodynamic value because 100 % of the winglet area runs below Re 30000 (Re 12000 to 21000 at the speeds of the named points), and `notice:reynolds_bubble_sensitive` for the V-tail (Re about 47000 to 67000 at its MAC) and, in the landing configuration, for the main wing (Re 67000 at the MAC near stall).
   - Every mass and position is an estimate; the CG of the mass sum (and so the battery position that makes it meet the target) carries that.
   - The CG height (z of `xyz_ref`) is the z of that mass sum, an assumption.

## 2. What the kernel says about HANG_150: every quantity

One `compute` call per quantity, in this order, mass 0.768 kg, sea level. Inputs passed where the quantity needs them: flight-speed 25 m/s, load-factor 1, angle-of-attack 3 deg, flap-deflection-landing 30, flap-deflection-takeoff 5, aileron-deflection 20, elevator-deflection-up -12, elevator-deflection-down 12, rudder-deflection 15, cruise-speed-target 25, roll-rate-target-approach 90, roll-rate-target-cruise 360, stall-speed-target 7, crow-aileron-deflection 15, crow-flap-deflection 45, centre-of-gravity-measured 0.2211 m. Seconds are wall time of the call; results are cached inside the process, so a quantity that shares a solver run with an earlier one shows about 0 s. Notices: `n:` = notice, `W:` = warning; the texts are in section 7.

| quantity | value / interval over worlds | unit | status | notices | seconds |
|---|---|---|---|---|---|
| `wing-span` | 1.475 | m | ok | - | 0.0 |
| `wing-reference-area` | 0.201 | m^2 | ok | - | 0.0 |
| `mean-aerodynamic-chord` | 0.1446 | m | ok | - | 0.0 |
| `mean-geometric-chord` | 0.1363 | m | ok | - | 0.0 |
| `aspect-ratio` | 10.83 | 1 | ok | - | 0.0 |
| `wing-loading` | 37.46 | N/m^2 | ok | - | 0.0 |
| `weight` | 7.532 | N | ok | - | 0.0 |
| `max-lift-coefficient` | 1.14 | 1 | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 3.4 |
| `stall-speed` | 7.326 | m/s | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 0.0 |
| `max-lift-coefficient-landing` | 1.236 | 1 | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 9.0 |
| `stall-speed-landing` | 7.036 | m/s | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 0.0 |
| `minimum-sink-speed` | 8.564 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 2.0 |
| `minimum-drag-speed` | 10.08 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 2.2 |
| `max-lift-to-drag-ratio` | 19.93 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 0.0 |
| `neutral-point` | [0.2356 .. 0.2482] | m | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 7.0 |
| `static-margin-measured` | [0.1 .. 0.1874] | 1 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `horizontal-tail-volume` | [0.4728 .. 0.485] | 1 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `vertical-tail-volume` | [0.0267 .. 0.02739] | 1 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `weathercock-stability-md` | [0.05382 .. 0.05581] | 1/rad | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 5.0 |
| `dihedral-effect-md` | [-0.1096 .. -0.1095] | 1/rad | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `spiral-doubling-time-md` | [7.615 .. 7.774] | s | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `roll-rate-cruise` | 644.1 (one world) | deg/s | ok | W:avl_roll_rate_beyond_range, n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:world_outside_validity | 27.0 |
| `roll-rate-approach` | 244.6 (one world) | deg/s | ok | W:avl_roll_rate_beyond_range, W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:world_outside_validity | 26.3 |
| `static-thrust-to-weight` | 0.844 | 1 | ok | n:powertrain_route_winding_resistance | 0.0 |
| `max-rate-of-climb` | 7.193 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powered_speeds_skipped, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 68.1 |
| `max-climb-angle` | 42.98 | deg | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powered_speeds_skipped, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 69.8 |
| `max-level-speed` | 28.7 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 5.0 |
| `endurance-estimate` | 5502 | s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.4 |
| `max-endurance` | 5505 | s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 7.9 |
| `sink-rate` | 3.531 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 14.0 |
| `lift-coefficient` | 0.09786 | 1 | ok | - | 0.0 |
| `hinge-moment` | per surface (below) | N*m | ok | n:avl_body_equivalent_round, n:hinge_moment_inviscid_estimate, n:hinge_moment_pitch_untrimmed, n:reynolds_bubble_sensitive | 10.6 |
| `approach-speed` | 9.147 | m/s | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 0.1 |
| `zero-lift-drag-coefficient` | 0.01338 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.1 |
| `oswald-efficiency` | 0.6348 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.1 |
| `lift-coefficient-best-glide` | 0.6019 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 0.0 |
| `lift-coefficient-minimum-sink` | 0.8339 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.0 |
| `advance-ratio` | 0.5606 | 1 | ok | n:powertrain_route_winding_resistance | 0.1 |
| `aileron-deflection-required-approach` | 8.687 (one world) | deg | ok | W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:world_outside_validity | 34.1 |
| `aileron-deflection-required-cruise` | 11.49 (one world) | deg | ok | n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:world_outside_validity | 26.1 |
| `air-density` | 1.225 | kg/m^3 | ok | - | 0.0 |
| `alpha-break` | 11.58 | deg | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 0.1 |
| `angle-of-attack-best-glide` | 2.744 | deg | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 0.0 |
| `angle-of-attack-minimum-sink` | 5.215 | deg | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.0 |
| `angle-of-attack-stall` | 10.14 | deg | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 0.0 |
| `battery-c-rate` | 30 | 1/h | ok | - | 0.0 |
| `battery-capacity` | 14.43 | Wh | ok | - | 0.0 |
| `battery-charge-capacity` | 1300 | mAh | ok | - | 0.0 |
| `battery-current` | 4.629 | A | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.3 |
| `battery-current-allowed` | 39 | A | ok | - | 0.0 |
| `battery-mass` | 0.11 | kg | ok | - | 0.0 |
| `battery-power` | 51.38 | W | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `battery-voltage` | 11.1 | V | ok | - | 0.0 |
| `best-angle-of-climb-speed` | 6.879 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powered_speeds_skipped, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `best-rate-of-climb-speed` | 15.37 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powered_speeds_skipped, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `break-load-factor-negative` | no value | 1 | error: `not_implemented` | - | 3.2 |
| `break-load-factor-positive` | no value | 1 | error: `not_implemented` | - | 0.0 |
| `butterfly-approach-speed-curve` | no value | m/s | error: `unsupported_configuration` | - | 19.3 |
| `butterfly-glide-angle-curve` | no value | deg | error: `unsupported_configuration` | - | 19.7 |
| `butterfly-max-mix` | no value | 1 | error: `unsupported_configuration` | - | 23.7 |
| `butterfly-stall-speed-curve` | no value | m/s | error: `unsupported_configuration` | - | 22.4 |
| `cell-voltage-nominal` | 3.7 | V | ok | - | 0.0 |
| `centre-of-gravity-design` | [0.2211 .. 0.2337] | m | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `dihedral-effect-app` | [-0.09582 .. -0.09561] | 1/rad | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_body_equivalent_round, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:spiral_halving_time_reported | 1.3 |
| `dihedral-effect-mp` | [-0.1244 .. -0.1243] | 1/rad | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.5 |
| `dive-speed` | no value | m/s | error: `outside_propeller_table` | - | 3.6 |
| `drag-coefficient-parabolic` | 0.01382 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.0 |
| `drag-force` | 1.929 | N | ok | n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `dynamic-pressure` | 382.8 | Pa | ok | - | 0.0 |
| `dynamic-viscosity` | 1.789e-05 | Pa*s | ok | - | 0.0 |
| `endurance-at-cruise-target` | 1011 | s | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.3 |
| `horizontal-tail-arm` | [0.4888 .. 0.5014] | m | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.0 |
| `induced-drag-factor` | 0.04631 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.0 |
| `inverted-max-lift-coefficient` | -0.5666 | 1 | ok | W:reynolds_outside_band | 3.5 |
| `lift-curve-slope-best-glide` | 6.359 | 1/rad | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 1.2 |
| `lift-curve-slope-minimum-sink` | 5.301 | 1/rad | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 1.2 |
| `lift-force` | 49.84 | N | ok | n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.0 |
| `lift-to-drag-ratio` | 25.84 | 1 | ok | n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.0 |
| `maneuvering-speed` | 22.36 | m/s | ok | n:default_target_used, n:reynolds_bubble_sensitive | 0.0 |
| `max-lift-coefficient-takeoff` | 1.191 | 1 | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 4.8 |
| `max-lift-to-drag-probe` | 20.09 | 1 | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.0 |
| `max-mass-structure` | no value | kg | error: `not_implemented` | - | 0.0 |
| `max-range` | 5.015e+04 | m | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `max-sustained-turn-rate` | 194.4 | deg/s | ok | W:reynolds_outside_band, n:default_target_used, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 207.8 |
| `max-sustained-turn-rate-speed` | 18.48 | m/s | ok | W:reynolds_outside_band, n:default_target_used, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `min-sustained-turn-radius` | 5.258 | m | ok | W:reynolds_outside_band, n:default_target_used, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 256.5 |
| `min-sustained-turn-radius-speed` | 17.45 | m/s | ok | W:reynolds_outside_band, n:default_target_used, n:induced_drag_viscous_factor_removed, n:powered_limit_declared, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `minimum-drag-speed-probe` | 10.67 | m/s | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:polar_fit_residual, n:reynolds_bubble_sensitive | 0.1 |
| `motor-circuit-resistance` | 0.09 | ohm | ok | - | 0.0 |
| `motor-efficiency` | 0.8 | 1 | ok | - | 0.0 |
| `motor-max-power` | 250 | W | ok | - | 0.0 |
| `motor-no-load-current` | 0.8 | A | ok | - | 0.0 |
| `motor-torque` | 0.04752 | N*m | ok | n:powertrain_route_winding_resistance | 0.0 |
| `motor-voltage-constant` | 1450 | rpm/V | ok | - | 0.0 |
| `predicted-battery-mass` | 0.03571 | kg | ok | - | 0.0 |
| `propeller-diameter` | 0.1778 | m | ok | - | 0.0 |
| `propeller-speed` | 250.8 | 1/s | ok | n:powertrain_route_winding_resistance | 0.0 |
| `propeller-speed-part-load` | 223.3 | 1/s | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `range-at-cruise-target` | 2.528e+04 | m | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `range-estimate` | 5.009e+04 | m | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `roll-due-to-yaw-rate-mp` | [0.2091 .. 0.2111] | 1/rad | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `roll-rate-nondimensional-approach` | 0.3443 (one world) | 1 | ok | W:avl_roll_rate_beyond_range, W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:world_outside_validity | 0.1 |
| `rudder-roll-authority-md` | no value | 1 | not_applicable: `condition_not_met` | - | 0.1 |
| `rudder-roll-authority-mp` | no value | 1 | not_applicable: `condition_not_met` | - | 0.1 |
| `spanwise-bending-moment` | curve, 26 points | N*m | ok | n:spanwise_loads_scope | 0.5 |
| `spanwise-lift-distribution` | curve, 24 points | N/m | ok | n:spanwise_loads_scope | 0.0 |
| `spanwise-shear-force` | curve, 26 points | N | ok | n:spanwise_loads_scope | 0.0 |
| `speed-of-sound` | 340.3 | m/s | ok | - | 0.0 |
| `spiral-criterion-app` | [0.000504 .. 0.0005347] | 1/rad^2 | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_body_equivalent_round, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:spiral_halving_time_reported | 0.1 |
| `spiral-criterion-md` | [-0.003562 .. -0.003384] | 1/rad^2 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.1 |
| `spiral-criterion-mp` | [-0.005554 .. -0.005298] | 1/rad^2 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `spiral-doubling-time-app` | [-42.5 .. -38.77] | s | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_body_equivalent_round, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:spiral_halving_time_reported | 0.1 |
| `spiral-doubling-time-mp` | [4.6 .. 4.688] | s | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `spiral-parameter-md` | [1.101 .. 1.129] | 1 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `spiral-parameter-mp` | [0.7945 .. 0.8151] | 1 | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `stall-break-width` | 1.443 | deg | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 0.0 |
| `stall-speed-takeoff` | 7.168 | m/s | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 0.0 |
| `takeoff-speed` | 7.884 | m/s | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 0.0 |
| `thrust-at-airspeed` | 1.978 | N | ok | n:powertrain_route_winding_resistance | 0.0 |
| `thrust-coefficient` | 0.02568 | 1 | ok | n:powertrain_route_winding_resistance | 0.0 |
| `thrust-demand-ratio` | 0.4711 | 1 | ok | n:induced_drag_viscous_factor_removed, n:powertrain_route_winding_resistance, n:reynolds_bubble_sensitive | 0.0 |
| `touchdown-speed` | 7.74 | m/s | ok | W:flap_confidence_low, W:reynolds_outside_band, n:control_surface_fit_range_unknown, n:default_target_used, n:hinge_line_averaged, n:reynolds_bubble_sensitive | 0.0 |
| `turn-sideslip` | no value | deg | not_applicable: `condition_not_met` | - | 0.1 |
| `turn-sideslip-gain` | no value | 1 | not_applicable: `condition_not_met` | - | 0.1 |
| `vertical-tail-arm` | [0.4888 .. 0.5014] | m | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed | 0.1 |
| `weathercock-stability-app` | [0.04988 .. 0.05177] | 1/rad | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_body_equivalent_round, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:spiral_halving_time_reported | 0.1 |
| `weathercock-stability-mp` | [0.05563 .. 0.05763] | 1/rad | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:avl_body_equivalent_round, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.1 |
| `wing-loading-limit-stall` | 34.2 | N/m^2 | ok | W:reynolds_outside_band, n:reynolds_bubble_sensitive | 0.0 |
| `zero-lift-angle-best-glide` | -1.873 | deg | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed | 0.0 |
| `zero-lift-angle-minimum-sink` | -1.608 | deg | ok | W:reynolds_outside_band, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive | 0.0 |
| `elevator-deflection-trim-md` | [-0.8424 .. 0.788] | deg | ok | W:avl_mesh_not_converged, W:reynolds_outside_band, n:default_target_used, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `elevator-deflection-trim-md-measured` | -0.8434 | deg | ok | W:reynolds_outside_band, n:fuselage_not_modelled, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `elevator-deflection-trim-touchdown` | [8.6 .. 11.44] | deg | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `elevator-deflection-trim-touchdown-measured` | 8.598 | deg | ok | W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `elevator-reserve-touchdown` | [1.573 .. 1.763] | 1 | ok | W:avl_mesh_not_converged, W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:induced_drag_viscous_factor_removed, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `elevator-reserve-touchdown-measured` | 1.573 | 1 | ok | W:flap_confidence_low, W:reynolds_outside_band, n:avl_flap_linearised, n:control_surface_fit_range_unknown, n:default_target_used, n:fuselage_not_modelled, n:hinge_line_averaged, n:reynolds_bubble_sensitive, n:trim_inviscid_linear, n:trim_no_stall, n:trim_thrust_neglected | 35.4 (7 in one call) |
| `climb-rate-over-mass`, `max-mass-level-flight`, `max-mass-lift-off` (long runs) | not obtained | m/s, kg, kg | `climb-rate-over-mass` was started with `include_long_runs=true` at 00:15:48 and had not returned after 4 min 45 s, when I stopped it; the other two were not started | - | > 285 |

Hinge moments (N m) at 25 m/s, n = 1, deflections as above:

| surface | role | N m |
|---|---|---|
| main_wing.aileron_right | aileron | 0.0297 |
| main_wing.aileron_left | aileron | -0.0808 |
| v_tail.ruddervator_right | elevator_up | 0.0169 |
| v_tail.ruddervator_right | elevator_down | -0.0153 |
| v_tail.ruddervator_right | rudder | -0.0121 |
| v_tail.ruddervator_left | elevator_up | 0.0169 |
| v_tail.ruddervator_left | elevator_down | -0.0153 |
| v_tail.ruddervator_left | rudder | 0.0145 |
| main_wing.flap_right | flap_takeoff | -0.0407 |
| main_wing.flap_right | flap_landing | -0.1036 |
| main_wing.flap_left | flap_takeoff | -0.0407 |
| main_wing.flap_left | flap_landing | -0.1036 |

Interval values per world:

- `neutral-point`: textbook 0.2356, pappas 0.2482, avl 0.247
- `static-margin-measured`: textbook 0.1, pappas 0.1874, avl 0.1789
- `centre-of-gravity-design`: textbook 0.2211, pappas 0.2337, avl 0.2325
- `horizontal-tail-volume`: textbook 0.485, pappas 0.4728, avl 0.4739
- `vertical-tail-volume`: textbook 0.02739, pappas 0.0267, avl 0.02676
- `weathercock-stability-md`: textbook 0.05581, pappas 0.05382, avl 0.05402
- `dihedral-effect-md`: textbook -0.1095, pappas -0.1096, avl -0.1096
- `spiral-doubling-time-md`: textbook 7.615, pappas 7.774, avl 7.758
- `spiral-doubling-time-mp`: textbook 4.6, pappas 4.688, avl 4.679
- `spiral-doubling-time-app`: textbook -42.5, pappas -38.77, avl -39.11
- `roll-rate-cruise`: aerobuildup 644.1
- `roll-rate-approach`: aerobuildup 244.6
- `aileron-deflection-required-cruise`: aerobuildup 11.49

Errors and non-values, with the kernel's message:

- `break-load-factor-negative`: `not_implemented`: `spar-break-load-factor` is in the canon, not in the kernel yet.
- `break-load-factor-positive`: `not_implemented`: `spar-break-load-factor` is in the canon, not in the kernel yet.
- `butterfly-approach-speed-curve`: `unsupported_configuration`: the stall speed stays below the approach speed 9.147 m/s up to full crow (V_S0(1) = 8.353 m/s): there is no largest mix, the airplane is fully mixable
- `butterfly-glide-angle-curve`: `unsupported_configuration`: the stall speed stays below the approach speed 9.147 m/s up to full crow (V_S0(1) = 8.353 m/s): there is no largest mix, the airplane is fully mixable
- `butterfly-max-mix`: `unsupported_configuration`: the stall speed stays below the approach speed 9.147 m/s up to full crow (V_S0(1) = 8.353 m/s): there is no largest mix, the airplane is fully mixable
- `butterfly-stall-speed-curve`: `unsupported_configuration`: the stall speed stays below the approach speed 9.147 m/s up to full crow (V_S0(1) = 8.353 m/s): there is no largest mix, the airplane is fully mixable
- `dive-speed`: `outside_propeller_table`: the dive left the propeller table at 34 m/s before the zero-lift drag (1.548 N) reached the weight (7.532 N) plus the thrust: the propeller table does not cover 34 m/s, so the full-throttle thrust is not available there (no extrapolation).
- `max-mass-structure`: `not_implemented`: `max-mass-structure` is in the canon, not in the kernel yet.
- `rudder-roll-authority-md`: not applicable: The aircraft does not satisfy `has_no_aileron`.
- `rudder-roll-authority-mp`: not applicable: The aircraft does not satisfy `has_no_aileron`.
- `turn-sideslip`: not applicable: The aircraft does not satisfy `has_no_aileron`.
- `turn-sideslip-gain`: not applicable: The aircraft does not satisfy `has_no_aileron`.
- `elevator-deflection-trim-*`, `elevator-reserve-touchdown*`: on main since `e2510b4f`; computed, see section 1.

## 3. Speed polar, turns and ballast (looped by hand: one `compute` of `sink-rate` per speed)

`sink-rate` (m/s) / lift coefficient at the speed, n = 1:

| mass kg | 8.0 m/s | 9.0 m/s | 10.0 m/s | 12.0 m/s | 15.0 m/s | 20.0 m/s | 25.0 m/s | 30.0 m/s | 40.0 m/s |
|---|---|---|---|---|---|---|---|---|---|
| 0.768 | 0.47 / 0.96 | 0.47 / 0.76 | 0.50 / 0.61 | 0.61 / 0.42 | 0.93 / 0.27 | 1.89 / 0.15 | 3.53 / 0.10 | 6.00 / 0.07 | 14.07 / 0.04 |
| 0.918 | 0.51 / 1.14 | 0.50 / 0.90 | 0.51 / 0.73 | 0.58 / 0.51 | 0.80 / 0.32 | 1.54 / 0.18 | 2.82 / 0.12 | 4.76 / 0.08 | 11.09 / 0.05 |
| 1.068 | 0.56 / 1.33 | 0.53 / 1.05 | 0.53 / 0.85 | 0.57 / 0.59 | 0.73 / 0.38 | 1.32 / 0.21 | 2.35 / 0.14 | 3.92 / 0.09 | 9.08 / 0.05 |
| 1.700 | 0.80 / 2.12 | 0.73 / 1.67 | 0.68 / 1.35 | 0.64 / 0.94 | 0.66 / 0.60 | 0.91 / 0.34 | 1.43 / 0.22 | 2.25 / 0.15 | 4.99 / 0.08 |

The kernel returns a value above the maximum lift coefficient (1.14): e.g. C_L 1.33 at 8 m/s and 1.068 kg, C_L 2.1 at 8 m/s and 1.70 kg. `sink-rate` reads the fitted parabola and has no stall check.

With a load factor (`load-factor` = 1/cos(bank)): the kernel's `sink-rate` is V C_D / C_L (`aero_kernel/formulas/sink_rate.py:91`). At n > 1 that is V D / L = V D / (n W), which is 1/n of the height-loss rate V D / W of a steady turn. Both columns:

| mass kg | case | kernel `sink-rate` m/s | times n (height loss rate, my multiplication) m/s | C_L |
|---|---|---|---|---|
| 0.768 | 20.0 m/s, 60.0 deg bank (n = 2.00) | 1.16 | 2.32 | 0.31 |
| 0.768 | 20.0 m/s, 70.0 deg bank (n = 2.92) | 1.01 | 2.96 | 0.45 |
| 0.768 | 30.0 m/s, 60.0 deg bank (n = 2.00) | 3.14 | 6.28 | 0.14 |
| 0.768 | 30.0 m/s, 70.0 deg bank (n = 2.92) | 2.30 | 6.71 | 0.20 |
| 0.918 | 20.0 m/s, 60.0 deg bank (n = 2.00) | 1.02 | 2.05 | 0.37 |
| 0.918 | 20.0 m/s, 70.0 deg bank (n = 2.92) | 0.96 | 2.81 | 0.53 |
| 0.918 | 30.0 m/s, 60.0 deg bank (n = 2.00) | 2.55 | 5.09 | 0.16 |
| 0.918 | 30.0 m/s, 70.0 deg bank (n = 2.92) | 1.92 | 5.60 | 0.24 |
| 1.068 | 20.0 m/s, 60.0 deg bank (n = 2.00) | 0.95 | 1.90 | 0.43 |
| 1.068 | 20.0 m/s, 70.0 deg bank (n = 2.92) | 0.95 | 2.78 | 0.62 |
| 1.068 | 30.0 m/s, 60.0 deg bank (n = 2.00) | 2.15 | 4.31 | 0.19 |
| 1.068 | 30.0 m/s, 70.0 deg bank (n = 2.92) | 1.67 | 4.90 | 0.28 |
| 1.700 | 20.0 m/s, 60.0 deg bank (n = 2.00) | 0.91 | 1.82 | 0.68 |
| 1.700 | 20.0 m/s, 70.0 deg bank (n = 2.92) | 1.10 | 3.21 | 0.99 |
| 1.700 | 30.0 m/s, 60.0 deg bank (n = 2.00) | 1.43 | 2.85 | 0.30 |
| 1.700 | 30.0 m/s, 70.0 deg bank (n = 2.92) | 1.29 | 3.78 | 0.44 |

Timing: 52 `sink-rate` calls, 41 s in total, slowest 10.6 s (the first of each mass), the others about 0.0 s.

## 4. `evaluate` and `balance`

Common to every mission (values at 0.768 kg): neutral point per world as above, conservative world `neutral-point=textbook`; current CG origin `balance` ("The CG of the placed masses: balance is complete."), x = 0.2211 m, static margin per world textbook 0.100, pappas 0.187, avl 0.179. First call 22 s (neutral point), later calls 0.1 to 0.3 s, 10 s with another mass.

| mission argument | runs as family | class rules (rule: status, value against limit) | start value of the static margin |
|---|---|---|---|
| slope | slope | none (a family) | 0.08 |
| F3F | slope | surface-area: information (limit 150.0 dm^2); mass: met (0.768 vs 5.0 kg); loading: information (limit 75.0 g/dm^2); loading-min: information; wingspan: information; nose-radius: information (limit 7.5 mm); onboard-sensed-control: information; flight-data-devices: information; ballast: information | 0.08 |
| F3G | electric_glider | wingspan: not_met (1.475 vs 2.8 m); mass: met (0.768 vs 5.0 kg); loading: information; surface-area: information; energy: information (limit 351.0 W*min); motor-run-time: information (limit 30.1 s); battery-voltage: information (limit 42.0 V); nose-radius: information (limit 6.0 mm); logger: information | none: No mission preset carries the mission `electric_glider`; pass static_margin_target for a target. |
| F3K | throw_glider | wingspan: met (1475 vs 1500.0 mm); mass: not_met (768 vs 600.0 g); surface-area: information; loading: information; nose-radius: information (limit 5.0 mm); onboard-gyros-variometers: information; ballast: information | none: No mission preset carries the mission `throw_glider`; pass static_margin_target for a target. |
| F5K | throw_glider | wingspan: met (1475 vs 1500.0 mm); mass: not_met (768 vs 600.0 g); loading-min: information (limit 12.0 g/dm^2); battery-cells: information (limit 3.0 cells); automatic-control: information; surface-area: information; wingspan-min: information; mass-min: information; nose-radius: information | none: No mission preset carries the mission `throw_glider`; pass static_margin_target for a target. |
| F3F_ballast_1.068kg | slope | surface-area: information (limit 150.0 dm^2); mass: met (1.068 vs 5.0 kg); loading: information (limit 75.0 g/dm^2); loading-min: information; wingspan: information; nose-radius: information (limit 7.5 mm); onboard-sensed-control: information; flight-data-devices: information; ballast: information | 0.08 |
| F3F_ballast_1.70kg | slope | surface-area: information (limit 150.0 dm^2); mass: met (1.7 vs 5.0 kg); loading: information (limit 75.0 g/dm^2); loading-min: information; wingspan: information; nose-radius: information (limit 7.5 mm); onboard-sensed-control: information; flight-data-devices: information; ballast: information | 0.08 |

- **Class rules:** only span and mass are compared (`met` / `not_met`). Loading, surface area, nose radius, energy, motor run time, battery voltage and cell count are `information`: the limit is shown, the design's value is not computed. F3F: mass met; the 75 g/dm^2 loading limit is not checked, also not at 1.70 kg. F3G: span not met (1.475 m against at least 2.8 m). F3K and F5K: span met with the kernel's 1475.4 mm, mass not met (768 g against 600 g). The span compared is `wing-span`, which leaves out the separate winglet surface; over the winglet tips the document measures 1490.4 mm.
- **Mission position (slope):** start value 0.08 from mission preset `slope_soarer` (target_static_margin), the single author of mission default values (ADR 0022); published values naming the mission: first flight 0.15 (RC-Network wiki, gliders); general sources: Model Aviation 2004 (start 0.15), Drela 2009 (0.05 to 0.15, 0 the practical aft limit); fleet examples: DARDO, FORCE_FOUR, VOODOO, LITTLE_PLANK_III with their plan CG marks ("4 flown plan model(s) of the mission `slope` with the designer's CG mark(s), each mark's static margin per neutral-point world. Examples, not a range.").
- **Missions without a start value:** `electric_glider` (so F3G) and `throw_glider` (so F3K, F5K): "No mission preset carries the mission ...; pass static_margin_target for a target."
- **Measures (slope):** target 0.08: CG 0.2240 m in the conservative world (74.0 mm behind the root leading edge); first_flight 0.15: CG 0.2139 m in the conservative world (63.9 mm behind the root leading edge). With `static_margin_target` 0.06, `battery_stroke_m` [0.03, 0.03] and `ballast_x_m` 0.02 the answer adds what the battery and ballast deliver (raw in `results_eval.json`, key `f3f_cg_measured_target6_stroke`).
- **Dynamic block without simulation figures:** `dynamic` is null when no `dynamic_figures` are passed. With an empty figure list and the right `geometry_sha256` it returns the frame only: source "supplied by the caller; not computed by da3Dalus", no figures, and `fleet_source` (repository szymansk/da3Dalus_simulation, commit ebb1ac70, 35 models, the two caveats).
- **Directional block:** `weathercock-stability-md` per world {"neutral-point=textbook": 0.055814, "neutral-point=pappas": 0.053824, "neutral-point=avl": 0.054017} next to the plan fleet (AVL world: median 0.0393, min -0.0013, max 0.1047, n = 34); no bound, no verdict.
- **No mission:** "No mission was given, so no position can be stated: evaluation is per mission (an aerobatic model may be neutrally stable, a trainer should not be). The values ..."
- **Unknown mission `hang`** (the selection graph's id for slope): refused with the list of class ids and families.
- **`balance`:** complete; total 0.768 kg; CG [0.2211, 0.0, 0.011] m; inside `cg_target` [0.2182, 0.224] m. The first version was reported incomplete until the separate `winglet` surface had its own `structure_mass` entry (`structures_without_mass: ['winglet']`).

## 5. Variants: planform, winglets, hinge line, fuselage, controls, drive data

Each variant is a new aircraft (`put_geometry` never replaces), same masses and CG target.

| quantity | HANG_150 (ellipse, straight TE, winglet surface) | v-ellipse-nowinglet | v-ellipse-winglet-sections | v-trapezoid-nowinglet |
|---|---|---|---|---|
| `wing-span` | 1.475 | 1.475 | 1.567 | 1.481 |
| `wing-reference-area` | 0.201 | 0.201 | 0.2038 | 0.211 |
| `aspect-ratio` | 10.83 | 10.83 | 12.05 | 10.39 |
| `mean-aerodynamic-chord` | 0.1446 | 0.1446 | 0.1431 | 0.1454 |
| `neutral-point` | [0.2356 .. 0.2482] | [0.2356 .. 0.2482] | [0.2368 .. 0.2496] | [0.229 .. 0.241] |
| `weathercock-stability-md` | [0.05382 .. 0.05581] | [0.05375 .. 0.0554] | [0.04755 .. 0.04954] | [0.05194 .. 0.05343] |
| `dihedral-effect-md` | [-0.1096 .. -0.1095] | [-0.09588 .. -0.09582] | [-0.1267 .. -0.1266] | [-0.09517 .. -0.0951] |
| `max-lift-to-drag-ratio` | 19.93 | 20.14 | 20.46 | 20.07 |
| `oswald-efficiency` | 0.6348 | 0.6366 | 0.5925 | 0.655 |
| `induced-drag-factor` | 0.04631 | 0.04618 | 0.04458 | 0.04676 |
| `zero-lift-drag-coefficient` | 0.01338 | 0.01313 | 0.01326 | 0.01306 |
| `minimum-sink-speed` | 8.564 | 8.576 | 8.534 | 8.404 |
| `stall-speed` | 7.326 | 7.327 | 7.318 | 7.153 |
| `max-lift-coefficient` | 1.14 | 1.139 | 1.127 | 1.139 |
| `spiral-doubling-time-md` | [7.615 .. 7.774] | [6.504 .. 6.566] | [11.45 .. 11.96] | [6.1 .. 6.152] |
| seconds for these quantities | 18 | 22 | 24 | 14 |
| notices beyond the main document's | - | - | - | - |

- **v-ellipse-quarterchord** {"line": "quarter"}: `put_geometry` refused: {"__tool_error__": "ToolError: The document was refused and nothing was written. Fix every violation below and call put_geometry again:\n- [schema:type] wings[\"main_wing\"].x_secs[5].trailing_edge_device: {'name': 'aileron', 'role': 'aileron', 'rel_chord_root': 0.98947767, 'rel_chord_tip': 1.16674846, 'symmetric': False, 'deflection_deg': 0.0, 'positive_deflection_deg': 20.0, 'negative_deflection_deg': 20.0} is not of type 'null'\n- [schema:type] wings[\"main_wing\"].x_secs[6].control_surface: {'name': 'aileron', 'hinge_point': 1.16674846, 'symmetric': False, 'deflection': 0.0} is not of type 'null'\n- [schema:type] wings[\"main_wing\"].x_secs[6].trailing_edge_device: {'name': 'aileron', 'role': 'aileron', 'rel_chord_root': 1.16674846, 'rel_chord_tip': 1.50084616, 'symmetric': False, 'deflection_deg': 0.0, 'positive_deflection_deg': 20.0, 'negative_deflection_deg': 20.0} is not of type 

- **v-fuselage-step** {"fuselage": "one_body"}: `neutral-point` [0.2356 .. 0.2482] m; `weathercock-stability-md` no value 1/rad [`unsupported_configuration`: the fuselage 'fuselage' has two sections at the same x]; `dihedral-effect-md` no value 1/rad [`unsupported_configuration`: the fuselage 'fuselage' has two sections at the same x]; `max-lift-to-drag-ratio` 19.94 1; `zero-lift-drag-coefficient` 0.01336 1; `spiral-doubling-time-md` no value s [`unsupported_configuration`: the fuselage 'fuselage' has two sections at the same x]; `hinge-moment` no value N*m [`unsupported_configuration`: the fuselage 'fuselage' has two sections at the same x]

- **v-fuselage-two-bodies** {"fuselage": "two_bodies"}: `neutral-point` [0.2356 .. 0.2482] m; `weathercock-stability-md` [0.05697 .. 0.05894] 1/rad; `dihedral-effect-md` [-0.1118 .. -0.1117] 1/rad; `max-lift-to-drag-ratio` 19.63 1; `zero-lift-drag-coefficient` 0.01379 1; `spiral-doubling-time-md` [7.484 .. 7.62] s; `hinge-moment` per surface (below) N*m call warnings: [{"code": "notice:design_load_case_not_used", "message": "hinge-moment computed at flight-speed = 25.0 (caller), load-factor = 1.0 (caller), not at the aircraft's design load case (design_requirements.loads: load_factor_positive 15.0, design_speed_m_s 45.0). For the design case pass values {\"load-f

- **v-flaperon** {"controls": "flaperon"}: `roll-rate-cruise` 842.3 (one world) deg/s; `roll-rate-approach` 287.6 (one world) deg/s; `stall-speed-landing` 6.108 m/s; `max-lift-coefficient-landing` 1.639 1; `butterfly-max-mix` no value 1; `hinge-moment` per surface (below) N*m call warnings: [{"code": "notice:design_load_case_not_used", "message": "hinge-moment computed at flight-speed = 25.0 (caller), load-factor = 1.0 (caller), not at the aircraft's design load case (design_requirements.loads: load_factor_positive 15.0, design_speed_m_s 45.0). For the design case pass values {\"load-f

- **v-no-efficiency** {"efficiency_pct": null}: `static-thrust-to-weight` 0.844 1; `max-rate-of-climb` 7.193 m/s; `max-level-speed` 28.7 m/s; `endurance-estimate` 5502 s; `motor-efficiency` no value 1; `battery-capacity` 14.43 Wh; `thrust-at-airspeed` 1.978 N

- **v-no-prop-table** {"with_table": false}: `static-thrust-to-weight` no value 1 [`missing_input`: propeller-table-lookup needs `components.propeller.table`, which the pushed components do not carry.] call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `max-rate-of-climb` no value m/s [`missing_input`: propeller-table-lookup needs `components.propeller.table`, which the pushed components do not carry.] call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `max-level-speed` no value m/s [`missing_input`: propeller-table-lookup needs `components.propeller.table`, which the pushed components do not carry.] call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `endurance-estimate` no value s [`missing_input`: propeller-table-lookup needs `components.propeller.table`, which the pushed components do not carry.] call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `motor-efficiency` 0.8 1 call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `battery-capacity` 14.43 Wh call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or ; `thrust-at-airspeed` no value N [`upstream_failed`: `thrust-at-airspeed` has no value because `propeller-speed` failed.] call warnings: [{"code": "warning:propeller_table_not_found", "message": "The propeller 'APC 7x4F' of the installation 'propeller' has no table, and the library has no polar linked to it or named exactly like it. It is given without a table; quantities that need the table answer missing_input. Add specs.table, or 

- **v-ballast-300g** {"ballast": [0.3, 0.2211]}: `weight` 10.47 N; `wing-loading` 52.1 N/m^2; `stall-speed` 8.592 m/s
  - balance: total 1.068 kg, CG [0.2211022808988764, 0.0, 0.007925093632958801], target null
  - evaluate F3F without `values`: value_origin {"aircraft-mass": "the aircraft's stored mass (the `mass` design assumption, which put_geometry sets from the document's `total_mass_kg`)"}; mass rule [('met', 1.068)]; current CG [{"label": "balance", "x_m": 0.2211022808988764, "behind_root_le_mm": 71.1022808988764, "static_margin": {"worlds": {"neutral-point=textbook": 0.10003781745583967, "neutral-point=pappas": 0.1874109172679199, "neutral-point=avl": 0.17769622079226616}, "min": 0.10003781745583967, "max": 0.187410917267

## 6. How the format and the kernel coped with the three wishes

**Elliptical outline, straight trailing edge.**
- 9 ribs per half wing are accepted without remark; the first solver run of a new geometry costs 3 to 15 s, the same as the 4-rib trapezoid (table in section 5: 18 s against 14 s for the same 15 quantities).
- With the straight trailing edge the leading edge carries the curvature and the quarter-chord line runs **aft** toward the tip (x = 192 mm at the root, 289 mm at the tip rib). The neutral point lies 6 to 7 mm further aft than that of the trapezoid variant with a straight quarter-chord line (0.2356 to 0.2482 m against 0.2290 to 0.2410 m, same root position). Tip loading: the kernel gives the spanwise lift in N/m (`spanwise-lift-distribution`, 24 stations, at one speed and load factor), not a local lift coefficient; see the gap list.
- Hinge line parallel to the trailing edge: the relative hinge position differs per rib (0.75 at the root to 0.375 at rib 7). Written once per rib and used for both adjoining segments, `hinge-line-continuity` did not refuse: roll rate, hinge moments and trim all computed. AeroBuildup answers `notice:hinge_line_averaged` per segment ("holds one hinge per segment: uses the mean 0.458 of 0.542 (root) and 0.375 (tip)"), so in that world the outermost aileron segment is a 54 % chord flap instead of a tapering one.
- A hinge position beyond the trailing edge (my faulty variant `v-ellipse-quarterchord`, relative hinge 1.17 and 1.50) is refused by `put_geometry`, but the message is the schema's `anyOf` text ("{...} is not of type 'null'") and does not name the cause (`rel_chord` above 1).
- Small tip chords: with the ellipse cut at 98.5 % (tip chord 30 mm) the kernel added `warning:reynolds_outside_band_at_device` ("device 'aileron': the Reynolds number falls to 28383 at x_secs[7] ... on 2 % of the device span"). Cut at 97 % (41 mm) that warning is gone; the main wing keeps `notice:reynolds_bubble_sensitive` only in the landing configuration.

**Winglets.** The format has two ways and they give different reference values:

| | separate surface `surface_type: winglet` (HANG_150) | two more sections of `main_wing` |
|---|---|---|
| `wing-span` | 1.475 m (winglet not counted) | 1.567 m: the span is AeroSandbox's yz length, so the 45 mm of height count twice |
| area, aspect ratio | 0.2010 m^2, 10.83 | 0.2038 m^2, 12.05 |
| neutral point | 0.2356 to 0.2482 m, equal to no winglet | 0.2368 to 0.2496 m |
| weathercock `C_n_beta` (md) | 0.0538 to 0.0558 (no winglet 0.0538 to 0.0554) | 0.0476 to 0.0495 (referred to the larger b and S) |
| dihedral effect `C_l_beta` (md) | -0.110 (no winglet -0.096) | -0.127 |
| L/D max, Oswald factor | 19.93, 0.635 (no winglet 20.14, 0.637) | 20.46, 0.593 |
| Reynolds warning | `warning:reynolds_outside_band` on every aerodynamic value (100 % of the winglet area below 30000) | none for the winglet (it is a small share of the main wing's area) |
| `balance` | needs its own `structure_mass` entry, else incomplete | part of the wing |
| class span check (`evaluate` F3K/F5K) | compares 1475.4 mm; over the tips the model is 1490.4 mm | would compare 1567 mm |

Both are accepted by AeroBuildup and AVL (neutral point in three worlds, lateral derivatives). Neither gives the tip-to-tip distance of FAI B.4.27. Cant and toe are not parameters; they follow from the section positions and the twist.

**Pod and boom.**
- One body with superellipse sections carries a 10 mm boom next to a 42 x 50 mm pod without a warning about small sections.
- A true step (two sections at the same x, as the fleet document BELEMNITOS has) is accepted by `put_geometry`, by the neutral point and by the drag quantities, and refused by everything that builds the AVL body: `weathercock-stability-*`, `dihedral-effect-*`, `spiral-*`, `hinge-moment` answer `unsupported_configuration: the fuselage 'fuselage' has two sections at the same x`. HANG_150 uses a 30 mm taper.
- Two bodies (boom as `fuselage`, pod as `role: pod` with `attached_to`) are accepted and computed: `zero-lift-drag-coefficient` 0.01379 against 0.01338 for one body, L/D max 19.63 against 19.93, weathercock 0.0570 to 0.0589 against 0.0538 to 0.0558.
- The fuselage is in the drag (the two layouts differ) and in the AVL lateral model as an equivalent round body (`notice:avl_body_equivalent_round`); it is not in the neutral point (`notice:fuselage_not_modelled`) and not in the trim.

## 7. Every notice and warning the kernel gave for HANG_150

One example text per code, with the number of quantities that carry it (of 137).

- `warning:avl_mesh_not_converged` (25 quantities, e.g. `neutral-point`): The neutral point changes by more than the tolerance when the vortex lattice is refined; the value is mesh-dependent.
- `warning:avl_roll_rate_beyond_range` (3 quantities, e.g. `roll-rate-cruise`): AVL's primer gives -0.10 < pb/2V < 0.10 as the practical limit for roll rates, beyond which results should be interpreted with caution.
- `warning:flap_confidence_low` (18 quantities, e.g. `max-lift-coefficient-landing`): NeuralFoil's analysis confidence over the span of the device 'flap' of the wing 'main_wing' is 0.0362 (area-weighted), below 0.85: 100% of its span lies below, the lowest section 0.0208. The deflected contour lies outside what the net was trained on. The value is computed; validate it with another method.
- `warning:reynolds_outside_band` (76 quantities, e.g. `max-lift-coefficient`): Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 15645, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 9028 at x_secs[1], 100% of the area below 30000).
- `notice:avl_body_equivalent_round` (14 quantities, e.g. `weathercock-stability-md`): AVL's body is round and axisymmetric on a straight axis, so each fuselage is replaced by the round body of the same cross-section area at every section, on the axis through the area-weighted centre of its sections; AVL's slender-body model of a fuselage has 'relatively limited' experience behind it (avl_doc.txt:99-119).
- `notice:avl_flap_linearised` (11 quantities, e.g. `roll-rate-approach`): AVL turns a deflected flap into a rotation of the panel normals, linear in the deflection (amake.f:1184-1187), with no flow separation and no change of the section's maximum lift; the value is the linear flap model's.
- `notice:control_surface_fit_range_unknown` (20 quantities, e.g. `max-lift-coefficient-landing`): AeroBuildup models an aileron deflection as tau * delta added to the angle of attack of the clean airfoil, with a Hoerner drag factor; the delta range of the tau fit is unknown and flow separation is not modelled; a deflected flap is the rotated contour behind its hinge (a plain, single-element flap) evaluated by NeuralFoil, whose analysis_confidence at such a contour can be low at large deflections, and the flap is not a slot or a Fowler flap
- `notice:default_target_used` (36 quantities, e.g. `horizontal-tail-volume`): `static-margin-target` was not set; the canon default 0.1 1 is used (Drela, Basic Aircraft Design Rules (MIT 16.Unified Lab 11, 2009), Eq. (2): S.M. = 0.05...0.15; maintainer 2026-10-25 (#1258): 0.10 as the starting value, the designer sets the target per airplane).
- `notice:fuselage_not_modelled` (28 quantities, e.g. `neutral-point`): The fuselage is not included in the neutral point (a declared simplification). The fuselage moves the neutral point forward, typically by a few percent MAC, so the computed static margin is optimistic; choose the CG rather forward for the first flight.
- `notice:hinge_line_averaged` (20 quantities, e.g. `max-lift-coefficient-landing`): AeroBuildup holds one hinge per segment: the device 'flap' of 'main_wing' uses the mean 0.748265 of 0.75 (root) and 0.74653 (tip)
- `notice:hinge_moment_inviscid_estimate` (1 quantities, e.g. `hinge-moment`): The hinge moment is AVL's: inviscid, steady, attached flow and linear in the deflection. In attached flow it is typically an over-estimate; with flow separation behind the hinge or the trailing edge, at large deflection, or at a chord Reynolds number below 7e4 it is unbounded (the Reynolds warnings of the surfaces say where). It is not a servo torque: friction, linkage and margins are not in it.
- `notice:hinge_moment_pitch_untrimmed` (1 quantities, e.g. `hinge-moment`): The angle of attack follows from the lift L = n m g alone; no other control trims the pitching moment. The hinge moment is that of the deflected surface at this angle of attack, not of a trimmed flight state.
- `notice:induced_drag_viscous_factor_removed` (66 quantities, e.g. `minimum-sink-speed`): the drag is AeroBuildup's with its induced part divided by AeroBuildup's full-scale viscous factor k_e,D0 = 0.83625 (Nita & Scholz 2012): D = D_profile + k_e,D0 * D_induced, because NeuralFoil's section polars already contain the lift-dependent profile drag that the factor adds; 16.4% of AeroBuildup's induced drag is removed
- `notice:polar_fit_residual` (7 quantities, e.g. `sink-rate`): The parabola C_D0 + k C_L^2 was fitted to 48 level-flight points of the solver polar (C_L 0.114 to 0.969); the solver C_D differs from it by 8.93e-04 (RMS) and 3.56e-03 (largest).
- `notice:powered_limit_declared` (6 quantities, e.g. `max-climb-angle`): The optimum lies on the stall corner: at 6.879 m/s on a climb of 42.98 deg the wing carries the lift m g cos(gamma) = 0.732 m g at C_L = 0.946, and a slower speed would need more lift than the wing gives. The climb is limited by the wing at this speed, not by the thrust; the speed may lie below the level-flight stall speed because a steep path needs less lift (level flight was possible down to 7.528 m/s among the evaluated speeds).
- `notice:powered_speeds_skipped` (4 quantities, e.g. `max-rate-of-climb`): 2 speeds from 5.366 to 6 m/s were skipped by the upward scan, below the first speed with a value: the wing cannot carry the lift of the state before its first lift peak.
- `notice:powertrain_route_winding_resistance` (25 quantities, e.g. `static-thrust-to-weight`): Route B ran (Q-PT-6): the manufacturer's winding resistance R_m and no-load current I_0 balance the torque. R_m is the winding only; ESC and cable resistance are not in it, so the voltage loss is slightly under-estimated, and the nominal pack voltage is used (no sag under load).
- `notice:reynolds_bubble_sensitive` (71 quantities, e.g. `max-lift-coefficient`): Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 53294, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 45290 at x_secs[1], 0% of the area below 30000).
- `notice:spanwise_loads_scope` (3 quantities, e.g. `spanwise-bending-moment`): The loads are those of the right half of the main wing from one vortex lattice solution at L = n m g with the controls undeflected: aerodynamic load only (no inertial relief, which is conservative for upward load and not for downward load or heavy masses near the tip), normal force only, attached flow. The pitch is not trimmed, so the share of the load the wing carries depends on the lift coefficient: the tail load is roughly constant, so at a low lift coefficient the wing carries more than half of n m g per half wing (a download on the tail) and at a high one slightly less. The main wing carries 1.326 of n m g in this solution. The lift curve starts at the centre of the first strip; the shear and the moment start at y = 0, and a wing stored off the centreline is carried to y = 0 by the mesh, so the first strip stands for the load from y = 0 to its outer edge.
- `notice:spiral_halving_time_reported` (4 quantities, e.g. `dihedral-effect-app`): The spiral is stable: a bank halves and never doubles. The reported time is the time to halve, ln 2 / |lambda_s|, with a negative sign.
- `notice:trim_inviscid_linear` (6 quantities, e.g. `elevator-deflection-trim-md`): The trimmed deflection is AVL's: inviscid, attached flow and linear in the deflection. Real control effectiveness is lower, so the real deflection is larger in magnitude; at a chord Reynolds number below 7e4 or with flow separation behind the hinge the difference is unbounded.
- `notice:trim_no_stall` (6 quantities, e.g. `elevator-deflection-trim-md`): The lift coefficient of the point is met on a linear lift curve without stall: near the maximum lift coefficient the real angle of attack is higher than the computed one, and the tail may be stalled.
- `notice:trim_thrust_neglected` (6 quantities, e.g. `elevator-deflection-trim-md`): The thrust is not in the trim balance: the moment of the thrust line about the centre of gravity and the propeller's normal force and slipstream at the tail are neglected (the geometry has no thrust line). The deflection is that of the gliding aircraft, or of one whose thrust acts through the centre of gravity.
- `notice:world_outside_validity` (5 quantities, e.g. `roll-rate-cruise`): The AVL world gives p b / 2V = 0.27705, outside AVL's stated range of |p b / 2V| <= 0.1 (AVL is linear in the deflection). It is not used: the interval is the AeroBuildup world alone.

Reynolds messages, all distinct texts (28):

- Wing 'main_wing': the Reynolds number at the mean aerodynamic chord is 68099, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 19463 at x_secs[8], 2% of the area below 30000).
- Wing 'main_wing': the Reynolds number at the mean aerodynamic chord is 69653, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 19907 at x_secs[8], 2% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 50040, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 42525 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 51182, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 43496 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 52139, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 44309 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 53294, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 45290 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 57805, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 49124 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 61691, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 52427 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 62300, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 52944 at x_secs[1], 0% of the area below 30000).
- Wing 'v_tail': the Reynolds number at the mean aerodynamic chord is 66536, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 56544 at x_secs[1], 0% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 14690, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 8477 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 15025, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 8670 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 15306, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 8832 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 15645, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 9028 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 16969, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 9792 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 18110, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 10450 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 18289, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 10554 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 19532, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 11271 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 21526, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 12422 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 22157, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 12786 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 22188, below the core band 30000..1000000 (ADR 0028): its section polars (C_L,max, C_D) are less reliable (lowest 12804 at x_secs[1], 100% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 32818, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 18938 at x_secs[1], 35% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 37261, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 21502 at x_secs[1], 22% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 39468, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 22776 at x_secs[1], 17% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 47751, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 27555 at x_secs[1], 4% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 49473, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 28549 at x_secs[1], 2% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 53386, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 30807 at x_secs[1], 0% of the area below 30000).
- Wing 'winglet': the Reynolds number at the mean aerodynamic chord is 61285, below 70000: laminar separation bubbles dominate and the result is sensitive to transition (lowest 35365 at x_secs[1], 0% of the area below 30000).

## 8. Gap list: what a designer of a small fast slope soarer needs and the interface does not give

Each entry: what is missing; why it is needed; where it would belong; workaround today.

**A. Performance of the glider**

1. **Speed polar as one result.** Missing: sink rate over speed as a curve for a mass (and the minimum sink rate and best glide as values with it). Why: the polar at each ballast state is the working picture of a slope racer. Belongs: canon quantity (curve). Workaround: one `compute` of `sink-rate` per speed and mass (section 3; 0.1 to 14 s per call); the value has no stall check (it is returned at C_L above C_L,max).
2. **Speed for a given sink rate / speed to fly in a given lift.** Missing. Why: slope lift of w m/s decides the usable speed at each ballast. Belongs: canon quantity on top of the polar, or evaluation. Workaround: read it off the looped polar.
3. **Sink in a banked turn, turn radius of the glider, energy kept through a turn.** Missing: `sink-rate` accepts `load-factor` but returns V C_D / C_L, which at n > 1 is 1/n of the height-loss rate (section 3); `min-sustained-turn-radius` and `max-sustained-turn-rate` are full-throttle powered quantities (5.26 m at 17.4 m/s, 194 deg/s here) and took 257 s and 208 s; there is no radius or speed loss for an unpowered 60 to 70 deg turn. Why: an F3F run is ten legs and nine turns. Belongs: canon quantity (energy height loss per 180 deg turn at V and bank) and the simulation (dynamic turn). Workaround: multiply the kernel's value by n; radius by hand V^2 / (g tan(bank)).
4. **Polar with the flap as camber setting.** Missing: L/D, sink and V_md with the flap at a speed position (reflex) or a thermal position; the flap enters only C_L,max, stall, approach, trim at touchdown and butterfly, at `flap-deflection-takeoff/-landing`. Why: speed and thermal positions are the main tuning of such a model. Belongs: canon (a flap-position input on the polar quantities) and format (named positions, item 14). Workaround: none in the interface (a new aircraft with `deflection_deg` set was not tried).
5. **Butterfly / crow.** Present (`butterfly-*`), but for this design all four quantities answer with the error code `unsupported_configuration` and the text "the airplane is fully mixable ... this is a result, not a failure: read V_S0(s), V_app(s) and the glide angle from the detail", while `detail` holds only `v_app_without_crow_m_s`. The glide angle with crow, the reason to have butterfly on a slope landing, is not obtainable. Belongs: canon/kernel answer. Workaround: none.
6. **Local lift coefficient along the span and the stall margin of the tip.** Missing: c_l(y) against the local c_l,max at the local Reynolds number, and washout advice. `spanwise-lift-distribution` is N/m at one speed and load factor, attached flow, pitch not trimmed. Why: an elliptical outline with 40 to 60 mm chords at the tip at Re 2e4 to 5e4 is exactly the tip-stall case. Belongs: canon quantity (curve) plus evaluation. Workaround: divide the curve by q c(y) by hand.
7. **Structural and flutter speed limits.** Missing: `dive-speed` is a power-limited full-throttle dive and failed here (`outside_propeller_table` at 34 m/s); there is no terminal or never-exceed speed for the glider; `break-load-factor-*` and `max-mass-structure` are `not_implemented`; flutter (aileron, V-tail on a 10 mm boom) is nowhere. Why: a ballasted slope racer exceeds the level top speed in every dive. Belongs: canon (glide dive speed, spar capacity) and outside the canon (flutter: construction rule or test). Workaround: none.

**B. The drive as a burst drive**

8. **Full-throttle current, power and run time on the pack.** Missing as quantities: `battery-current`, `battery-power`, `endurance-estimate`, `max-endurance`, `range-*` are level-flight part load (5501 s endurance says nothing about bursts). Why: pack and ESC sizing, number of bursts. Belongs: canon quantity. Workaround: derive the current from `motor-torque` (full throttle) with K_v and I_0 by hand (section 1, item 5).
9. **Height gained per burst of t seconds, and the pack energy per burst.** Missing. Why: the purpose of the drive ("get out of the lee"). Belongs: canon (steady estimate) and simulation (with acceleration and pull-up). Workaround: `max-rate-of-climb` times t.
10. **Folded and windmilling propeller.** Missing: no drag of the folded blades or of a stopped or windmilling propeller in any glide quantity; no flag "folding" in the propeller specs (`pitch_in`, `blades` are not read). Why: the glide polar of the motor version. Belongs: format field and canon drag term. Workaround: none.
11. **Motor run limit and energy limit as inputs** (F3G: 30.1 s, 351 W min; or a self-imposed burst length). Missing in the format and in the class check (both `information`). Belongs: `design_requirements` or the mission. Workaround: none.
12. **Thrust line.** `rotation_deg` of the motor installation exists in the format but the trim says `trim_thrust_neglected: the geometry has no thrust line`. Why: pitch change at motor start on a pod above or below the CG. Belongs: kernel input mapping. Workaround: none.
13. **Component library.** In-process the fresh database holds no parts; the repository snapshot `data/cots` has no battery below 1300 mAh, no motor with a published `efficiency_pct`, no folding propeller other than APC "F" types, and a propeller needs its table in `specs.table` unless the instance has the polar imported (`warning:propeller_table_not_found` otherwise). The format guide (§10.1, §10.6) says the powertrain chain needs all five motor fields; the variant without `efficiency_pct` computed everything except `motor-efficiency`.

**C. Inputs missing in the format**

14. **Flap and camber positions.** One `deflection_deg` state and two stops per device; no named positions (speed, cruise, thermal, landing) and no camber-changing aileron share (full-span camber on a flap + aileron wing). Belongs: format + canon inputs.
15. **Ballast as a range.** `installations` has `kind: ballast` with one mass at one position; `balance` and `evaluate` then take the heavier state (the variant with 0.3 kg at the CG: 1.068 kg, CG unchanged, F3F mass rule met). There is no ballast range or set of load cases on one aircraft: each state is a new aircraft, or `aircraft-mass` in `values` (then `notice:conflicting_mass`, and the CG does not follow). Belongs: format (load cases) and interface.
16. **Nose radius, FAI surface area and FAI loading, tip-to-tip span.** Not derivable; the class rules that need them are `information`. Belongs: canon quantities (projected area incl. tail, loading on it, extreme span).
17. **Boom.** No boom stiffness (bending, torsion), no mass per length, no tail-plug joint; the boom is only a slender body shape. The tail lever is not a design variable the interface can vary: every change is a new document. Belongs: format (tube section and material as the spars have them), canon (tail deflection under load), construction tool.
18. **Winglet parameters.** No cant or toe as fields; no tip-to-tip span (section 6).
19. **Interface.** No update or delete of an aircraft and no parameter sweep: 11 aircraft were stored in the second scratch database for this dry run (6 more in the first). No airfoil comparison through the agent interface (the app's low-Re suitability data is not reachable from these seven tools).

**D. Low Reynolds numbers (chord Re about 4e4 to 1.5e5 on this wing between stall and 15 m/s; 2e4 to 5e4 at the tip ribs; 1e4 to 2e4 on the winglet)**

20. The kernel declares the regime (`reynolds_outside_band`, `reynolds_bubble_sensitive`, `reynolds_outside_band_at_device`) but gives no second value: there is no interval over transition assumptions, no turbulator effect (the format has a `turbulator`; no quantity was asked with one here), and the control derivatives (roll rate from AeroBuildup's tau fit, hinge moment and trim from inviscid AVL) carry the notice that below Re 7e4 the error is "unbounded". What the designer of a small fast slope soarer cannot get: which airfoil keeps its polar at the tip Reynolds number, how much aileron effectiveness is left there, and whether the winglet does anything but add wetted area. Belongs: canon (uncertainty worlds for transition), evaluation (rules of thumb), flight test.
21. NeuralFoil confidence for a deflected flap is 0.04 at 30 deg (`flap_confidence_low`): C_L,max and stall speed in the landing configuration, approach speed and the touchdown trim all rest on it.

**E. Evaluation**

22. **`slope` has a start value (0.08) and one published first-flight value (0.15), four fleet examples, and nothing else.** The statistical bands of the selection graph (BAENDER.md: wing loading 24 to 40 g/dm^2, aspect ratio 10.1 to 13.7, mass fit, tail volumes, power loading) are not in `evaluate`; the design's wing loading, aspect ratio and tail volumes are computed but not placed against them. `electric_glider` (F3G) and `throw_glider` (F3K, F5K) have no start value at all.
23. **Class rules** compare span and mass only (item 16).
24. **Dynamic block** is empty without figures from the simulation; trim, roll and turn figures of the kernel are not placed against anything.

**F. Speed of the interface**

Slowest single calls for HANG_150: `min-sustained-turn-radius` 257 s, `max-sustained-turn-rate` 208 s, `max-climb-angle` 70 s, `max-rate-of-climb` 68 s (again about 70 s for every new mass), `best-angle/-rate-of-climb-speed` about 70 s each when asked first, `aileron-deflection-required-*` 26 to 34 s, `roll-rate-*` 26 to 27 s, `butterfly-*` about 20 s each (to return the "fully mixable" non-result), the first `evaluate` 22 s, the 7 trim quantities 35 s in one call. Everything else is below 15 s, most below 1 s. The whole table of 130 quantities took about 15 minutes.

## 9. Ten questions for the start of the design conversation

Span (at most 1.50 m), elliptical outline with straight trailing edge, printed winglets, pod with carbon boom and a short-burst drive are decided. Each question: why it matters; the default assumed in HANG_150.

1. **One-piece or two-piece wing, and the longest part that must fit the car or the backpack?** Decides the joiner (mass, spar break at the root) and whether the tail and boom must come off. Default: one-piece 1.48 m wing, boom fixed to the pod, longest part 1.48 m.
2. **How is the wing built: printed shell on carbon spars, ribs with a different chord each, or a moulded/printed tip on a straight-tapered rib wing? Is the outline the true ellipse or a rounded multi-taper?** The true ellipse costs a different rib at every station; a rounded multi-taper with a printed tip block gives almost the same outline. Default: true ellipse on 9 stations, printed.
3. **Winglet: printed in one part with the tip rib, how high, and is the 1.50 m meant tip to tip?** The winglet's Reynolds number is below 2e4; its size, cant and toe are free. Default: 45 mm high, 80 deg cant, no toe, 1490 mm over the tips.
4. **Boom diameter, and is the tail plugged onto the boom (removable)? V-tail or cross tail on the boom?** The boom sets tail stiffness and flutter margin, which the tool does not compute; a V-tail needs two servos and a mixer, a cross tail three surfaces. Default: 10 mm tube, V-tail 37 deg, not removable.
5. **Motor in the nose with a folding propeller, as assumed, and how short may the nose be?** With 0.18 kg of drive the balance asked for a nose of only 150 mm ahead of the wing and the battery under the leading edge. Default: nose motor, 150 mm nose.
6. **What should a burst do: how many metres of height, how many bursts per flight?** Sizes pack and motor. Default: about 70 m in 10 s (kernel estimate), generic 3S 1300 mAh, static thrust to weight 0.84; a smaller pack (3S 450 to 850 mAh) saves up to 70 g but moves the CG aft.
7. **Mass budget: what may the model weigh empty, and how much of it the drive?** Default: 0.77 kg, of which drive 0.18 kg (38 g/dm^2).
8. **Wind range and ballast: from which wind should it fly, up to which, and how is ballast carried (in the pod at the CG, in the wing joiner)?** Sets the loading range; a pod of this size takes a few hundred grams, the F3F limit of 75 g/dm^2 (about 1.7 kg) is out of reach. Default: 0 to 0.3 kg at the CG, 38 to 53 g/dm^2.
9. **Controls and landing: four wing servos (flap + aileron, butterfly, camber positions) or two (flaperons)? Is butterfly wanted for the slope landing?** Decides servo count, wing thickness at the servo stations and what the flap must travel. Default: flap + aileron, flap 45 deg down / 5 deg up, aileron and ruddervator stops assumed.
10. **A class or no class?** F3F fits (no span rule, 5 kg, 75 g/dm^2) but its rules state no propulsion; F3K and F5K limit the mass to 600 g; F3G needs 2.8 m. Default: no class, `slope` as the mission family (static-margin start value 0.08; first flight flown further forward).

## 10. Anything that broke

- **Kernel/interface behaviour worth a look (no code was touched, no ticket filed):**
  1. `sink-rate` with `load-factor` > 1 returns V C_D / C_L, 1/n of the height-loss rate (`aero_kernel/formulas/sink_rate.py:91`); and it returns values at C_L above C_L,max.
  2. `butterfly-*`: a result ("fully mixable") is delivered as error `unsupported_configuration`, and the detail the hint points to is not in the answer.
  3. A fuselage with two sections at the same x passes `put_geometry` and is refused later by the lateral quantities and the hinge moment only (the fleet document BELEMNITOS has such a step).
  4. Format guide §10.1/§10.6: "the powertrain chain needs all five motor fields"; without `efficiency_pct` everything but `motor-efficiency` computed.
  5. `evaluate` F3K/F5K compares `wing-span`, which leaves a separate winglet surface out (1475 against 1490 mm) and would count a winglet built as wing sections with its height (1567 mm).
  6. `put_geometry` on a hinge position above 1 answers with the schema's `anyOf` message ("is not of type 'null'").
  7. `warning:avl_mesh_not_converged` on the neutral point of every variant of this wing.
- **My own stumbles (not the tool's):** a script fed over stdin made the solver's worker processes fail (`upstream_failed` on `minimum-drag-speed`); scripts must be files with a `__main__` guard. The first HANG_150 (step fuselage) was stored under the same name, and since nothing can be replaced or deleted the scratch database was rebuilt. The crow aileron angle must be given positive ("raised"); `precondition_violated` says so. `hang` (the selection graph's id) is not a mission of `evaluate`; `slope` is.
- **Briefing corrections:** BELEMNITOS is a fleet member with a document (`aero_kernel/reference/belemnitos/flugzeug.json`). With a straight trailing edge the quarter-chord line sweeps aft, not forward. The trim quantities came onto main during the run and were computed.
- **Not done:** the three long-run quantities (`climb-rate-over-mass` stopped after 4 min 45 s without an answer, the other two not started); a flap-as-camber variant; the simulation side was not called. In the flaperon variant `butterfly-max-mix` is `not_applicable` (`has_separate_flap_and_aileron` not satisfied), roll rate 842 deg/s cruise, C_L,max landing 1.64.

## 11. The selection graph's generator ("Urmodell")

- `_reversa_sdd/calculations/auswahl/` holds the seven questions, the ratings and the bands (`auswahl.json`, `BAENDER.md`, `flottenstatistik.json`). The app generator is not built (the prototype's docstring names #1152). `scripts/urmodell/` does not exist.
- A validation prototype exists: `scripts/canon_checks/reference_fleet/urmodell/generate.py` (`build(combo, span)`), with a slope band (`hang`: taper 0.5, static margin 0.08, tail volume 0.45, RG 15, incidence 1.5 deg) and 20 stored slope documents at 2.0 m, all unpowered (`motor: nein`); there is no powered slope combination.
- I ran it for `{motor: nein, mission: hang, eindecker, mitteldecker, leitwerk: v, steuerung: hsqk}` at 1.5 m: mass 0.66 kg (the BAENDER fit), root chord 175 mm, straight taper 0.5, V-tail with NACA 0009, CG from the forward neutral-point world minus 8 %. `put_geometry` **refuses** the document as it is (9 violations: no `name` and `surface_type` on the wings, `control_surfaces` instead of `control_surface` / `trailing_edge_device`, a top-level `urmodell` member, no `name` on the fuselage): it writes an older dialect of the format. Raw output: `urmodell_hang_v_hsqk_1500.raw.json`, refusal in `results_urmodell.json`.
- Difference to HANG_150: trapezoid instead of ellipse, no winglets, no drive and no installations or masses per assembly, a conventional fuselage of 0.1 L diameter instead of pod and boom, tail section NACA 0009 instead of HT 14, static margin 8 % instead of 10 %, mass 0.66 kg instead of 0.77 kg. The tail sizing rule (0.45 / 0.025, arm 0.6 L, V angle from S_v / S_h) is the one HANG_150 took from it.
