---
canon: advance-ratio-from-speed
entry: formula
kind: law
tool: APP
shape: law
status: draft
output: advance-ratio
source_status: SOURCED
dimensional_check: BALANCES
tags:
  - canon/formula
  - source/sourced
  - dim/balances
  - shape/law
  - kind/law
  - status/draft
inputs: {v: flight-speed, n_prop: propeller-speed, d_prop: propeller-diameter}
outputs: {j: advance-ratio}
---

# Advance ratio

**Canonical form**

```
J = V / (n_prop * D_prop)
```

**Produces** [[advance-ratio]]  ·  **from** [[flight-speed]] · [[propeller-speed]] · [[propeller-diameter]]

**Kind: a law.** A closed-form relation. Approval asks for its **source** and its **validity in the RC/UAV regime (ADR 0028)**.

**Dimensional check.** 🟢 balances — (m/s) / ((1/s)·m) is dimensionless.

**Source.** 🟢 SOURCED

> Standard propeller notation: the forward distance per revolution relative to the diameter. Used verbatim by the APC data files the tables come from.

**Validity in the RC/UAV regime (ADR 0028).** Exact.

*Remark (gh-1411, undated):* the implementation guards the division: `n_prop <= 0` or `D_prop <= 0` (each checked on its own, NaN fails; a propeller that does not turn) ends as `invalid_input` / `non_positive_value`, and a non-finite flight speed `V` as `invalid_input` / `non_finite_number` (gh-1533; V = 0 and a negative finite V stay allowed). Through the engine the guard cannot trigger (`propeller-speed` comes from the torque balance and is positive; `propeller-diameter` is checked positive at the input); it only protects a direct call of the relation.

## Implementations (1)

| node | claimed | verified | deviation |
|---|---|---|---|
| `aero_kernel/formulas/advance_ratio_from_speed.py` | AGREES | 🟢 | `J = V / (n_prop D_prop)` as one module-level relation `advance_ratio`, called by the formula and by the embedders (one implementation, ADR 0022). Agrees with the canonical form. A propeller that does not turn (`n_prop <= 0` or `D_prop <= 0`, each checked on its own) ends as `invalid_input`, since the advance ratio of a stopped propeller is undefined; a non-finite `V` ends as `invalid_input` |

No register node is mapped to this entry.

## Approval

- [ ] **Source** — citation real, or absence stated and adopted on the maintainer's authority
- [ ] **Regime** — holds in the RC/UAV regime (Reynolds, Mach, equipment), or the limitation is written down (ADR 0028)
- [ ] **Dimensions** — the check balances
- [ ] **Implementations** — all agree, or each deviation is declared and justified
- [ ] **Preconditions** — every binding condition holds, or the violation is ticketed
- [ ] **Inputs approved** — no formula is approvable before its inputs are

> While `status: draft` this entry **cites nothing and decides nothing**.
