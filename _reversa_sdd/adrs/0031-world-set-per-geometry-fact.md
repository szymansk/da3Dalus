# ADR 0031 — A formula may choose its world set by a geometry fact; AeroBuildup is a neutral-point world without a horizontal tail

- **Status:** Accepted. **Amends [ADR 0027](0027-uncertain-quantities-as-intervals-over-method-worlds.md)**
  point 7 for aircraft without a horizontal tail; point 7 stands for every tailed aircraft. **Point 4 amended by
  [ADR 0032](0032-aerobuildup-is-no-neutral-point-world.md)** (2026-12-25, #1559): AeroBuildup is not a
  neutral-point world for any layout; the tailless worlds are textbook and AVL. Points 1–3 (the mechanism) stand.
- **Decided:** 2026-12-24, by the maintainer (GH #1206, option C of the agent's report: "one application,
  the world set chosen from a geometry fact", with the tailless worlds `textbook`, `aerobuildup`, `avl`).
- **Deciders:** Marc Szymanski (maintainer)
- **Confidence:** 🟢 CONFIRMED (maintainer decision, recorded in #1206)
- **Execution:** Ist with #1206 (`aero_kernel/graph.py`, `aero_kernel/canon/model.py`,
  `_reversa_sdd/calculations/canon/formulas/neutral-point.md`).

## Context

The neutral point is an interval over method worlds (ADR 0027). For a tailed aircraft the worlds are
textbook, Pappas and AVL; AeroBuildup was excluded because it has no wing-tail downwash and lies about
10 % MAC aft (#1154). For a tailless aircraft (a flying wing, a plank) the Pappas world has no meaning
(it is a barycentre of wing and tail), while the reason against AeroBuildup does not apply: there is no
tail for the downwash to act on. The maintainer decided the tailless world set `textbook` (quarter point
of the main wing's MAC; Scholz 07_WingDesign §7.1, Sadraey §11.4), `aerobuildup` (AeroSandbox, `x_np` from
the stability derivatives) and `avl` (as for tailed aircraft).

Before this decision the canon could not express it. Worlds belonged to the formula, an application had
no world set of its own, a quantity has one producer (ADR 0022), and the `when` vocabulary has no
negation. Three options were laid out on #1206: reuse the exclusion of ADR 0027 point 8 (rejected: a world
would have to compute a stand-in value, every tailed aircraft would carry a fourth world and its goldens
would change), worlds per application (rejected: needs a second producer of one quantity and a new
condition term), and the world set chosen from a geometry fact (chosen).

## Decision

1. **A formula may declare its world set per geometry fact.** Besides the plain `worlds: [...]` (unchanged
   for every other formula), a formula may carry `worlds_by_fact` with one fact of the closed `when`
   vocabulary and two world sets, one for the fact true and one for it false. `worlds` then lists the
   union, which the taxonomy maps to tools as before.
2. **The fact is evaluated before the run**, from the `surface_type`-derived facts of the geometry
   (`graph.facts_from_geometry`), never from the planform. Exactly one set applies to an aircraft; the
   run's world assignments are the Cartesian product over the chosen sets (ADR 0027 rule 3).
3. **No silent default.** A subtree whose world sets have not been chosen from facts, or whose fact has no
   implementation yet, is a graph error; the union is never used as a run's world set.
4. **Amendment of ADR 0027 point 7.** AeroBuildup is a neutral-point world for an aircraft **without a
   horizontal tail** (`has_horizontal_tail` false; a V-tail counts as a horizontal tail). The reason for
   its exclusion — no downwash at the tail (#1154) — does not apply where there is no tail. For an
   aircraft with a horizontal tail or V-tail point 7 stands unchanged: textbook, Pappas and AVL. *(Amended by
   ADR 0032: the tailless worlds are textbook and AVL; AeroBuildup is no neutral-point world for any layout.)*

## Consequences

- Tailed aircraft are unchanged: their world set, its order and their goldens stay as they are.
- No change to the producer rule (ADR 0022 holds: one entry, one producer) and no new `when` term.
- Every place that expects the neutral-point worlds by name has to accept the tailless set; world keys
  stay `neutral-point=<world>`.
- The mechanism is general but has one user; a second user needs no further decision, only its canon
  entry.
