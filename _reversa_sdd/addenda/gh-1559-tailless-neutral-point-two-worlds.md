# gh-1559 — the tailless neutral point has two worlds (textbook, AVL)

| | |
|---|---|
| Issue | [#1559](https://github.com/szymansk/da3Dalus/issues/1559) |
| PR | pending |
| Merged | pending |

## Vigência

Vigente desde 2026-12-25.

## Summary

The `aerobuildup` world of the tailless `neutral-point` (#1206, ADR 0031) moved with the moment reference
point `xyz_ref` and with the flight condition, and put LITTLE_PLANK_III's neutral point ahead of the
designer's CG mark. The maintainer dropped it (2026-12-25, recorded in ADR 0032): a tailless aircraft has
the worlds `textbook` and `avl`, a tailed one `textbook`, `pappas` and `avl`, unchanged. The world set is
still chosen by `has_horizontal_tail` (ADR 0031 points 1–3). The AeroBuildup neutral-point path is deleted
(ADR 0021), and with it the formula inputs `mu` and `a`, which only that world read.

## Impacto por artefato da extração

| Unit | Section | Tipo | Delta |
|---|---|---|---|
| `calculations/canon/formulas/neutral-point.md` | front matter, canonical form, "Tailless aircraft", "Not used", approval | `regra-alterada` | `worlds: [textbook, pappas, avl]`, `worlds_by_fact.when_false: [textbook, avl]`; inputs `mu`, `a` removed; AeroBuildup is not a neutral-point world for any layout. |
| `calculations/canon/quantities/neutral-point.md` | definition | `regra-alterada` | The tailless interval is over textbook / AVL. |
| `calculations/canon/quantities/dynamic-viscosity.md`, `speed-of-sound.md` | "Used by" | `delta-de-dados` | `neutral-point` no longer reads them. |
| `calculations/canon/README.md` | `neutral-point` example, `has_horizontal_tail` row | `regra-alterada` | The example front matter and the fact's description follow the entry. |
| `adrs/0027`, `adrs/0031` | status lines, point 7 / point 4 | `regra-alterada` | Cross-referenced to ADR 0032; the decision itself lives in ADR 0032. |
| `aero_kernel` | `OptiAdapter.neutral_point`, `NeutralPointRequest`, `NeutralPointSolution`, `neutral_point_worker`, `solvers.aerobuildup.evaluate_neutral_point` | `componente-extinto` | Deleted; the kernel reads no neutral point from AeroBuildup. |
| `aero_kernel` | results of tailless aircraft | `delta-de-contrato-externo` | The `neutral-point` interval and everything downstream of it (design CG, static margin, fin volume, lateral chain) carry the worlds `neutral-point=textbook` and `neutral-point=avl` only; no `neutral-point=aerobuildup` key any more. No app or frontend code named that key. |

## Decisions now implemented

- Maintainer decision 2026-12-25 on #1559 ("2 ok") — recorded in
  [`adrs/0032-aerobuildup-is-no-neutral-point-world.md`](../adrs/0032-aerobuildup-is-no-neutral-point-world.md).

## Approved departures

none

## Marker candidates for the next re-extraction

- `calculations/canon/` — `neutral-point` worlds: tailed textbook / Pappas / AVL, tailless textbook / AVL.

## Fontes

- Issue #1559 (observation, comment of the ME_163B mass measurement, decision comment of 2026-12-25)
- ADR 0032
