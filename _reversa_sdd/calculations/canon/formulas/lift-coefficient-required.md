---
canon: lift-coefficient-required
entry: formula
kind: law
tool: APP
shape: law
status: draft
output: lift-coefficient
source_status: SOURCED
dimensional_check: BALANCES
tags:
  - canon/formula
  - source/sourced
  - dim/balances
  - shape/law
  - kind/law
  - status/draft
inputs:
  m: aircraft-mass
  g: gravity
  n_load: load-factor
  q: dynamic-pressure
  s_ref: wing-reference-area
outputs: {cl_req: lift-coefficient}
preconditions:
  - {id: dynamic_pressure_positive, parameter: q, on_violation: error}
---

# Lift coefficient demanded by the level-flight balance at a load factor

**Canonical form**

```
C_L,req = n * m * g / (q * S_ref)
```

**Produces** [[lift-coefficient]]  ·  **from** [[aircraft-mass]] · [[gravity]] · [[load-factor]] · [[dynamic-pressure]] · [[wing-reference-area]]

**One relation, two directions.** This entry is the lift balance solved for C_L at the speed of the operating point. [[stall-speed]] is the same relation, `n·m·g = ½·ρ·V²·S_ref·C_L`, solved the other way. Wherever the sources write it at a particular speed or solve it for one, the C_L belongs to a named condition (Sadraey Eq. 4.30, stall, C_L,max; Eq. 4.80, minimum drag; Eq. 4.85, best rate of climb of a propeller aircraft; Scholz Eq. 5.8, lift-off, C_L,LOF; citations checked against the books 2026-12-07, #1438 Q7) — there is no generic lift-balance speed, which is why `lift-balance-speed` was deleted on 2026-10-01.

Implementation remark (2026-12-07, #1435): the input `q` has the precondition `dynamic_pressure_positive` (a violation is an error, nothing is substituted): the relation divides by `q`, and a flight speed of 0 gives `q = 0`. The quantity `flight-speed` stays without `positive`, because V = 0 is a used operating point for other quantities (static thrust). The inputs of the entry are unchanged.

**Kind: a law.** A closed-form relation. Approval asks for its **source** and its **validity in the RC/UAV regime (ADR 0028)**.

**Dimensional check.** 🟢 balances

**Source.** 🟢 SOURCED

> Anderson, Fundamentals of Aerodynamics 6e, §1.5 (p. 24, unnumbered definition): C_L = L/(q_inf*S), with L = n*W from the manoeuvre force balance. Scholz 05_PreliminarySizing §5.6.2 Eq. 5.30 gives the level-flight instance m_MTO/S_W = C_L*q/g. Sadraey §4.3.4.1 Eq. 4.67b uses the same pattern for rotation: C_LR = 2*m*g/(rho*S*V_R^2).

**The source writes it as**

```
Sources write the n = 1 case and introduce n separately; the combined n*m*g/(q*S) is the app's composition. Scholz's Eq. 5.30 is in mass form (m/S = C_L*q/g), which is where the g placement differs.
```

**Validity in the RC/UAV regime (ADR 0028).** Exact. Only caution is interpretive: the C_L this returns is a DEMAND, and the app must compare it against C_L,max at the correct Reynolds number before reporting the point as flyable - Lennon Ch. 21 is explicit that exceeding C_L,max here is precisely the accelerated stall.

## Implementations (2)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/lift_coefficient_required.py` | EXACT | 🟢 |  |
| [[cl_target]] | EXACT | 🟢 | the relation as written; `g` is the literal 9.81, not the canon's [[gravity]] |

## Approval

- [x] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [ ] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [ ] **Dimensions** — the check balances
- [ ] **Implementations** — all agree, or each deviation is declared and justified
- [ ] **Preconditions** — every binding condition holds, or the violation is ticketed
- [ ] **Inputs approved** — no formula is approvable before its inputs are

> **Source ticked** (maintainer, 2026-12-07, #1438 Q7): every citation of this entry was read in the
> book. Anderson §1.5 p. 24, Scholz Eq. 5.30 and Eq. 5.8, and Sadraey Eq. 4.30, 4.67b, 4.80 and 4.85
> state what the entry says. The former "Scholz Eq. 5.30, 5.40" and "Sadraey Eq. 4.55" as examples of a
> speed from the lift balance were wrong and are replaced. The other boxes are not checked.

> While `status: draft` this entry **cites nothing and decides nothing**.

