# ADR 0032 — AeroBuildup is not a neutral-point world, tailless aircraft included

- **Status:** Accepted. **Amends [ADR 0031](0031-world-set-per-geometry-fact.md)** decision point 4 (the
  tailless world set); the mechanism of 0031 (points 1–3, a world set chosen by a geometry fact) stands.
  With it, [ADR 0027](0027-uncertain-quantities-as-intervals-over-method-worlds.md) point 7 holds again in its
  original wording for every layout: AeroBuildup is not a world for the neutral point.
- **Decided:** 2026-12-25, by the maintainer (GH #1559, "2 ok": the AeroBuildup world is dropped for
  tailless aircraft, the tailless neutral point is textbook / AVL).
- **Deciders:** Marc Szymanski (maintainer)
- **Confidence:** 🟢 CONFIRMED (maintainer decision, recorded in #1559)
- **Execution:** Ist with #1559 (`_reversa_sdd/calculations/canon/formulas/neutral-point.md`,
  `aero_kernel/formulas/neutral_point.py`; the AeroBuildup neutral-point path is deleted).

## Context

ADR 0031 (#1206) admitted AeroBuildup as the third neutral-point world of an aircraft without a horizontal
tail, because the reason for its exclusion in ADR 0027 point 7 — no wing–tail downwash (#1154) — does not
apply where there is no tail. The kernel read AeroSandbox's `x_np` from
`AeroBuildup.run_with_stability_derivatives(alpha=True, ...)` at the AVL world's operating point. Within a day,
the reference fleet showed that this value is not a neutral point in the sense the canon needs (#1559):

1. **It depends on the moment reference point `xyz_ref`.** WINDFREAK, same geometry and operating point:
   0.33467 m with `xyz_ref` (0, 0, 0), 0.33419 m with the plan's CG mark (0.3312, 0, 0.0123), 0.33588 m with
   only the mark's x. VOODOO: 0.42819 m against 0.42867 m. The spread (up to 0.5 % MAC, 1.7 mm on WINDFREAK)
   is as large as the smallest static margins of the plan models (WINDFREAK about 1 %). The textbook and AVL
   worlds do not move. A neutral point is a property of the aircraft, not of the reference point.
2. **It depends on the flight condition.** ME_163B with only the mass changed from 1.03 to 2.90 kg (PR #1567):
   the AeroBuildup neutral point moves from 0.443605 to 0.454806 m (+11.2 mm = 3.4 % of the 0.3285 m MAC); the
   textbook world is unchanged (0.428819 m), AVL moves by 0.8 mm (0.421144 → 0.421966 m).
3. **AeroBuildup has no wing-to-tail interaction at all** (installed AeroSandbox 4.2.9,
   `aero_buildup.py:261-270`): its stability derivatives are finite differences of a sum of independent
   strip and body contributions. For a tailless aircraft that is not wrong by construction, but nothing in
   the model makes its `x_np` more than the moment slope of those strips about `xyz_ref`.
4. **It contradicts a flown CG.** For LITTLE_PLANK_III (an unswept plank) it put the neutral point 3.25 % MAC
   **ahead of** the designer's CG mark, i.e. it called a flying model unstable; the tests carried this as a
   pinned exception (`UNSTABLE_AT_THE_MARK`). The textbook and AVL worlds lie behind the mark.

A world in the sense of ADR 0027 is an accepted method that is self-consistent for the quantity. A value that
moves with the moment reference and with the mass is not that, whatever its spread against the other worlds.

## Decision

**The neutral point of a tailless aircraft (`has_horizontal_tail` false) has the worlds `textbook` (quarter
point of the main wing's MAC) and `avl`. AeroBuildup is not a neutral-point world for any layout.** Tailed
aircraft keep `textbook`, `pappas` and `avl`, unchanged. The world set is still chosen by `has_horizontal_tail`
before the run (ADR 0031 points 1–3); the canon declares

```yaml
worlds: [textbook, pappas, avl]
worlds_by_fact:
  fact: has_horizontal_tail
  when_true: [textbook, pappas, avl]
  when_false: [textbook, avl]
```

The AeroBuildup neutral-point path, unreachable after this decision, is deleted (ADR 0021): the OPT adapter's
`neutral_point` with its request, solution and worker, `solvers.aerobuildup.evaluate_neutral_point`, and the
formula inputs `mu` (dynamic viscosity) and `a` (speed of sound), which only that world read.

## Consequences

- **A two-world interval for tailless aircraft.** The interval of ADR 0027 is `[min, max]` over the worlds
  that computed; nothing in it requires three worlds. Point 8 of ADR 0027 already admits one remaining world
  (an interval of width zero), and the canon model requires at least two worlds per set (ADR 0031), which
  `[textbook, avl]` meets. The interval stays a **lower bound** of the true uncertainty (ADR 0027 point 5); with
  two worlds it is narrower than with three, which states fewer methods, not more certainty. On the swept
  VOODOO the spread falls from about 6.7 % MAC (AeroBuildup aft) to the textbook–AVL gap of about 2.4 % MAC.
- **Downstream per world** (ADR 0027 rule 3): the design CG, the static margin, the fin volume and the lateral
  chain of a tailless aircraft carry the two worlds `neutral-point=textbook` and `neutral-point=avl`; the
  values of these two worlds do not change.
- **Goldens re-recorded.** The tailless members of the reference fleet (VOODOO, WINDFREAK, LITTLE_PLANK_III,
  SPECTRE, RCM_FLYING_WING, ME_163B) were re-recorded by running the kernel: every interval cell lost its
  AeroBuildup entry, and the textbook and AVL entries are unchanged. The pinned LITTLE_PLANK_III exception is
  gone; the general relation "every world's neutral point lies behind the designer's mark" covers it.
- **#1559 closes with the world** (the `xyz_ref` dependence no longer reaches a canon value).
- The `aerobuildup` world stays in the taxonomy: the roll rate and the aileron deflection use it.
- A later reintroduction of an AeroBuildup-type neutral point for tailless aircraft needs a new decision and
  a value that is independent of `xyz_ref` and of the flight condition.
