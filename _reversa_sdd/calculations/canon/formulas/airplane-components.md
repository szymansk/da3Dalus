---
canon: airplane-components
entry: formula
kind: procedure
tool: KAT
shape: law
status: approved
output: battery-mass, battery-charge-capacity, battery-capacity, battery-c-rate, battery-current-allowed, cell-voltage-nominal, motor-voltage-constant, motor-no-load-current, motor-circuit-resistance, motor-efficiency, battery-voltage, motor-max-power, propeller-diameter
source_status: PARTIAL
dimensional_check: PROCEDURAL
tags:
  - canon/formula
  - source/partial
  - dim/procedural
  - shape/law
  - kind/procedure
  - status/approved
inputs: {components: components}
outputs:
  m_bat: battery-mass
  q_bat: battery-charge-capacity
  e_bat: battery-capacity
  c_rate: battery-c-rate
  i_bat_max: battery-current-allowed
  u_cell: cell-voltage-nominal
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  eta_mot: motor-efficiency
  u_bat: battery-voltage
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
optional: [m_bat, e_bat, c_rate, i_bat_max, u_cell, i_0, r_m, eta_mot, u_bat, p_mot_max]
---

# Component properties of the airplane

**Canonical form**

```
m_bat, Q_bat, C_rate, U_cell, K_v, I_0, R_m, eta_mot, P_mot,max, D_prop := components of the airplane
                                              (U_cell = battery.cell_voltage_v, eta_mot = brushless_motor.efficiency_pct / 100)
m_bat     := battery.mass_g / 1000           (catalogue mass in g -> kg)
D_prop    := propeller.diameter_in * 0.0254  (catalogue diameter in inches -> m)
U_bat     := cells * U_cell                  (cells from the pack; U_cell = cell-voltage-nominal)
E_bat     := Q_bat / 1000 * U_bat            (Ah times the nominal pack voltage; U_bat = cells * U_cell)
I_bat,max := C_rate * Q_bat / 1000           (continuous current allowed, A)
```

**Produces** [[battery-mass]] · [[battery-charge-capacity]] · [[battery-capacity]] · [[battery-c-rate]] · [[battery-current-allowed]] · [[cell-voltage-nominal]] · [[motor-voltage-constant]] · [[motor-no-load-current]] · [[motor-circuit-resistance]] · [[motor-efficiency]] · [[battery-voltage]] · [[motor-max-power]] · [[propeller-diameter]]  ·  **from** [[components]]

**Kind: a procedure — an evaluation of the model.** Battery data, motor and propeller data
belong to the components the aircraft is built from — motor,
propeller, battery, structure. They are read from the component tree and the parts
catalogue, not chosen per calculation.

**Why this entry exists.** As free inputs they hid that swapping a battery or a motor
changes the mass, the thrust and with them everything downstream. The graph now says it.

**No drive-train efficiency and no specific energy are read** (maintainer, 2026-10-25, #1235). `propulsive-efficiency` is deleted (ADR 0021): flight time and range come from the part-load chain [[motor-propeller-part-load]], not from one assumed constant. `battery-specific-energy` is a design assumption of [[battery-mass-from-capacity]] only. The nameplate static thrust is gone
(2026-10-02): it names neither voltage nor propeller; static thrust is computed instead.

**Unit conversions of the read.** The catalogue stores the battery mass in grams (`mass_g`) and the propeller diameter in inches (`diameter_in`); [[battery-mass]] is in kg and [[propeller-diameter]] in m, so the read converts: `m_bat = mass_g / 1000`, `D_prop = diameter_in · 0.0254`.

**Battery as the catalogue holds it** (maintainer, 2026-10-25, #1235). The charge is read in mAh ([[battery-charge-capacity]], field `capacity_mah`), the continuous C-rate as [[battery-c-rate]] (field `c_rate`; burst ratings are not modelled). Derived: the pack energy [[battery-capacity]] `= Q_bat/1000 · U_bat` in Wh (nominal cell voltage [[cell-voltage-nominal]], default 3.7 V) and the allowed continuous current [[battery-current-allowed]] `= C_rate · Q_bat/1000` in A, both as values for the evaluation (A10).

**Motor and battery for the torque balance** (added 2026-10-01): `K_v`, `I_0` and `R_m` of the fitted motor, `U_bat` from the cell count and the nominal cell voltage [[cell-voltage-nominal]] (read from the battery, #1245). `R_m` and some `I_0` are missing from the catalogue (#1149), so both are **optional** outputs — an absent value is returned as absent, never filled in: `R_m` absent → route A, never estimated (`Q-PT-6`; route A needs the published `max_power_w`, else `missing_input` naming both, #1575); `R_m` is the manufacturer's winding resistance (`rm_ohm`) only, ESC and cable are not in it, so the voltage loss is slightly under-estimated (maintainer, 2026-10-25, #1251); `I_0` absent → the torque balance runs with `I_0 = 0` (BR-PT15; Soll, #1575 slice 2 — until then route B without `I_0` is `missing_input`). Both are declared by a `notice` (ADR 0020); route B is taken only where the manufacturer publishes `R_m`.

**Nominal cell voltage and motor efficiency are read here** (maintainer, 2026-10-25, #1245, #1290): [[cell-voltage-nominal]] from `battery.cell_voltage_v` — one value per battery from the datasheet, `voltage_v = cells · cell_voltage_v` — and [[motor-efficiency]] from `brushless_motor.efficiency_pct` (percent, divided by 100). They belong to the battery and the motor, not to the calculation. Where the field is absent this entry returns the value **absent** (maintainer 2026-12-25, #1575); the declared fallback is taken by the formula that uses the value, with a `notice` (ADR 0020): the efficiency starting value 0.75 (`defaults.yaml`, basis `start`) by route A of [[motor-propeller-equilibrium]] and [[motor-propeller-part-load]] (Ist, #1575 slice 1); the cell voltage of the battery's `chemistry` (lipo 3.7, lihv 3.8, life 3.2, li_ion 3.6, nimh 1.2 V; SkyRC 2024), else the starting value 3.7 V (Soll, #1575 slice 3 — until then an absent `cell_voltage_v` leaves `U_cell`, `U_bat` and `E_bat` absent, and their readers answer `missing_input` naming the field). Nothing is measured; only published values are read (#1149).

**Propeller diameter** (moved here from [[airplane-geometry]], maintainer 2026-10-16, D11 on #1174): `D_prop` is a property of the fitted propeller, the same component whose APC table [[propeller-table-lookup]] reads. The geometry format has no propeller, so a missing propeller fails only the drive-train chain, never the wing quantities.

**Source.** 🟡 PARTIAL. 🟢 for the meaning of `K_v`, `I_0`, `R_m`: Drela, three-parameter DC motor model (`motor1` §1.1, §1.1.1, §1.1.2; measurement protocol §2). The values themselves are catalogue data (manufacturer figures via the committed import snapshot), not derived. 🔴 NO SOURCE FOUND for the battery quantities: catalogue values with no cited calibration; the nominal cell voltage is the sourced LiPo value (default of [[cell-voltage-nominal]]), not a measured pack voltage.

**Validity in the RC/UAV regime (ADR 0028).** Regime-independent as a read: the entry copies catalogue values; it computes only the unit conversions and the three derivations of the canonical form (`U_bat`, `E_bat`, `I_bat,max`). The data are point measurements, valid near the conditions they were measured at. In Drela's three-parameter model `R_m` rises with winding temperature, so a cold catalogue value under-predicts the voltage drop under load; `I_0` depends on shaft speed and is meaningful only when measured near the operating rpm; the model breaks down at very high current (Drela `motor1` §1.1). Battery capacity and voltage depend on discharge rate and temperature [no source]: the rated mAh holds at the manufacturer's test rate, the nominal cell voltage is a mid-discharge value, and the pack energy derived from the two inherits both.

**Ist ≠ Soll (#1235).** Ist: the app reads the capacity in Wh and applies one drive-train efficiency of about 0.52 (η_prop 0.65 × η_motor 0.85 × η_ESC 0.94, all assumptions) in `app/services/endurance_service.py`. Soll: the app **must follow** this entry and the part-load chain and drop that constant (#1238).

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/airplane_components.py` | DEVIATES | 🟢 | a plain read of the pushed `components` (`AircraftInput.components`, schema_version 3, catalogue field names and units) with the unit conversions and the three derivations of the canonical form; tool `KAT`, no solver. **Each optional field on its own** (gh-1575): an output read from a field the part does not carry is returned **absent** (`Absent`, naming `components.<part>.<field>`; `e_bat` and `u_bat` name the cell voltage, `i_bat_max` the C-rate), listed in the entry's `optional:`; the other outputs keep their values. Requested directly an absent output is `not_applicable` / `not_given`; an `optional:` reader receives `None`; any other reader is `missing_input` with the datum as `input_path` (ARCHITECTURE ch. 8.5). A missing part fails the formula with `missing_input` naming the part. **Deviation:** the chemistry table of the cell voltage is not implemented (slice 3 of #1575); the efficiency default is taken by route A, not here (as decided) |

No register node is mapped to this entry.

Remark (gh-1575, 2026-12-25): the decision the gh-1397 remark awaited is made (maintainer 2026-12-25, #1575): (1) an absent value is a typed outcome of this read for an output listed in `optional:` — requested directly `not_applicable` / `not_given` naming the datum, `None` for an `optional:` reader, `missing_input` with the datum for any other reader; no new status (ARCHITECTURE ch. 8.5, 8.13); built in slice 1. (3) A fallback is taken by the formula that uses the value, from `defaults.yaml`, through `ctx.default`, recorded in `provenance.defaults_used` with the `notice` `catalogue_default_used` (ch. 8.11, 8.12); built for `motor-efficiency` (route A) in slice 1. (2) The chemistry-to-cell-voltage table stays open as a keyed default (slice 3 of #1575); the `chemistry` field is part of the pushed contract and is not read yet.

## Approval

- [x] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [x] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [x] **Relation and method** — which equation it solves, and by which named method
- [x] **Implementations** — all agree, or each deviation is declared and justified
- [x] **Inputs approved** — no formula is approvable before its inputs are

> **Approved** (maintainer, 2026-10-25). The entry is a read: it computes nothing beyond the two declared
> derivations (pack energy from charge and nominal voltage, allowed current from C-rate and charge). The
> values are catalogue data — manufacturer figures where published — adopted on the maintainer's
> authority; their calibration is the manufacturers', not the canon's. Decided in the same review (#1235):
> no drive-train efficiency and no specific energy are read here; capacity is read in mAh; the continuous
> C-rate is read and the allowed current stays in this entry; `R_m` and `I_0` are optional and only
> published values are used (route B where Ri is published, route A otherwise, #1149, debt #1236). The
> implementation checklist item holds vacuously: there is no implementation yet (#1238).
>
> **Approval confirmed** (maintainer, 2026-10-25) with the input `cell-voltage-nominal` (#1244): `U_bat = cells · u_cell`; with the default 3.7 V (LiPo, sourced) the result is unchanged.
>
> Pending maintainer confirmation: reads cell_voltage_v and efficiency_pct (#1245, #1290).
