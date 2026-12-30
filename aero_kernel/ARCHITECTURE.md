# aero_kernel — Architecture (lean arc42)

> **Status: draft for approval (#1174).** Once the maintainer approves it, this document is the
> **binding template** for every ticket of Epic #1173 (#1174–#1178). Whoever changes something stated
> here changes this document first.
>
> **Precedence.** Where a ticket of the epic says something different (e.g. "manifest",
> `@formula(slug, inputs, outputs)`, graph from `scripts/canon_to_json.py`), this document wins and the
> ticket is corrected.
>
> **What is not in here:** the content of the formulas (→ the canon in `_reversa_sdd/calculations/canon/`)
> and the decisions (→ ADRs and register K, chapter 9). This document links; it does not repeat.

---

## 1. Goals and quality goals

**Task.** `aero_kernel` executes the calculation canon. It receives the complete data of one aircraft and
a list of requested quantities, and returns values, intervals, warnings and errors. Whether an input is
assumed or measured is irrelevant to it. It computes; it does not judge (canon rule A10).

**First purpose (Epic #1173).** Show that the canon computes stably before the canon is approved. Later it
becomes the app's single source of computation (register epic "implement the calculation canon").

| Prio | Quality goal | Measured by (→ ch. 10) |
|---|---|---|
| 1 | **Extensible without contradictions.** A new canon entry is an addition, not a redesign. | Q1, Q2 |
| 2 | **Traceable.** Every value leads back to its canon entry, application, tool and versions. | Q3 |
| 3 | **Stable and honest.** No silent substitutes; what cannot be computed is named. | Q4, Q5 |
| 4 | **AI-ready.** Errors are structured, machine- and human-readable, and carry a hint on what to do. | Q6 |
| 5 | **Efficient without state.** Identical inputs are never computed twice. | Q7 |

## 2. Constraints

- Python 3.11–3.12 with Poetry.
- Dependencies are limited to numpy, pydantic, aerosandbox and avl-binary.
- The fast CI tier runs **without** AeroSandbox and AVL.
- One unit per quantity, the canon's: SI-coherent, with the canon's declared exceptions (angles in
  `deg`, `deg/s`; `Wh`; `rpm/V`; `mAh`, `1/h` for the battery as the catalogue holds it). No conversion inside the kernel except the geometry's millimetre fields.
- Everything in the source tree is English (ADR 0029).
- PEP 8, Pydantic v2 for all data types, full type annotations; enforced by `ruff` (strict rule set in
  `aero_kernel/ruff.toml`) and `pyright` in strict mode (module CLAUDE.md).
- The ADRs listed in chapter 9 are binding.

## 3. Context and boundary

**`aero_kernel` is a pure Python library with an asynchronous programming API**, not a service. It has no
REST endpoint, no HTTP and no server process. It offers **two interfaces** with the same request and
result types:

```python
from aero_kernel import compute, CachedKernel
from aero_kernel.schema import AircraftInput, ComputeRequest

# 1. stateless: a pure function, no cache, no state between calls
result = await compute(AircraftInput(...), ComputeRequest(quantities=["stall-speed"]))

# 2. cached: a facade object that holds a node cache and puts it in front of the same computation
kernel = CachedKernel(max_entries=4096)
result = await kernel.compute(AircraftInput(...), ComputeRequest(quantities=["stall-speed"]))
```

Both interfaces return the same values for the same input (Q7). Which one a caller uses is its choice: tests,
golden values and the robustness run use the stateless function; the app uses one long-lived
`CachedKernel` (`app/services/canon_service.py`, the Expert View, #1332).

The input and output types are Pydantic models, so they also have a JSON form and a JSON Schema. That is
for data exchange (golden files, agents, a later REST or MCP layer), not a network interface. Exposing the
kernel over REST or MCP is the app's job, through the register epic: the app's services `await compute()`
and the existing `app/api/v2` and MCP layers stay where they are (ADR 0019, ADR 0025).

```
        tests (aero_kernel/tests)        robustness run (tools/robustness.py)
                     \                     /
                     compute(AircraftInput, ComputeRequest) ──→ ComputeResult
                     |   aero_kernel/   |
                     └──────────────────┘
          reads: its own canon model (canon/canon_model.json, shipped in the package)
   import: external canon document (_reversa_sdd/calculations/canon/) ──→ importer ──→ canon model
           (a deliberate, separate step; never at runtime)
          calls: AeroSandbox (AeroBuildup, Opti, atmosphere), AVL (subprocess)
   later:  app/services · copilot (#902) · MCP — through the register epic, not now
```

- **Inward boundary.** `aero_kernel/` **never** imports `app/`, `cad_designer/` or `scripts/`. The app calls
  the kernel, never the other way round.
- **No second producer (ADR 0022).** Until the register epic switches the app over, the app shows no values
  from the kernel.
- **Not inert (ADR 0021).** The kernel is still in use from day one: tests, the CI job and the robustness run
  all call it (Epic #1173).
- **No triggering, no storage.** When computation runs (K28, K29) and where results are kept (snapshot) is
  the caller's decision. The kernel supplies the dependency subtree (A1) and the cost class for that.

## 4. Solution strategy

1. **The kernel interprets its own machine-readable canon model.** The canon document in `_reversa_sdd/` is
   the human source. A structured **import process** (ch. 8.9) translates it into a versioned JSON **canon
   model** that ships inside the package. The model holds quantities, formulas, applications,
   preconditions, units, roles, worlds and cost class. At runtime the kernel reads only this model, never the
   external document. Code registers **implementations** per formula only; dependencies never come from
   code.
2. **The whole canon is declared,** including what is not implemented yet (`not_implemented`).
3. **Formula ≠ application.** One implementation per formula. Applications bind inputs and carry a
   condition (canon README, "One formula, several applications").
4. **Method worlds instead of interval arithmetic** (A11, ADR 0027). Each world runs through the whole
   subtree, and the interval is formed only at the end.
5. **Stateless core, cache as a facade.** `compute()` is a pure function without state. `CachedKernel` is a
   facade that owns a cache and the in-flight deduplication and delegates to the same engine (ch. 8.4).
   Cache keys come from content and versions, never from identities.
6. **Solvers behind thin adapters.** Formulas talk to adapters, never to AeroSandbox or AVL directly. That
   keeps them mockable in the fast tier, and capability errors arise in one place.

### 4.1 Build order — a vertical slice first (maintainer, 2026-10-16)

"A good slice first, then broaden by KISS." Each step adds only what its formulas need:
1. **Slice:** `weight-from-mass`, `air-density-isa` (the ATM adapter), `dynamic-pressure` — importer on the
   real canon, the `Build`, a lean engine, an end-to-end test against hand-computed values (`aero` tier).
2. **Geometry:** `wing-loading` via `airplane-geometry` (`S_ref`).
3. **Solver path:** `stall-speed` — AeroBuildup/Opti adapters, applications, `when`, postconditions,
   configured airplanes, polar values.
4. **Method worlds:** `minimum-drag-speed` first (it sets the lift coefficient of the AVL world, #1204), then
   `neutral-point` (A11 intervals, AVL) with `static-margin-measured` (#1203) and `centre-of-gravity-design` (#1214).
5. **Embedding:** the propulsion relations and the optimisers; `mass-envelope` last (embedding, worlds and
   long runs together).
Engine features named "built with the first embedder" (or with a later step) are specified here but not
built before that step (ADR 0021). Appendix A's last column predates this order.

## 5. Building blocks

```
aero_kernel/
  api.py            async compute(aircraft, request) — the stateless interface; CachedKernel — the cached
                    facade (owns its DedupedCache: the LRU cache and the in-flight deduplication, and
                    one SolverRuntime for its lifetime)
  build.py          the internal Build (shipped model + digest + checked registry), loaded once on first use
  engine.py         walks the graph; takes an optional node cache (none = stateless)
  runtime.py        executor: worker slots with model affinity, concurrency limit, cancellation
  geometry.py       AirplaneGeometry and its sub-models (format mirror, mm → m at parse, ch. 8.11)
  components.py     Components, the fitted motor, battery and propeller, pushed (ch. 8.11)
  schema.py         AircraftInput, ComputeRequest, ComputeResult, QuantityResult, Timing, TimeBounds, Polar,
                    KernelWarning, Provenance (Pydantic, extra="forbid"); re-exports AirplaneGeometry and KernelError
  canon/            canon_model.json         the interpreted canon (versioned, committed)
                    canon_model.schema.json  JSON Schema of the canon model
                    IMPORT_REPORT.md         report of the last import (content hash, findings, the formula table)
                    model.py                 the canon-model types (Pydantic; the schema is generated from them)
                    load.py                  load + schema/version and reference check at runtime
  importer/         parse.py · normalise.py · validate.py · diff.py · write.py · __main__.py
                    external canon document → canon model (ch. 8.9); not imported at runtime
  graph.py          subtree, order, world expansion, upstream_failed
  registry.py       @formula(slug), @precondition(slug, id), @postcondition(slug, id) — implementations ↔ canon model (ch. 8.12)
  formulas/         one file per canon formula (file name = slug, with underscores)
  solvers/          aerobuildup.py · aero_model.py (model functions, worker cache) · avl.py · opti.py · atmosphere.py
  cache.py          MemoryCache (LRU), DedupedCache (in-flight deduplication), Entry, cache_key, build_digest
  timing.py         run-time arithmetic of a quantity and the chain before it (ch. 8.3); pure
  validate.py       physical admissibility of the input and `values` against the canon (ch. 8.11)
  canonical.py      canonical JSON and the SHA-256 helper, shared by the canon model hash and the cache keys
  errors.py         error catalogue (ch. 8.1): `ErrorCategory`, `KernelError`, the closed code table
                    (code → category), `FormulaError`, upstream aggregation; imports no other module
  __init__.py       public API; adds the NullHandler to the `aero_kernel` logger (ch. 8.14)
  evaluation/       rules.py (rule table, shipped `rule_table.json`, check against the canon model) · evaluator.py (result + rule table → verdicts with a self-contained `text`, `summarize_verdicts`, red/yellow verdicts logged at INFO on `aero_kernel.evaluation`; #1289)
                    the judgement the canon never makes (A10); pure; not called by `compute()` (#1276)
  tools/            robustness.py (#1178)
  tests/            unit, property, golden, traceability and error tests
```

| Block | Responsible for | Must not |
|---|---|---|
| `api` | accept the request, validate, walk the graph, build the result | compute |
| `canon` (load) | load the canon model, check schema and version | read `_reversa_sdd/`; know formulas |
| `importer` | translate the external canon document into the canon model | run during `compute()` |
| `graph` | dependencies, worlds, error propagation | call tools |
| `formulas/*` | exactly one canon formula | compute a second formula; judge thresholds (A10) |
| `solvers/*` | call the tool, report its version, translate tool errors | know canon names |
| `evaluation` | judge computed values against a rule table: inside, below, above, partly (interval), not applicable, not available | compute a physical quantity; hold a band in code (bands are data, `_reversa_sdd/calculations/evaluation/`); read YAML (Q12; `importer/rule_table.py` generates the shipped `evaluation/rule_table.json` from the YAML at dev time, `shipped_rule_table()` loads it) |
| `cache` | map keys to results | change results |

## 6. Runtime view — one call

```
await compute(aircraft, request)
 0 the shipped Build (loaded once on first use) → missing or broken: every quantity internal, escalate
 1 validate(aircraft)                      → any finding: ComputeResult with input_errors, nothing computed
 2 resolve request.quantities              → unknown slug: that quantity error invalid_input, rest goes on
 3 canon_model.subtree(quantities)         → applications, topologically sorted (ch. 8.13)
 4 per application: evaluate its condition → not met → status not_applicable (+ dependents, ch. 8.13)
 5 per application and world assignment (A11), in graph order, concurrently where independent:
     cost class minutes and include_long_runs off → skipped (long_run_not_included)
     a predecessor failed/skipped/not applicable  → status by precedence (ch. 8.13)
     required input value missing                → error invalid_input, code missing_input
     [CachedKernel only] key from the direct input values (and the call's rule overrides) → hit → reuse,
       from_cache = true
     else check preconditions, then await the implementation inside the time budget (ch. 8.10)
       success → outputs + warnings (regime warnings come from the solver adapters, ch. 8.2)
       FormulaError / other exception → KernelError (other exceptions → internal)
 6 per quantity: merge worlds → value, or interval {min, max, worlds}
 7 ComputeResult (ch. 8.3) with provenance
```

## 7. Deployment

A Python library inside the same repository (package `aero_kernel/`), imported in-process by its callers;
no server, no process of its own. AVL runs as a subprocess in a temporary
directory. **POSIX only** (macOS, Linux, the Linux containers): external processes run in their own
session and are killed as a process group (`os.killpg`). Windows is not supported; there is no untested
fallback path (ADR 0021).

## 8. Cross-cutting concepts

### 8.1 Error model (AI-ready)

An error means **no value**. A value with a caveat is a **warning** (8.2), not an error.

`KernelError` fields:
- `code`, `category`, `retryable`, `escalate`
- `quantity`, `formula`, `application`, `world`, `input_path`
- `message`: the cause, in natural language
- `hint`: what to do
- `detail`: data

| Category | retryable | escalate | Meaning | Example hint |
|---|---|---|---|---|
| `invalid_input` | no | no | input is physically inadmissible | "Chord at `wings.W.x_secs[2].chord` must be > 0." |
| `unsupported_configuration` | no | no | the method does not cover this layout, or a target lies above what the method itself can reach (code `target_above_method_maximum`, `detail` = the maximum reached and the input at which it occurs, e.g. the roll rate and δ_a), or every method world of a quantity declared itself outside its validity (code `all_worlds_outside_validity`, `detail.worlds_excluded`, ch. 8.13) | "The textbook neutral-point formula needs a horizontal tail." |
| `not_implemented` | no | no | the canon formula has no implementation yet | "`max-sustained-turn-rate` is in the canon, not in the kernel." |
| `not_converged` | yes | no | the solver found no solution | "Change the start value or the operating point." |
| `timeout` | yes | no | the time budget was exceeded | "Raise the budget or request it as a long run." |
| `tool_unavailable` | no | yes | a tool is missing (AeroSandbox, AVL) | "Use an environment with the aero dependencies." |
| `upstream_failed` | as predecessor | as predecessor | a predecessor quantity has no value | "Fix `stall-speed` first." |
| `internal` | no | yes | programming error | "Report it; attach input and provenance." |

`escalate = true` means an agent cannot resolve this itself; a human has to act. `retryable` and `escalate`
follow from the category (the table), never set per error; for `upstream_failed` they are derived from the
root causes (below).

**The code table is closed.** Every `code` belongs to exactly one category and is listed in `errors.py`; a
new code is added there, never invented at the raise site. So an agent can rely on the codes, and a root
cause's flags follow from its code alone.

**`not_applicable` is no category.** It is a `QuantityResult.status` with a `reason` (ch. 8.3), not a
`KernelError`: the application does not exist (no separate flap and aileron → no butterfly approach), so
nothing failed. The category enum holds only the eight rows above.

- **`compute()` never raises for computational failure.** Everything is in the `ComputeResult`. It raises
  only `asyncio.CancelledError` and Pydantic `ValidationError` when the caller builds a malformed
  `AircraftInput` or `ComputeRequest` (wrong types, unknown fields). Physically inadmissible but well-typed
  input is not an exception: it is returned in `ComputeResult.input_errors`.
- **Not converged** (`not_converged`): `avl_roll_branch_inconsistent` (AVL's Newton iteration landed on a spurious branch); `avl_trim_not_converged` (AVL reaches no state without pitching moment, or the pitch control has no effect on the balance) and `avl_trim_branch_inconsistent` (the trimmed deflection is not the linear solution of AVL's own derivatives), both of `elevator-trim` (gh-1619).
- **`upstream_failed` with several failed predecessors:** `retryable` is true only if every root cause is
  retryable; `escalate` is true if any root cause escalates. `detail.causes` lists the root
  `KernelError`s (quantity, code), never the chain in between.
- **Refused layouts and tool limits** (`unsupported_configuration`): `outside_propeller_table` — the propeller table does not cover the operating point (a propeller speed outside the first and last rpm block, an advance ratio beyond a block's range, or no balance found on the rpm grid points the table covers; never extrapolated, `detail`: the point and the range, gh-1411); `propeller_windmilling` — the propeller is driven by the airstream (negative `C_P` on the covered points) and the torque balance of a driven propeller has no solution (gh-1411); `no_thrust_at_full_throttle` — the drive train gives no thrust at full throttle, so the thrust demand ratio is undefined (gh-1411); `no_feasible_speed` — the airplane cannot fly the state of a powered-performance formula at any speed at full throttle: the thrust is below the drag, the wing cannot carry the lift, or the propeller table ends before any speed is feasible (the message says which; gh-1414); `no_level_flight_speed` — no scan speed of `endurance-and-range-optimum` lies inside the domain (level flight at full throttle or less, on the propeller table; `detail`: the stall speed, the Mach-limit speed and the outcome per speed, gh-1415); `non_positive_battery_power` — the drive train draws no power at a speed, so no flight time follows (gh-1415); `unsupported_layout` — the neutral point
  is defined for one `main_wing` with one `horizontal_tail` or `v_tail` (any `vertical_tail` and `winglet`), decided from
  `surface_type` only, before any world runs (`detail.surface_types`, ch. 8.5); `avl_array_limit` — the
  declared AVL mesh overflows AVL's vortex array (`detail`: the mesh), never retried on a coarser mesh;
  `roll_device_on_unmirrored_surface` — a device acting as aileron sits on a wing that is not mirrored (no
  fleet aircraft has one, ADR 0021; `detail`: wing key, device label, role); `flap_on_unmirrored_surface` —
  the same for a deflected flap (`flap`, `flaperon`, #1212); `missing_hinge`
  (`invalid_input`) — a driven roll device or a deflected flap without `rel_chord_root`, the tool's default hinge is never used;
  `flap_deflections_differ` — deflected flaps at different angles reach AVL, which holds them as one control variable;
  `hinge_line_discontinuous` — two driven segments meet at a rib with different hinge lines (AVL holds one
  value per section; `detail`: wing key, y (`at_m` and device in the hinge-moment mesh), the jump in hinge x
  `jump_m` and the `join_tolerance_m` it exceeds, both also in the message, gh-1582); `hinge_device_on_unmirrored_surface` — a control surface sits on
  a wing that spreads sideways and is not mirrored (the hinge-moment procedure, #1399); `duplicate_surface_key`
  (`invalid_input`) — two control surfaces have the same key `<wing>.<device>[_left|_right]`;
  `no_control_in_role` — the role's condition holds but no segment carries a device acting in it (a device on
  the last rib of a wing spans nothing); `hinge_outside_chord` — a hinge beyond the trailing edge (hinge > 1), or at the trailing edge (exactly 1, zero control chord) on every rib of a device or on a rib inside it (two surfaces touching at a point); exactly 1 at the first or the last rib of a device is a control tapering to a point and is allowed since gh-1561. The message says which case. A hinge at 0 is allowed since gh-1541: the section turns as a whole and the hinge moment is that of the whole section about its leading edge. A negative hinge is allowed since gh-1544 (format version 6): the section turns as a whole about an axis ahead of its leading edge; `hinge_axis_kinked` — such a device's axis points `x_le + h c` do not lie on one straight line (farther than the rule `hinge-moment-axis-straight`'s `axis_tolerance` times the device's largest chord; `detail`: wing, device, rib, deviation, tolerance): moments about different lines are not added.
- **The parabolic polar fit (#1401):** `empty_fit_window` and `invalid_fit_points` (`invalid_input`) — the window of `C_L` is empty, or the rule's `fit_points` is no integer of at least 3; `defective_solver_drag` (`not_converged`) — a level-flight point with a solver `C_D` at or below zero, refused before anything is divided by it.
- **Violated precondition or postcondition:** the canon entry says per check `on_violation: warning | error`.
  `warning` → a `warning` warning and the value is returned. `error` → `unsupported_configuration`, code
  `precondition_violated` / `postcondition_violated`, `detail.precondition` / `detail.postcondition` = its
  id; for a postcondition **all outputs of that application** (in that world) are discarded, never
  returned (ADR 0020): they come from one evaluation, so a failed check on one invalidates the others.

### 8.2 Warnings

`KernelWarning` (not `Warning`, which would shadow the builtin), the `DesignWarning` shape of ADR 0020:
`severity` (`notice` | `warning` | `error`, ADR 0020: `notice` a legitimate, declared substitution
(domain practice); `warning` the number is usable, its confidence reduced; `error` the number is not
physically meaningful, do not build on it), `code`, `message`, plus `origin` (the quantity where it arose; `None`
until the engine sets it, since adapters know no canon names), `world` (the method world it arose in, or
`None`) and `detail` (the values it carries, e.g. the default taken or NeuralFoil's confidence). There is
no separate `quantity` field: the reporting quantity is the `QuantityResult` that lists it.

Warning codes are a **closed table** like error codes (ch. 8.1), each with its fixed severity; a source
adds its codes when it is built. `severity` stays a **required** field, so the public JSON schema and every
dump always carry it (ADR 0019); code builds warnings through the named constructor
`KernelWarning.of(code, message, …)`, which takes the severity from the table, and a given severity that
contradicts the table is rejected. A quantity's result lists its own warnings and those of its subtree,
deduplicated by their **full content** (`code`, `origin`, `world`, `message`, `detail`): a warning that
reaches a quantity along several subtree paths is one warning, while two warnings that differ only in
`detail` (`geometry_deflection_ignored` for two devices, both with origin `airplane`) stay two. The engine
collects and deduplicates; the result type only rejects exact duplicates. A V_S evaluated at Re 2·10⁴ thus warns on V_S and on everything computed from it.

Sources:
- the regime (ADR 0028): chord Re band 3·10⁴–1·10⁶, "bubble-sensitive" below 7·10⁴, Mach ≤ 0.3, warned up
  to 0.6, an error beyond. **Checked where Re and Mach become known:** in the aerodynamic solver adapters, per evaluation,
  from the section chords in metres, the evaluated V and the speed of sound at the altitude. Not in input
  validation, which does not know V. Re is evaluated per station and aggregated (ADR 0028, amended
  2026-11-01, #1342): one warning per surface, judged at its MAC, and one per control device with a station
  below the band; every one says where and how much of the surface or device it concerns (ch. 8.8)
- violated or unchecked preconditions
- a method world outside its stated range (`world_outside_validity`, `notice`, ch. 8.13): the world leaves the interval and the warning carries its value and the limit
- the missing fuselage (`fuselage_not_modelled`, `notice`, origin `neutral-point`, once per world): none of the
  three neutral-point worlds models a fuselage, whose contribution is destabilising, so the interval is biased
  aft and a static margin computed from it is over-reported (`static-margin-measured` inherits it). `notice`: a
  deliberate, declared simplification (maintainer 2026-10-24, #1205). The message claims no number: the
  fuselage moves the neutral point forward, typically by a few percent MAC, so the computed static margin is
  optimistic and the first-flight CG is chosen rather forward (maintainer 2026-11-05, #1347: the models
  disagree per aircraft, 2-11 % MAC with AVL bodies and 0.4-11 % with AeroBuildup, so no figure is reliable)
- the equivalent fuselage section (`fuselage_section_equivalent`, `notice`, origin `airplane`, #1307): AeroSandbox has one
  shape exponent per section, so a section with two is replaced by the symmetric one of the same width, height and
  centre and the same cross-section area; `detail`: the section path, `n`, `n_lower`, `n_equivalent`. The perimeter
  (wetted area) is kept only approximately
- the canopy merge (#1355 slice 2, canon rule `canopy-merge`, origin `airplane`, from validation): the solvers see
  every canopy merged into the body it is `attached_to` (`solver_bodies.merged_bodies`, the one producer that
  `to_asb_airplane`, `avl_body.mesh_bodies` and validation read, ADR 0022): the envelope of parent and canopies
  per station, refitted to a split super-ellipse that keeps each half's area, so only the canopy's visible part
  counts (maintainer decision 2026-11-05). `canopy_merged_into_fuselage` (`notice`, one per canopy; `detail`:
  `canopy`, `parent`, `canopies_on_parent`, `merged_stations`, `canopy_wetted_area_m2`,
  `visible_wetted_area_added_m2`, `area_max_deviation`, `perimeter_max_deviation`); `canopy_merge_exponent_clamped`
  (`warning`): a refitted exponent clamped to the configured bracket; `canopy_off_centre` (`warning`): a canopy
  whose `xyz[1]` differs from its parent's, counted with its offset on both sides. Grid, bisection tolerance and
  bracket are numeric settings (`opt_body_merge_*` in `config.yaml`), reported among the solver settings of
  AeroBuildup and AVL. Declared only for an admissible input
- the spinner merge (#1375, canon rule `spinner-merge`, draft, origin `airplane`, from validation): after the
  canopy merge, every body of `role` `spinner` is merged into the body it is `attached_to` (as merged with its
  canopies; `solver_bodies.merged_bodies`, the same one producer): the spinner's sections beyond the parent's
  end, then (tractor) or before (pusher) the parent's, the joint station the canopy envelope of both, refitted
  with the same settings. AVL and AeroBuildup see the full nose; the stored document is unchanged.
  `spinner_merged_into_body` (`notice`, one per spinner; `detail`: `spinner`, `parent`, `end` (`front` or
  `rear`), `merged_stations`, `spinner_wetted_area_m2`); `spinner_merge_exponent_clamped` (`warning`): a joint
  exponent clamped to the bracket. Declared only for an admissible input
- the straight body axis (#1358, canon rule `fuselage-axis-straightened`, origin `airplane`, from validation):
  AeroBuildup takes each segment's axis from two consecutive section centres, so a stepped centre would be a
  steeply inclined segment with Jorgensen crossflow drag at α = 0. For AeroBuildup only, after the canopy merge,
  the z of every section centre of a body becomes the unweighted least-squares line z(x) through all its centres
  (`body_axis.aerobuildup_bodies`, the one producer that `to_asb_airplane` and validation read, ADR 0022); x, y,
  `a`, `b`, `n`, `n_lower` stay, AVL and the stored document keep the true centres (maintainer decision
  2026-11-07). `fuselage_axis_straightened` (`notice`, one per changed body; `detail`: `fuselage`, `sections`,
  `largest_shift_m`, `section_index`, `x_m`). A body with fewer than two sections or within
  `opt_body_axis_tolerance` (`config.yaml`, numeric, reported among AeroBuildup's solver settings) of its line is
  unchanged and not declared. Declared only for an admissible input
- the kernel's drag (`induced_drag_viscous_factor_removed`, `notice`, #1346, ch. 8.8): AeroBuildup's full-scale
  viscous factor `k_e,D0` is taken out of its induced drag on every drag the kernel reads; one per evaluation
  (evaluate, best glide, minimum sink, the level-flight polar of `parabolic-polar-fit`; not the stall, whose values read lift only — the reader of the published
  polar's `C_D` declares it), `detail`: `k_e_d0` and `induced_drag_share_removed`
- AVL mesh validity (ch. 8.8): `avl_mesh_not_converged` (`warning`; `detail`: both values and meshes) and
  `avl_refinement_unchecked` (`warning`)
- joined surfaces in an AVL run (gh-1637, ch. 8.8, canon rule `avl-surface-joint`): `avl_joint_gap_bridged`
  (`notice`; two surfaces separated by a gap inside AVL's core radius are written as one component, the
  geometry unchanged), `avl_joint_off_station` (`warning`; a surface meets the main wing or a horizontal
  tail between two of its stations, or two surfaces cross away from their ends; the two stay separate
  components and the finite core damps their interaction) and `avl_joint_kept_apart` (`warning`; a
  joint that would put the main wing and a horizontal tail into one component is not made). All three
  carry the same `detail`: `first`, `second`, `gap_m`, `tolerance_m`, `offset_m`, `axis` and `at_m`
  (where on `second`), `station_below_m`, `station_above_m`, `crossing`
- the averaged hinge line of a roll device or deflected flap (`hinge_line_averaged`, `notice`, ch. 8.8):
  AeroBuildup holds one hinge per segment, so a tapered hinge line is replaced by the mean of its root and tip
  (`detail`: wing key, device, `root`, `tip`, `used`)
- the model range of a deflected flap (#1212, ch. 8.8): `control_surface_fit_range_unknown` (`notice`) from
  AeroBuildup, whose flap is the shift `tau * delta` of the clean section's angle of attack (the section's
  C_L,max is not raised; `detail.flaps`: wing, device, `deflection_deg`), and `avl_flap_linearised`
  (`notice`) from AVL, whose flap rotates the panel normals linearly in the deflection, without separation
- the elevator trim (gh-1619, ch. 8.8), on every result of `elevator-trim`: `trim_thrust_neglected`, `trim_inviscid_linear`, `trim_no_stall` (`notice`), and `trim_lift_coefficient_above_maximum` (`notice`; `detail`: `cl`, `cl_max`) when the lift coefficient of the point exceeds the canon's C_L,max of that configuration
- a design target taken from its canon default (`default_target_used`, ch. 8.11)
- the route an `optional:` parameter selected (ch. 8.5); route B of the drive train, `powertrain_route_winding_resistance` (`notice`, `detail.route`, gh-1411): the manufacturer's winding resistance balances the torque, ESC and cable resistance are not in it, the nominal pack voltage is used; route A, `powertrain_route_power_limit` (`notice`, gh-1575; `detail`: `route` `A`, `limit` `max_power_w`, `p_mot_max_w`, `eta_mot`): no published `R_m`, the free-run speed limited by `eta_mot · P_mot,max`, the rpm drop below the limit not modelled (upper estimate), part-load battery power as shaft power over one efficiency
- a canon default taken for an absent catalogue value (`catalogue_default_used`, `notice`, gh-1575, ch. 8.11): datum, value and source
- tool validity conditions, raised in the adapters (ch. 8.8), and reference points an entry cites
- active bounds in the optimiser: `optimum_at_domain_bound` (`warning`, gh-1415): the greatest endurance or range lies on a bound of the speed domain — the stall speed, the lowest speed the level-flight solve converges at, the Mach limit of the regime, or the last speed the drive train holds (`full_throttle`) or the propeller table covers (`propeller_table`); `detail`: `objective`, `bound`, `edge_v_ms`, `v_ms`

The A11 "not validated" marker is the field `QuantityResult.validated`, not a warning.

### 8.3 Result contract

`ComputeResult` fields:
- `quantities`: one `QuantityResult` per requested slug, in request order. Only requested quantities are
  returned, not the intermediate nodes of the subtree.
- `input_errors[]`: `KernelError`s of category `invalid_input` from validation (step 1). Non-empty means
  nothing was computed and `quantities` is empty.
- `provenance` (ch. 8.4).

`QuantityResult` fields:
- `slug` and `unit` (the quantity's canon unit, ch. 8.11); `unit` is `None` exactly when the kernel knows no
  quantity of that slug (an unknown or malformed slug, or no loadable model) — required whenever `status` is `ok`
- `status`: `ok`, `not_applicable`, `skipped` or `error`
- `reason` for every status other than `ok`: machine-readable `code` plus natural-language `message`
  (`not_applicable`: `condition_not_met`, `not_given` or `depends_on_not_applicable`, ch. 8.5; `skipped`: `long_run_not_included` or
  `depends_on_skipped`; `error`: see `error`)
- `value`, `interval {min, max, worlds{assignment: value}}` (ch. 8.13) **or** `surfaces`, exactly one when `ok`,
  none otherwise. `value` is a float in the quantity's canon unit. `surfaces` is the value of a
  `per_control_surface` quantity (`hinge-moment`, #1399): per surface key
  `<wing>.<device>[_left|_right]`, per application id, a float in the canon unit; the union of the entries of
  the applicable applications, a surface acting in two roles carries two entries. Its `application` field
  lists the ids of the applications that contributed, joined by `, `. A request for it resolves to **all**
  its producing applications (`Resolved.producers`); `value` is not defined for it, and nothing reads it
  (ch. 8.5). `curve` is the value of a `curve` quantity (gh-1424): `{"x": [...], "y": [...], "x_quantity": "<slug>", "x_unit": "<unit>"}`,
  `x` strictly rising, `y` in the result's `unit`, `x_quantity` the canon quantity the curve runs over (the
  quantity's `abscissa:`, a scalar of the canon: the crow mix, the mass, the spanwise station) and `x_unit` its unit. A curve may be
  empty (a glide angle that does not exist). The field is `null` on every other result, as `value`, `surfaces` and `interval`
  are where they are empty. An `ok` result carries exactly one of `value`,
  `interval`, `surfaces` and `curve`, enforced by the model. A curve under more than one method world is `error`
  with category `not_implemented`, code `uncertain_curve`: a pointwise min/max over worlds is not built until a
  formula needs it. A curve has one producing application (the importer refuses a second, A7), so there is no
  union of curves to define. Both interfaces of ch. 8.4 (`compute`, `CachedKernel`) run the same engine and return the curve alike; there is no
  separate step interface in the kernel, and the app's Expert View passes `QuantityResult` through unchanged. The other non-scalar types (`curve_pair`, `polar`,
  `airplane`, ...) are still refused as `non_scalar_result`. One rule, one place: `CanonGraph.resolve`. Numbers are **strict and finite**: `value`, the interval bounds and world
  values accept an `int` or `float`, never a `bool` or a numeric string, and never NaN or ±inf. The same holds inside every free JSON field
  (`detail` of errors and warnings, `solver_settings`): a non-finite number anywhere in the tree is
  rejected — one shared recursive check in `errors.py` — because JSON would silently turn it into `null`
  (ADR 0020).
- `ok` requires `tool` and `application` (Q3: every value leads back to its application and tool). A **requested** quantity whose `type` is not `scalar`, `per_control_surface` or `curve` (`polar-stall`,
  `airplane-landing`, a `curve_pair`) is therefore, per quantity, `error` with category `not_implemented`, code
  `non_scalar_result`, decided at request time before anything is computed; the rest of the request is
  computed. Such quantities are requestable by the canon, only the v1
  result type cannot carry them (a `curve` it can, since gh-1424). **Internal node values are not constrained by this:** the engine passes
  polars, configured geometry and curves between nodes as the structured types of ch. 8.12; only what
  enters a `QuantityResult` is a float, a per-surface map or a curve.
- `reason` codes are a closed enum of their own, separate from error codes; `ok` has neither `reason` nor
  `error`, `error` has `error` and no `reason`, the other two have `reason` and no `error`.
- `tool` and `application`
- `validated`: `false` — no value is validated against flight data (canon A11: "not validated")
- `warnings[]` and `error`
- `from_cache`: whether the value was served from the cache (ch. 8.4)
- `timing` (gh-1330): the measured run time of the quantity and of the chain before it, in seconds — a
  measured property of the result, not a mechanism (ADR 0019). Three `TimeBounds {lower, upper}`
  (finite, `≥ 0`, `lower ≤ upper`):
  - `own_s`: the node that produces the quantity. A node run once has equal bounds. A node with method
    worlds runs once per world assignment (ch. 8.13); its runs lie in one layer and run concurrently, so
    `lower` is the longest single run and `upper` the sum of its runs.
  - `before_s`: the upstream nodes only — every distinct ancestor of the producing node in the subtree.
    The engine runs the nodes of a layer concurrently (ch. 8.10), so the chain has two readings:
    `upper` = the **sum** of the ancestors' own upper bounds, each counted once even when two branches
    share it — the cost of the chain; `lower` = the **longest path** through the ancestors by their own
    lower bounds, ending at a direct predecessor — the earliest the quantity could start under unlimited
    concurrency. A quantity whose producer reads nothing has `0` for both.
  - `total_s` = `before_s` + `own_s`, bound by bound (validated).

  Present for `ok` and `error` (an error reports the time spent until it failed); `None` for
  `not_applicable` and `skipped` (the formula did not run, the model rejects a timing there), for a
  quantity the graph rejected before anything ran, and for one whose subtree still had an open run when the
  time budget expired (ch. 8.10) — a timeout never crashes the timing, it has none. A value served from the
  cache reports the own time **measured when it was computed** (the cache `Entry` keeps it as `own_s`),
  marked by `from_cache`, never the near-zero time of the lookup.

No internal paths or mechanisms in any field (ADR 0019).

### 8.4 Provenance, cache key and the two interfaces

`Provenance`:
- the **build digest** (below), which identifies the exact code and canon model file (Q3); there is no
  hand-bumped version (the repository is not an installed package)
- the canon model hash (the canon state; the commit that shipped it is found with
  `git log -S <content_hash> -- aero_kernel/canon/canon_model.json`); `None` only when the shipped model
  could not be loaded (every quantity is then `internal`)
- tool versions (aerosandbox, NeuralFoil model, AVL): one non-empty version string per tool **the call actually
  used**; empty when only pure formulas ran. The tool of a node with method worlds is the tool of its **world**
  (`taxonomy.yaml` maps each world to a tool; `CanonModel.tool_of`), not the `tool` of the formula: the AVL world
  of `roll-rate` lists the AVL binary, the AeroBuildup world the optimiser's tools (#1221)
- solver settings (e.g. the NeuralFoil model size the adapters use: `xlarge` in v1, the author's default at the knee
  of speed versus accuracy, Sharpe 2024, PhD thesis ch. 7, Table 7.1; maintainer 2026-10-22. It is a named constant of the
  OPT adapter, recorded in `solver_settings` together with its alpha sweep (`opt_alpha_min_deg`, `opt_alpha_max_deg`,
  `opt_alpha_step_deg`, `opt_bracket_cl`), its speed bounds, iteration limit and active-bound fraction: every constant that shapes a result; a caller-selectable accuracy level comes only when a caller needs it. The
  airfoil scoring, #821, uses `xxxlarge` on purpose: it is precomputed)
- `defaults_used`: every canon default the call took, as `{slug, value, unit, source}` (ch. 8.11)

**Cache key** = SHA-256 over the canonical JSON of:
- the application id and the world assignment
- the **direct input values** of the node: the values bound to its parameters, i.e. the outputs of its
  predecessors or the caller's input values. A node's key thus changes exactly when something in its
  subtree changes value (A1), without tracking leaf inputs.
- the **build digest**: one hash over the `.py` files of the installed `aero_kernel` package except
  `tests/`, `tools/` and `importer/`, plus `canon_model.json`; computed once, with the `Build`. Any code or canon change invalidates every entry. That wastes hits after an
  upgrade but can never serve a stale value; no hand-maintained implementation version exists that could be
  forgotten.
- the tool versions (aerosandbox, NeuralFoil model, AVL) and the solver settings of the tool of the node's
  world (`Solvers.tool_versions_of` / `settings_of` of `CanonModel.tool_of(formula, world)`). The settings are
  module constants, so a change of one is a code change and the build digest already expires every entry;
  they are in the key as a guard, and as the record of what the result was computed with. Per-world expiry
  happens only when a tool or its binary changes version: a new AVL binary expires the AVL world and leaves
  the AeroBuildup world cached.
- the call's whole **`rule_overrides`** map (maintainer 2026-10-29, #1332, option A). Formulas and adapters
  read rule thresholds through `ctx.solvers.rules` (`flap-model-validity`, `avl-roll-rate-validity`,
  `hinge-line-continuity`; ch. 8.11 "Validation rules"); they are not bound
  parameters. The canon values are in `canon_model.json`, so the build digest covers them; the caller's
  overrides are here. The whole map, not only the thresholds a node reads (those are known only after it
  ran): an override expires more nodes than it changes, never a stale value.

Every datum a node reads — components and propeller tables included — is part of its direct input values,
with one exception: the rule thresholds, which the overrides map in the key covers. Nothing else enters
the key (ch. 8.11, D14). There are no request-level solver settings in v1 (no accuracy knob, S10:
  A3 asks for one declared level per quantity, not per request, and the NeuralFoil size names are an
  implementation detail, ADR 0019); one that is added later goes into `ComputeRequest`, the key and the
  provenance together.

**Canonicalisation:** sorted keys; floats as their exact shortest round-trip representation (`repr`),
`-0.0` as `0.0`. Numbers are **not** rounded: rounding would let two different inputs share a key. A
polar or an airplane input enters the key as its JSON dump (`model_dump(mode="json")`). Validation rejects
NaN and infinity in everything the kernel reads, but not in the geometry's unread fields
(`validate.UNREAD_FIELDS`, e.g. spar details); there the key spells a non-finite number out as
`{"non_finite": "nan"}`, so it neither fails nor equals `null`.

**What is stored:** the node's outputs (all output parameters of the application in that world that the
canon exposes as a quantity) and its own warnings, **including its pre- and postcondition warnings** and
the `default_target_used` warnings of the defaults it took. A hit returns them unchanged; both depend
only on the direct input values (which are part of the key) and on the outputs computed from them, so they
need not run again. Also stored: the **rule thresholds the node read** (`Entry.rules_used`), so a hit declares
them again in `provenance.rules_used` (maintainer 2026-10-29, #1332, option A). A read is credited to its node
through a context variable set around each node's run (`rules.node_rule_reads`): every node runs in its own
task and `asyncio.to_thread` copies the context, so this holds although the adapters share one `Rules`. The
settings read for the key are read without recording (`rules.unrecorded_rule_reads`); the run or the entry
declares them. Errors, `skipped` and `not_applicable` are never stored; a `timeout`, a `not_converged` or a
cancelled run is recomputed next time. Only an `ok` run is written, with the own time measured up to the
write; the miss reports that same time, so a later hit reports what the miss did.

**What is not stored, and why** (declared, ADR 0020; `engine._CACHED_TYPES`, a `DEBUG` line per node, tested):
- an output the canon does not expose (`produce: null`, e.g. the polar of the `stall-speed` takeoff and
  landing applications): no quantity carries it, so nothing can read it; the node is cached without it.
- a node with an **airplane** output (`airplane-configuration`): a parsed geometry holds metres in the
  format's millimetre fields and by design does not parse again (`geometry.py`), so it cannot come back from
  JSON unchanged. The node is cheap (a device setting) and runs again; the nodes that read its configured
  airplane are cached, keyed by its dump.
- a node with an output of a type v1 does not carry (curve pair): the engine
  discards such values (ch. 8.3). Cached types: scalar, polar, per control surface and curve (stored as `x` and `y`; a stall curve's extra fields are not a result and are not stored; the abscissa comes from the canon on every hit).

**On a hit**, the engine still takes the node's defaults (logged, in `defaults_used`), records the tool
versions and settings of the node's world in the provenance (they are equal: they are in the key) and
replays the stored thresholds. `from_cache` is set on a requested quantity only if **every** world run of
its own producing node was a hit; a quantity computed from a cached upstream node is not `from_cache`.
`timing` uses the stored own times of the hit nodes for the chain bounds (ch. 8.3).

**No object is shared between calls.** `frozen=True` stops attribute assignment, not in-place mutation of
a `dict` field (`Interval.worlds`, `detail`) or of an array inside a structured value; that is a Pydantic
limit, accepted rather than worked around with custom immutable types. The guarantee is structural
instead: the cache keeps entries in a **serialised form** (canonical JSON / bytes) and every hit
deserialises a fresh object, and every `compute()` builds a fresh `ComputeResult`. A caller who mutates
its result can corrupt only its own copy. Kernel code never mutates a model after construction; results
need not be hashable.

**Two interfaces, one engine.**

- **The `Build`** — a frozen value of the validated canon model, its `CanonGraph` (built once; a
  `GraphModelError` is a load failure), the build digest and the registry with its
  traceability report — is **the kernel's own responsibility** (maintainer, 2026-10-17): `canon_model.json`
  is a package artefact, not caller data, so D14 (external data is pushed) does not apply to it. The kernel
  loads its shipped Build **itself, once, lazily on first use**, memoised in `build.py` — never at import.
  This one memo is an immutable package artefact, not call state, so the stateless rule holds. A missing or
  broken shipped model is **our** defect: every requested quantity is `internal`, escalate. The memo stores
  only a successful load, so a failed load is retried on every call — **deliberately**: after the file is
  fixed the kernel recovers without a restart. Each failing call logs one `ERROR` (with `exc_info`). Prevention lives in CI, not at runtime: the packaged model loads and
  matches the canon (`importer --check`), and a packaging test checks that the file ships. Internally the
  engine keeps an explicit seam, `evaluate(build, aircraft, request)`, which tests use with small test
  canons; it is not exported. A second canon (K31) will be a second namespace of the same shipped model —
  still ours, never passed in by the caller.
- **`compute(aircraft, request)`, stateless.** A pure function. It keeps nothing between calls: no
  cache and no deduplication. Two calls with the same input compute twice.
- **`CachedKernel`, stateful facade** (built, #1332; `api.py`, exported beside `compute`). An object that
  owns one `DedupedCache` — a `MemoryCache(max_entries)` and the in-flight deduplication — and, for its
  lifetime, one `SolverRuntime` (built, #1336; `CachedKernel._runtime_for_call`, `api.py`): the worker
  processes with their model-function caches and the concurrency limit (ch. 8.10), created on the first
  compute and closed by `aclose()` / `async with`; a closed facade refuses work (`RuntimeError`).
  - Its `compute()` has the same signature and the same result type.
  - It delegates to the same engine and passes in its cache (`evaluate(..., cache=)`); the engine claims a
    node's key after rows 1-7 of the status order and the binding of the inputs, before the preconditions
    run, and releases it with the entry to store, or with nothing, when the run is over.
  - **In-flight deduplication:** a claim of a key whose run is in flight waits for it
    (`asyncio.shield`, so a cancelled waiter never cancels the run). If the run is stored, each waiter gets
    the stored entry (a fresh object, `from_cache` true). If it is not (error, non-`ok`, timeout, cancellation),
    the failure is **not shared**: each waiter recomputes the node itself, concurrently, and stores what it
    computes. A failure is never cached, and sharing it would hand one call's error wording to another.
  - One facade serves **one event loop** at a time: its futures belong to the loop that created them. A
    claim from a second loop while a run of the same key is in flight raises `RuntimeError` (a caller
    defect). The app therefore runs its facade on one dedicated kernel loop (`canon_service._KernelLoop`).
- **Why node level.** Caching happens **per graph node**, not per whole request. That way, a change to one
  input expires only its subtree (A1). The facade therefore injects the cache into the engine instead of
  wrapping the whole call. Seen from outside it is still a facade: a separate object, put in front of the
  same computation, with no influence on the values.

**Per call on the facade:** `await kernel.compute(aircraft, request)` — one mode: read, write, in-flight
deduplication. There is no `refresh`: every reason to recompute (tool versions, build digest) is already in
the key, and errors are never stored. A forced recomputation is the stateless `compute()`.

Cache settings (the size, and the runtime's `max_models_per_worker`, `max_workers`, `max_concurrency`) are
passed when the facade is created, never read from the environment. The app's
size is `canon_service.KERNEL_CACHE_ENTRIES = 4096`: about 1 KB per scalar node and about 14 KB per node that
also returns its stall polar (161 angles of attack × 4 coefficients), so at most about 56 MB, a few MB in
practice. Each `QuantityResult` reports `from_cache`, which is always `false` from the stateless interface.

**One in-memory cache, no scopes, no persistence** (maintainer, 2026-10-17: S2 = b, D13). `MemoryCache` is
one LRU over all entries (`max_entries`). There are no cache scopes, no per-scope limits, no `drop_scope`,
no pluggable store and no disk cache: correctness never depended on them (keys are content hashes), and no
caller needs them before the register epic. All of it is restorable from `2dc55f19`. `MemoryCache.get`
and `put` are plain synchronous methods (no awaits, no I/O); the in-flight deduplication lives in
`CachedKernel`, with `asyncio` futures keyed by the cache key.
- **The model functions are no second value cache** (#1336). Each pool worker keeps, in its own process,
  a bounded LRU of AeroBuildup model functions (`solvers/aero_model.py`, ch. 8.8, 8.10). A function is a
  mechanism, not a value: it holds no result, only the symbolic AeroBuildup of one converted airplane,
  and a problem solved through a reused function gives bit for bit the numbers of one solved through a
  function built for it (aero test `test_aero_model_real.py`, BRYAN and JAGUAR: stall, best glide,
  minimum sink, roll). Its key (`aero_model.model_key`) is SHA-256 over the canonical JSON of what the
  converted airplane and its model are made of: the geometry the worker converts (its flaps included,
  non-finite unread fields spelled out as in the node key), the aileron command `to_asb_airplane` builds
  in, the NeuralFoil model size and the AeroSandbox and NeuralFoil versions. The operating point and the
  air are the function's inputs, not its key. The worker's code and canon are fixed for its life, so the
  build digest is not in it. It is never persisted and never shipped between processes.
- **An entry keeps its measured run time** (`Entry.own_s`, seconds, gh-1330): a hit reports the time
  measured when the value was computed (ch. 8.3 `timing`), with `from_cache`. `None` means the writer
  measured none; the entry is valid either way.
- **Entries are lossless; keys are canonical.** The canonicalisation above (`-0.0` → `0.0`, sorted keys)
  builds **keys** only. A stored value round-trips exactly, `-0.0` included, so a hit is bit-identical to a
  recomputation (Q7). The cache knows only JSON values; converting structured outputs (polar, airplane,
  curves) to JSON and back by the quantity's `type` is the engine's. Every hit
  deserialises a fresh object (no object is shared between calls).

### 8.5 Applications and preconditions

An **application** is a formula plus the bindings of its inputs, a condition and the name of the output
quantity.

- Every input parameter of the formula is bound either to a **quantity** or to a **constant with source**
  (ADR 0028). Every output parameter is bound to a quantity, or explicitly to `null` in `produce`: the
  implementation still returns it (ch. 8.12), the application does not expose it. Example: `stall-speed`
  returns its α sweep as `polar`; only the clean application produces `polar-stall`, the take-off,
  landing and inverted applications write `polar: null`. A forgotten output is an import finding, an
  unexposed one is a declaration.
- **One producer per quantity, with one keyed exception** (canon README, maintainer 2026-10-19, #1174): a
  quantity of type `per_control_surface` (`hinge-moment`) may be produced by several applications of **one**
  formula — one tool, one unit — and is the union of the applicable applications' entries; two formulas
  never produce it (ADR 0022). Such a quantity is bound by no application, so no value edge ever has to
  choose a producer: `graph._index_producers` admits the same exception, and a read of a quantity with
  several producers is a `GraphModelError`. A request resolves it to **all** its producers
  (`Resolved.producers`, one subtree over their closures, #1399). **The union** (`engine._surfaces_result`):
  the entries of the applications that are `ok` are merged per surface key, each under its application id;
  an application that is `not_applicable` adds nothing; a failed application makes the quantity an `error`
  (the first by the row of the status order, then by application id) and a `skipped` one makes it `skipped`,
  because a union that silently lacked a role would be narrower than the caller asked for; when no
  application applies the quantity is `not_applicable` (`condition_not_met`). The own time of the producers
  is counted as that of one node (the longest for the lower bound, the sum for the upper one). The node
  cache stores a per-surface output as a JSON object, like any output. **Duplicate surface keys** are
  refused by the AVL mesh before any run: `invalid_input` / `duplicate_surface_key` (ch. 8.1), the key being
  `<wing>.<device>[_left|_right]` with the device name derived like the geometry format derives it (name,
  else label, else role). **An application names its role to the formula by a constant** (`role`: 1 aileron,
  2 elevator, 3 rudder, 4 flap), because a formula never sees its application.
- An application has at most two kinds of condition; without either it exists always:
  - `when`: one term of the closed vocabulary over facts of the aircraft geometry (`has_vertical_tail`,
    `has_aileron`, …). The canon `README.md` defines the vocabulary; each term is implemented once in
    `graph.py`. Terms over control devices go by the **role** a surface acts in, not by its name (maintainer:
    "a flap is every surface that acts like a flap"): `has_aileron` holds for a surface acting as aileron,
    flaperon or elevon; the butterfly condition needs a **pure flap** (role `flap`) **and** an aileron-acting
    surface (role `aileron` or `elevon`) — flaperons never count toward it (maintainer, 2026-10-17, D10). Without ailerons the roll quantities are `not_applicable`, code `condition_not_met`.
    **Evaluation** (`graph.facts_from_geometry`), from `trailing_edge_device.role` only (never
    `control_surface`, never a name); a device is one `(wing key, x_sec index)`:
    - `has_aileron`: some device has role `aileron`, `flaperon` or `elevon`; `has_no_aileron` is its
      complement (the vocabulary has no negation; user: `turn-sideslip`, #1275).
    - `has_separate_flap_and_aileron`: some device has role `flap` and some device has role `aileron` or
      `elevon`. Flaperons are ignored for it; a mixed set (flaps, ailerons and flaperons) is not admissible
      input: validation refuses it with `flaperon_with_flap_or_aileron` (a flaperon is the mix of flap and
      aileron, flaperons XOR ailerons + flaps; D10, maintainer 2026-11-21, #1439).
    - `has_elevator`: some device has role `elevator`, `elevon`, `ruddervator` or `stabilator`;
      `has_flap`: role `flap` or `flaperon`; `has_rudder`: role `rudder` or `ruddervator` (the rudder role
      set is shared). A `stabilator` (all-moving tail) acts as an elevator and counts for `has_elevator`
      only, which the hinge moments and, since gh-1619, `elevator-trim` and `elevator-reserve` read (decision: da3Dalus agent 2026-12-24, gh-1561, scope
      delegated by the maintainer; before, it counted for none of them).
    - **Surface terms** (maintainer, 2026-10-17, D9 = C) read each wing's required **`surface_type`** —
      never a geometric inference (the provisional planform rule is dropped); the geometry-format change
      gets its own ticket. The type follows the **function**, not the position:
      - `main_wing` — exactly one (biplanes are out of v1; a second `main_wing` is `main_wing_count`);
        `S_ref`, `b_ref`, `c_MAC` come from it alone, chosen by type and never by list position, and are
        AeroSandbox's own values of that wing (maintainer 2026-10-25, superseding the own integration of
        2026-10-22): `Wing.area(type="planform", include_centerline_distance=True)`,
        `Wing.span(type="yz", include_centerline_distance=True)` and `Wing.mean_aerodynamic_chord()`; area and
        span both include the centreline gap, and the flags are set in code, never left to ASB's defaults
        (#1262). The GEO adapter (`solvers/geometry.py`) measures them on the wing the one conversion
        `to_asb_airplane` builds; its tool versions are AeroSandbox's;
      - `horizontal_tail`;
      - `vertical_tail` — also tip fins and centre fins that carry a rudder or serve directional stability;
      - `v_tail` — counts as **both** a horizontal and a vertical tail;
      - `canard`;
      - `tandem_wing` — `S_ref` still from the main wing only (the tandem rule is a later domain question);
      - `winglet` — only when modelled as a separate wing (winglet sections of the main wing stay part of it).
    - `has_horizontal_tail`: some wing has `surface_type` `horizontal_tail` or `v_tail` (computed since
      `horizontal-tail-volume`, #1273).
    - A vocabulary term whose fact is not computed yet (`PENDING_WHEN_TERMS`; none today) makes its
      applications a declared `not_implemented`, never a `KeyError`.
    - `has_vertical_tail`: some wing has `surface_type` `vertical_tail` or `v_tail`.
    - **Ontology rule** (maintainer, 2026-10-17): terms that describe the aircraft's ontology — the surface
      types and the facts derived from them — are defined complete whether or not a canon entry uses them
      yet; ADR 0021 applies to mechanisms, not to the domain vocabulary.
    - **Layout check of `neutral-point`** (#1203, #1206): decided from `surface_type`, never from the planform, in
      every world, before a solver is started. Supported: exactly one `main_wing` with exactly one `horizontal_tail`
      or `v_tail` (tailed; worlds textbook, Pappas, AVL), or with none of them (tailless, #1206; worlds textbook
      and AVL, chosen by `has_horizontal_tail`, ADR 0031; the AeroBuildup world of #1206 was dropped by ADR 0032,
      #1559), plus any `vertical_tail` and `winglet` in both.
      Canard and tandem layouts, and more than one pitch surface, are `unsupported_configuration` /
      `unsupported_layout` (open: #1207). A tail-shaped surface typed `main_wing` is the main wing: the type decides.
    - **V-tail as the horizontal tail** (maintainer decision 2026-10-27, #1208): in the textbook and Pappas
      worlds the GEO adapter returns a `v_tail` surface with the effective area `S_h,eff = sum S_i cos^2(nu_i)`
      (per panel, `nu_i` from the section positions, `S_i` ASB's true panel area, the root carried to the centreline by an extension panel at the root angle, 2026-10-28), the aspect ratio of the true
      panels (`(sum b_i)^2 / sum S_i`) and ASB's MAC and aerodynamic centre; `horizontal-tail-volume` uses the
      same area and `vertical-tail-volume` the complement `sum S_i sin^2(nu_i)`. AVL takes the real geometry.
  - `given`: a list of input quantities (`role: input` or `target`, without an entry in `defaults.yaml`). The application exists
    only if every one of them is supplied in `AircraftInput.values`. A target the designer did not set is
    not a missing input but no requirement (ch. 8.11).
  Unmet, the application's outputs are `not_applicable` with `reason.code` `condition_not_met` (`when`) or
  `not_given` (`given`). Both kinds are declared in the entry; the importer never infers a condition.
- **A named condition is a quantity, never a mechanism** (A2, ch. 8.13). A configured aircraft
  (`airplane-landing`) or a speed (`approach-speed`) is its own quantity, produced by its own
  application. There is no per-application override of an input, no operating-point and no configuration
  field.
- **An embedded relation is not an edge** (`embeds:`, a list of formula slugs). Where a formula's
  canonical form evaluates another canon formula's relation *inside* itself, over its own variables, it
  reads that relation's inputs, not its output quantity. Example: the climb, turn, level-speed, dive and
  mass-envelope problems carry `V` and `n_prop` as decision variables with `T(V, n_prop)` and the torque
  balance as constraints, and `static-thrust-to-weight` evaluates `T(V = 0)`; all of them embed the
  propulsion relations (`motor-propeller-equilibrium`, `advance-ratio-from-speed`, `propeller-table-lookup`,
  `thrust-at-airspeed-from-coefficient`) and bind motor, battery and propeller inputs directly. A solver
  tool (AeroBuildup inside `stall-speed`) is named by `tool:`, not by `embeds:`. An embedded formula may
  itself be an optimisation: `mass-envelope` solves the stall-speed, max-level-speed and
  best-rate-of-climb problems at each mass of its own sweep.
  - **What is listed:** every formula the canonical form names **directly**, as `<slug>` or, for a formula
    with several applications, `<slug>.<application-id>` per application whose checks apply
    (`stall-speed.clean`, `stall-speed.landing`); a bare slug of a multi-application formula is an import
    finding. Embedding is transitive; the importer computes the closure (embedding `max-level-speed`
    brings in its propulsion relations), so a relation the form also names directly is listed again, and
    nothing else needs to be repeated. **An item embeds that application as written** — its bindings
    (quantities and `{const, source}`, e.g. `stall-speed.landing`: `airplane: airplane-landing`, `n_load: 1`)
    and its checks; a bare slug means the formula's single (default) application. One meaning of
    "application" everywhere, nothing bound twice.
  - **Variables** (`variables:`, a list of quantity slugs on the embedder): the quantities the embedder
    solves for or sweeps itself **and that the closure reads as quantities** (`mass-envelope`:
    `variables: [aircraft-mass, flight-speed]` — mass swept, speed solved). Internal decision variables
    are not listed: α, which is no quantity of the closure, and `propeller-speed`, which the closure
    produces. Inside the closure a listed quantity is **always** the
    embedder's variable, even if the embedder also reads that quantity as an input for another purpose
    (`m_current: aircraft-mass`, the current mass on the sweep). Nothing is implied: a quantity is a
    variable only if listed.
  - **Not embedding — a varied configuration.** A form that re-solves another formula's problem under a
    configuration it varies itself (`butterfly-approach`: the stall problem in crow configuration, swept
    over the mix `s`) cannot embed the fixed application. It states the same guard as its **own**
    postcondition on its output (`optimum_at_first_cl_peak` on every point of the curve, K32); the check
    function is shared with `stall-speed`'s (one implementation per check, as per formula; module
    `CLAUDE.md`). No embed with a varied
    configuration exists in the format.
  - **Inputs:** every quantity an embedded application binds is a `variables:` entry (then the embedder's
    variable takes its place), produced inside the closure (`propeller-speed`, `thrust-coefficient`), or an
    input of the embedder — that input is the value edge through which it arrives (`airplane_ldg:
    airplane-landing`). Constants come with the application and are never re-bound.
  - **Importer checks:** every slug and application id exists; the closure is acyclic; the input rule
    above; every `variables:` entry is read somewhere in the closure; no formula in the closure has
    `uncertainty: interval` (worlds are per node, ch. 8.13; an uncertain embedded relation needs a decision
    first).
  - **Engine** (built with the first embedder, like `@relation`): an embedded formula is no node — no cache entry and no preconditions of its own (its inputs
    are the embedder's variables or inputs; the embedder's preconditions apply). **Its postconditions do
    run**, on every embedded evaluation — they guard what the relation returns (e.g. `stall-speed`'s
    `optimum_at_first_cl_peak` at each mass of the sweep, K32): the unscoped ones always, a scoped one when
    its application is listed. A violation is the embedder's: `on_violation: error` makes it
    `postcondition_violated` with `detail.embedded` = `<slug>.<application-id>`, `detail.postcondition` = the
    id and the variable values of the failing evaluation; `warning` becomes the embedder's `warning` warning
    with the same detail. The embedder node is cached as a whole; the build digest covers the shared code
    (ch. 8.4). Approval of the embedder follows approval of its closure. Evaluating one embedded
    formula several times at different variable values (`spar-break-load-factor`: `spanwise-loads` at
    `n = +1` and `n = −1`) is specified with this embed engine.
- **Optional parameters** (`optional:`, a list of parameter names). For an **input** parameter the formula
  receives `None` when the bound quantity has neither a value nor a default, **or when its producer, a
  catalogue read, returned it absent** (below), and selects its route by data. Unlike `given`, the
  application exists either way. The entry states, per route, which of three outcomes holds:
  - **a declared method limitation** → a `notice` warning naming the route (ADR 0020). Example: `r_m`
    of `motor-propeller-equilibrium`, route A without it (Q-PT-6, `powertrain_route_power_limit`).
  - **the canon's own definition for that data** → no warning. Example: `flap_deflection` of
    `airplane-configuration` on an aircraft without flaps: there is no configuration, the aircraft is
    unchanged (stall-speed, 2026-10-02); this is not a substitute.
  - **the value is needed after all** → the formula raises `FormulaError(invalid_input, missing_input,
    parameter=<name>)`; the **engine** fills `input_path = values.<slug>` from the application's binding, so
    the formula never sees a slug (ch. 8.12). Example: `flap_deflection` absent on an aircraft that has
    flaps.
  Every absent optional parameter is logged at `INFO` with the route (ch. 8.14).
- **Absent outputs of a catalogue read** (maintainer 2026-12-25, gh-1575). A world-free catalogue read
  (tool `KAT`, no `uncertainty`; the importer refuses any other formula) may list **output** parameters in
  `optional:`. For such an output it returns the typed outcome `Absent(datum=…)` when the caller left the
  field out of the pushed components: not zero, not an error, never estimated; `datum` is where the value
  would be, `components.<part>.<field>`. The outcome belongs to the one output, not to the node: the read
  is `ok` and its other outputs carry their values. The engine turns it into
  - **requested directly** → the quantity is `not_applicable`, reason `not_given`, the message naming the
    datum (no new status, no warnings);
  - **read by a formula that lists the parameter in `optional:`** → `None`, as for an absent supplied
    input; the formula chooses its route by the data present (Q-PT-6). A default it may take for that
    value is offered through `ctx.default` (ch. 8.11, 8.12), never bound by the engine, so that a default
    is claimed only by the route that uses it;
  - **read by any other formula** → `missing_input` (row 5 of ch. 8.13), `input_path` = the datum,
    `detail.data` listing the data.
  A failure the formula then raises for such a parameter (`parameter=<name>`) also gets the datum as its
  `input_path`. Routes chosen this way are neither method worlds (ADR 0027) nor `worlds_by_fact`
  (ADR 0031): they are exclusive by data, not an uncertainty interval, and the result names the route in
  its notice. Not introduced: a new status, facts drawn from components, estimation of missing data. The
  cache stores the outcome as `{"absent": <datum>}`.
- An entry without `applications:` has exactly one application: every parameter bound to its default
  quantity from `inputs:` / `outputs:`, condition "always".
- **Keys are always parameter names** (snake_case), in the canon fields, in `x` and in the return value of
  an implementation (ch. 8.12). Quantity slugs (kebab-case) appear only as binding targets.

A **precondition** is an executable check per application, scoped by its optional `applications: [<id>, …]`
in the canon entry (absent = every application of the formula; e.g. `alpha_range_past_inverted_stall`
of `stall-speed` only for `inverted`). The engine runs it only for the listed applications; for the
others it is neither run nor reported as unchecked. It is registered with `@precondition(slug, id)`
(ch. 8.12) and run before the implementation, so its `parameter` must be an **input** parameter.

A **postcondition** (`postconditions:`, same shape `{id, parameter, on_violation, applications}`) checks
what a computed value claims — that `cl_max` really is the C_L,max at the stall Reynolds number, that the
sweep bracketed the inverted stall. It runs **after** the implementation, on the inputs and all its
outputs (also the ones an application does not expose), registered with `@postcondition(slug, id)`. Its
`parameter` must be an **output** parameter. The importer rejects an output parameter in
`preconditions:` and an input parameter in `postconditions:`.

Both kinds return one of three states:
- 🟢 held
- 🔴 violated: a `warning` warning or an error, as `on_violation` in the canon entry says (ch. 8.1)
- ⚪ unchecked, including "no check registered yet": a `notice` warning

### 8.6 Consistency rules (checked by the importer)

- One producer per quantity; a second path only as a probe (A7). Exception: a `per_control_surface`
  quantity may have several producers, all applications of the same formula — the finding names the reason,
  one tool and one unit; and a `per_control_surface` quantity is bound by no application (one finding, which
  covers `given`, `variables` and embedded inputs).
- Unique symbols and slugs (A8).
- Targets only as `role: target` (A9, as its text says): every `role: target` quantity has a `target` kebab
  segment in its slug (anywhere: `stall-speed-target`, `roll-rate-target-approach`), except the one A9 names
  (`limit-load-factor`); no input or target slug contains `requirement`, `goal` or `req`; and an input or
  target quantity is produced by no formula. The reverse — a `target` segment implies role `target` — is
  not a rule: outputs computed at a target (`range-at-cruise-target`) are named after it.
- Units consistent across bindings (A4); dimensional check of law entries (later, report-only).
- **One home per rule.** The importer is the authority for model validity: every **structural** rule
  (front-matter fields, vocabularies, references, the rules above) lives in the importer, which ports them
  from `scripts/check_canon.py` (it may not import `scripts/`). Porting and deleting happen in **one**
  change (S13): the importer unit adds `importer --check` and its CI step and deletes the structural rules
  from `check_canon.py` in the same change; there is never a second copy, so no differential test exists.
  `check_canon.py` keeps only the **prose/authoring checks** the importer never does, because it never
  reads prose — the "Produces / from" and "Used by" lines and the README examples — as the canon
  document's own authoring check.
- Every reference (inputs, bindings, worlds) resolves to a quantity in the model.

- Separate namespaces: the calculation canon now, the sizing canon (K31) later (ch. 8.9).

At load time the kernel additionally checks that every registered implementation and precondition has its
slug and id in the model.

Violations are **canon findings**, not runtime errors: the importer reports them, writes no model, and the
canon document is corrected.

### 8.7 Cost class

Each formula has a cost class: `instant`, `seconds` or `minutes`, carried in the canon model.

**Where it comes from (interim, O14 question 3 open).** The importer takes the canon field `cost:` where it
is set (#1181), otherwise derives it from the tool: APP, ATM, GEO, KAT, APC → `instant`; AB, AVL, OPT →
`seconds`. `minutes` is never derived, only declared. Should O14 assign the class to the app instead, the
field leaves the canon and the kernel only reports it. An embedder whose closure runs a slower tool than
its own (`spar-break-load-factor`: `tool: APP`, embeds AVL) is settled by O14 or a declared `cost:`, not
by a derivation rule here.

**Long runs are opt-in per request.** `ComputeRequest.include_long_runs` (default `false`) switches on
formulas of cost class `minutes`. The caller decides beforehand; the kernel neither asks back nor defers.
- Flag off: a requested `minutes` quantity is returned with `status: skipped`, no value, and
  `reason.code = long_run_not_included`. Quantities depending on it are `skipped` with
  `reason.code = depends_on_skipped`. Everything else in the request is computed normally.
- Flag on: the quantity is computed like any other; the time budget of the request applies.
- **Documentation:** every `minutes` quantity is marked as long-running in the generated Python API reference (docstrings and the JSON Schema of the Pydantic types) and
  in `IMPORT_REPORT.md` (Appendix A, column "cost class"), so a caller knows before calling.
- `skipped` is not an error: nothing failed, the caller chose not to include it.

When the app turns the flag on (K28: on explicit user request, on an immutable version snapshot) is the
caller's responsibility.

### 8.8 Tools and data sources

- Tools: APP (pure), ATM, GEO, AB, AVL, OPT.
- **Solver adapters** (`solvers/`) are split between two tickets:
  - **#1174 builds the base**: `SolverAdapter(runtime)` declaring its `tool` and `requirements` (distribution →
    module), with `available() -> bool` (capability check → `tool_unavailable`, Q10) and
    `tool_versions() -> {distribution: version}` (what `Provenance.tool_versions` and the cache key take;
    it replaces a single `version()`); `runtime.SolverRuntime` owns the spawn-context worker processes
    (one single-process pool per worker slot, #1336, ch. 8.10)
    and the concurrency limit and offers `run_cpu(fn, *args)` and `run_process(files, commands, …)` (an
    async subprocess in its own process group and temp dir, killed and cleaned up on cancellation or
    timeout, Q17; the AVL adapter is its first user). The regime check is `solvers/regime.py`:
    `regime_by_surface(surfaces, v, speed_of_sound, kinematic_viscosity) -> list[KernelWarning]` (ADR 0028
    check, amended 2026-11-01, #1342, ch. 8.2; the atmosphere values come from
    the caller, the ISA is the ATM formula's: `air-density-isa` outputs `rho`, `mu` and `a`, the solver entries
    bind them, and the kinematic viscosity is `mu / rho` of the bound values, never recomputed from the altitude).
    `surfaces` are `SurfaceSections` per wing key (`asb_airplane.surface_sections`: the stored chords, the y-z
    spans of the segments and their devices, and AeroSandbox's `mean_aerodynamic_chord()`, the one producer of
    the MAC). The band edges are the parameters of the canon rule `reynolds-mach-regime` (`rules.yaml`,
    sourced from ADR 0028), read through the call's `Rules`, so they appear in `Provenance.rules_used` and
    can be overridden. Re is evaluated at every station and aggregated: per surface at the MAC (the area-weighted
    Reynolds number) — `reynolds_outside_band` (`warning`, Re_MAC < 3·10⁴), `reynolds_bubble_sensitive`
    (`notice`, 3·10⁴ ≤ Re_MAC < 7·10⁴), `reynolds_above_band` (`notice`, Re_MAC > 10⁶) — and per control
    device: `reynolds_outside_band_at_device` (`warning`) when a station of the device's span lies below 3·10⁴.
    Every Reynolds warning carries where and how much (`detail`: `wing`, `re_mac`, `c_mac_m`, `re_min` and
    `re_min_station`, `area_share_below_band`, `area_share_below_bubble`, `span_share_below_band`; the device
    warning also `device`, `device_re_min`, `device_re_min_station`, `device_span_share_below_band`). Mach once
    per evaluation: `mach_above_limit` (`notice`, 0.3 < M ≤ 0.6), `mach_beyond_validity` (`error`, M > 0.6).
    A worker function returns a `WorkerOutcome`
    (value plus diagnostics, logged by the parent at `DEBUG`) or a `WorkerFailure` the parent re-raises as
    `FormulaError`; a dead worker discards its own worker slot (the others and their model functions stay)
    and becomes `internal`. Tested with a stub solver.
  - **The parabolic polar fit (#1401).** `polar_fit_residual` (`notice`, every fit of `parabolic-polar-fit`; `detail`: `points`, `cl_min`, `cl_max`, `v_min_ms`, `v_max_ms`, `rms`, `max_abs`, `max_relative`), `polar_fit_nonphysical` (`error`: a fitted slope or `C_D0` at or below zero, or an Oswald factor above `max_oswald`; the fitted numbers are returned and declared, never replaced; `detail`: `reasons`, `cd0`, `k`, `e_osw`) and `small_glide_angle` (`warning`, `sink-rate` below the glide-ratio floor of the rule `small-glide-angle`; `detail`: `glide_ratio`, `glide_angle_deg`, `from_tan_for_sin`, `from_lift_equals_weight`, `floor`).
  - **`minimum_sink_stall_limited`** (`notice`, #1268): the OPT adapter adds it to a minimum-sink solution whose optimum is the stall boundary (the sink power still falling at the first C_L peak); the value is returned there, with the boundary alpha and C_L in `detail`.
  - **The lateral chain (#1277).** The static-margin probe and its warnings (`aerobuildup_no_downwash`, `static_margin_probe_disagrees`, `static_margin_probe_sign_disagrees`) are deleted (maintainer 2026-11-05, #1347; reasons in the canon's `STAND.md`). `avl_body_equivalent_round` (`notice`): the AVL adapter models each fuselage as a round BODY of the area-equivalent radius on a straight axis (AVL's body is round and axisymmetric); the bodies are named in `detail`. `spiral_halving_time_reported` (`notice`): the spiral is stable, so no doubling time exists and the reported time is the time to halve, with the sign marked negative.
  - **Spanwise loads (#1398).** `spanwise_loads_scope` (`notice`, on every result of `spanwise-loads`): the loads are those of the right half of the main wing from one AVL solution at `L = n m g`, aerodynamic load only (no inertial relief), pitch untrimmed, controls undeflected, normal force only. The three outputs are `curve` results over the spanwise station (gh-1424). The two tables of the AVL output must be complete (gh-1444): the strip-force table has as many rows as the `# Spanwise = N` of its surface header and the shear-moment table N + 2 (the root and every strip end); otherwise the solver fails with `the vortex lattice run did not complete`, never a shorter curve (ADR 0020). No Reynolds or Mach warning is raised for them: the entry's inputs carry neither the viscosity nor the speed of sound (open, maintainer).
  - **Tool validity warnings belong to the adapter**, like the regime: they hold for every formula that uses
    the tool, so no canon entry repeats them and they are no precondition. Each names its source. AVL:
    `|p·b/2V| > 0.10`, the documented range of the primer (`warning`). AeroBuildup with a deflected
    control surface: NeuralFoil's `analysis_confidence` at `α_eff` of the deflected strips as a value, and
    "δ range of the τ fit unknown" (`notice`). A reference point a specific entry cites (Sadraey's
    20–25°) is emitted by that formula via `ctx.warn`, `notice`, and stated in the entry text.
  - **The ATM tool is an adapter too** (`solvers/atmosphere.py`): `asb.Atmosphere(altitude=h,
    method="isa")`, the canonical model the maintainer fixed (O5, 2026-10-05; ASB first). There is no
    second, hand-written ISA in the kernel. Its `requirements` include aerosandbox, so a missing ASB is
    `tool_unavailable`; fast-tier tests stub the adapter, the hand-computed COESA check runs against the
    real adapter in the `aero` tier.
  - **#1175 adds the domain methods** (`opti.stall` with `stall-speed`; `avl.stability` …), each built
    on the base, alongside the first formula that needs it. AeroBuildup (tool `AB`) is run by the OPT
    adapter, which owns every AeroBuildup call (ADR 0022; `context._ADAPTER_CODE`): `aerobuildup-evaluation`
    is `opti.evaluate` (#1334), one numeric run at the caller's `(V, α)` through
    `solvers.aerobuildup.evaluate_forces`, next to `sweep_polar`, the alpha sweep of the published polars.
    The kernel reads no neutral point from AeroBuildup: the tailless `aerobuildup` world of #1206
    (`opti.neutral_point`, `solvers.aerobuildup.evaluate_neutral_point`) was deleted with ADR 0032 (#1559).
  - **The model function of the Opti problems** (#1336, `solvers/aero_model.py`). Building AeroBuildup
    symbolically costs more than solving through it (BRYAN, 8 m/s, sea level, NeuralFoil `xlarge`: 3.3 s to
    build, CHEKKER 3.9 s; the zero-lift angle through the built function 0.9–1.8 s, a stall-like
    minimum-speed problem 3.2 s, against about 6 s for build plus solve). So the IPOPT problems — `_solve`
    (stall, best glide, minimum sink), `steady_roll_worker` and `zero_lift_worker` (#1334) — call one CasADi `Function`
    `f(V, α, p, q, r, ρ, μ, a) → (L, D_profile, D_induced, C_L, C_l, C_n)` of the converted airplane
    (`aero_model.aero_model`), built once by `build_aero_model`: AeroBuildup run on an `OperatingPoint`
    whose speed, angle, body rates and atmosphere are `casadi.MX` symbols (the atmosphere a duck type
    whose temperature and pressure are derived as in `FixedAtmosphere`). The function comes from the
    worker's cache under the request's `model_key` (computed by the adapter, `OptiAdapter._model_key`),
    or is built for the call where none is installed (a worker function run in-process). A failure to
    build it is an error of the problem, as the inline build was; there is no fallback to another route
    (ADR 0020), and the inline symbolic build is gone (ADR 0021). The sweeps (`sweep_polar`, the published
    polars, and `sweep_lift`, the bracketing lift curves), the recording runs (`_confidence_run`), and the start runs of the roll (`_roll_start`)
    stay numeric AeroBuildup runs: they are no symbolic builds and their values must
    not move. The worker reports in its diagnostics whether the function was built (with the time) or
    reused; the parent logs it at `DEBUG`. `zero_lift_worker` (canon `zero-lift-angle`) solves
    `C_L(V, α) = 0` on α alone (start 0°, no bounds) and reads `C_Lα` as the CasADi Jacobian of the same
    `C_L` expression at the root, per degree of the model's α converted to per radian: an automatic
    derivative of the solved model, no finite-difference step. Its request carries the airplane's model key,
    the same as best glide's and minimum sink's, so it is routed to the worker that holds the function.
    Every IPOPT solve passes `max_iter` (`MAX_ITERATIONS`) and IPOPT's convergence tolerance
    (`IPOPT_TOLERANCE` = 1·10⁻⁸, IPOPT's own default) explicitly; both are solver settings of OPT.
  - **The kernel's drag (#1346, maintainer decision 2026-11-03, path B).** AeroBuildup's induced drag uses the
    Nita & Scholz Oswald factor `e_theo · k_e,D0`, `k_e,D0 = 0.83625` the mean of four full-scale classes
    (`inviscid.py:67-74, 81`); NeuralFoil's section polars, which AeroBuildup integrates, already contain the
    lift-dependent profile drag that factor stands for. Every drag the kernel takes from AeroBuildup is therefore
    **one function**, `solvers/aerobuildup.py:kernel_drag`: `D = D_profile + k_e,D0 · D_induced` (AeroBuildup's
    `D_profile` and `D_induced`, `aero_buildup.py:344-345`; numbers, arrays or CasADi expressions alike). Since the
    softmax of the components' `b² e` is homogeneous of degree 1 this is AeroBuildup with `k_e,D0 = 1`. Its
    users: `evaluate_forces` (`aerobuildup-evaluation`), `sweep_polar` (`C_D = D / (q·S_ref)`, the published
    polar of `stall-speed` and the sweep of `stall-break`), and the objectives of `best_glide_worker` (`D`, and
    `(L/D)max = n m g / D`) and `min_sink_worker` (`D·V`). The model function offers `D_profile` and
    `D_induced`, never AeroBuildup's total `D` or `C_D`, so no reader can take a second drag (ADR 0022); the
    bracketing sweeps read lift only (`sweep_lift`). AeroSandbox is not patched. `k_e,D0` is the parameter
    `k_e_d0` of the canon rule `aerobuildup-induced-drag` (sourced, adopted, overridable): the adapter reads it
    through the call's `Rules` (`OptiAdapter._k_e_d0`, so it is in `Provenance.rules_used`) and hands it to the
    worker in the request (`k_e_d0` of `StallRequest`, `SweepRequest`, `EvaluationRequest`); it is applied
    outside the model function, which therefore needs no new key. The aero tier checks that the canon value is
    AeroSandbox's (`oswalds_efficiency / e_theo` to 1·10⁻⁹) and that AeroBuildup's `D` is `D_profile +
    D_induced`. Every value that carries the correction — the evaluation, best glide, minimum sink, the level-flight polar — gets the
    `notice` `induced_drag_viscous_factor_removed` (ch. 8.2), once per
    evaluation, with `k_e_d0` and `induced_drag_share_removed` (`1 − k_e,D0`) in `detail`.
  - **Implementation note, powered performance at full throttle (#1414).** The six formulas `max-level-speed`,
    `dive-speed`, `best-rate-of-climb`, `best-angle-of-climb`, `max-sustained-turn-rate` and
    `min-sustained-turn-radius` share `formulas/powered_flight.py` (ADR 0022): the thrust at full throttle is
    `propulsion.full_throttle_thrust` (the composition of the four embedded relations, also used by
    `static-thrust-to-weight` and `motor-propeller-part-load`), the drag at a lift `n m g` is
    `OptiAdapter.level_flight_point(..., n_load)` (the one lift-equals-weight solve, now with the load factor:
    level flight 1, a turn `n`, a climb `cos(gamma)`, a vertical dive 0; a wing that cannot carry the lift before
    its first C_L peak is `not_converged` with `detail.limit = "wing_lift"`, which the formulas read as the wing
    limit, a bound and not an error). The entries pose IPOPT problems; the motor-propeller balance is a bisection on
    the propeller table and cannot enter one, so `alpha` and `n_prop` are eliminated by the two solves and the
    rest is a one-dimensional search over the speed: an upward scan (`powered_speed_scan_*`), Illinois regula
    falsi for roots and golden section for maxima (`powered_*` in `config.yaml`). Warnings of the iterates are not
    forwarded, those of the answer's evaluation are. A bound the optimum lies on is declared with the `notice`
    `powered_limit_declared` (`detail.limit`: `gamma_90_deg`, `wing`, `thrust`, `structure`); speeds the upward scan
    skips below the first speed with a value are declared by the `notice` `powered_speeds_skipped` (count, range, reason).
    An evaluation is a value or an `Unflyable` (`wing`, `thrust`, `table`); only the adapter's `limit = wing_lift` failure
    is the wing, every other failure (a sweep without a peak, a zero-lift angle outside the sweep) is raised. The end of
    the propeller table is a bound of the search: an interior optimum is returned, one on the edge is
    `outside_propeller_table`, not an extrapolation.
  - **Implementation note, `mass-envelope` (#1420).** The entry produces the two masses `max-mass-level-flight`
    and `max-mass-lift-off` and the two curves `speed-range-over-mass` (`curve_pair`) and `climb-rate-over-mass`
    (`curve`). `climb-rate-over-mass` is requestable (a `curve` result, gh-1424); `speed-range-over-mass` is a
    `curve_pair`, computed and not requestable (`non_scalar_result`, ch. 8.3). The trimmable CG range is the separate draft entry `cg-envelope` (not
    implemented: the kernel has no trim solve in the centre of gravity; `elevator-trim` trims at a given one, gh-1619; maintainer, 2026-11-19). `formulas/mass_envelope.py` writes the
    two root searches and the sample loop over the shared pieces of `powered_flight` (no new physics):
    `m_max,level` is the root of the best excess thrust over the speed `G(m) = max_V (T - D)` (level flight,
    `L = m g`), `m_max,TO` the root of `T - D` at `V_TO(m) = V_S,TO(m) V_TO / V_S,TO` in the take-off
    configuration. The mass is scanned upward from the current mass, each step the factor
    `1 + mass_envelope_step`, to a bracket (at most `mass_envelope_max_steps`, else `not_converged`), then
    Illinois regula falsi; a state not held at the current mass is `no_feasible_speed` (no downward search). At a
    mass above the current one the data ending closes the bracket without a sign change: `no_feasible_speed` of
    the level problem, `outside_propeller_table` of the lift-off problem; the edge is bisected and declared
    (`powered_limit_declared`, `limit = evaluation_edge`). Every other failure surfaces with the mass named
    (`detail.mass_kg`). **One producer of `V_max` and `ROC_max`:** the curve samples (`mass_envelope_curve_points`
    equally spaced masses from the current mass up to `m_max,level`, closed by the root) call
    `highest_level_speed` and `best_climb`, the functions `max-level-speed` and `best-rate-of-climb` themselves
    run, at the sample mass with its clean stall solve: same scan grid and start, no search of its own. A sample
    inside a window of speeds with an excess narrower than the scan step fails with the mass named. The last
    curve point is the root condition at a sign-change root (stated in the entry) and a computed sample at an
    `evaluation_edge` root; the warnings of the samples are forwarded as one summary per code and declared limit
    with the masses (`Context.scratch`). The embedded
    stall check runs on every stall solve (`postcondition_violated`, `detail.embedded`); the four propulsion
    relations go through `Context.embedded`.
  - **Implementation note, `parabolic-polar-fit` (#1401).** The OPT adapter's `level_polar` returns the solver
    polar along level flight (`level_polar_worker`): for each level `C_L` of the fit window the speed is
    `V = sqrt(2 m g / (rho S_ref C_L))` (the lift balance, so every point has its own Reynolds number); the
    angle of attack is read from one alpha sweep at that speed on the branch before the first C_L peak
    (`alpha_for_lift_coefficient`) and refined by secant steps on AeroBuildup's lift until it equals `m g` to
    `opt_level_lift_tolerance` (`config.yaml`); a level the lift curve does not reach, a missing peak or a point
    that does not settle in `LEVEL_MAX_STEPS` is `not_converged`. The secant is bracketed by the two sweep samples
    that enclose the root (`_next_alpha`: a step outside the bracket, or with a zero slope, is replaced by its
    middle), so the search cannot cross the peak onto the branch after the stall, whatever the slope near the
    peak, and the wing limit (`limit = wing_lift`) is a function of the lift alone: a lift above the sampled peak
    plus the lift tolerance is the limit unless the curve's own maximum reaches it. The parabola through the three
    samples around the peak says whether it can (no evaluation otherwise); then a golden section within two sweep
    steps locates the maximum, stopping at the width `h sqrt(opt_level_lift_tolerance C_L / |second difference|)`
    below which the window cannot change the maximum by more than half the lift tolerance (no separate angle
    tolerance). A lift within the tolerance of the maximum is reached at the maximum. A lift that is not a finite
    number is `not_converged` and says so (#1426).
    The drag is `kernel_drag`. The regime warnings
    are those of the slowest and of the fastest point (Reynolds number and Mach number rise strictly with V in a
    fixed air state, so the regime bands are met first at one of the two extremes and the two bound every point
    between them), the drag notice is declared once. The step limit is `opt_level_max_steps` (`config.yaml`,
    termination only). The fit itself (least
    squares in `C_L^2`, residual) is the formula's, in `formulas/parabolic_polar_fit.py`; its window and point
    count are the parameters of the rule `parabolic-polar-fit`.
  - **Implementation note, `stall-speed` (#1201).** The procedure always makes two bracketing sweeps: one at
    the speed a first lift-coefficient estimate implies (`BRACKET_CL`), one at the speed the first sweep's own
    extremum implies. The first C_L extremum moves with the Reynolds number; at the estimate alone the
    inverted trough lay about three sweep steps outside IPOPT's window. It is unconditional (never
    triggered by a failure) and not a fixed point; an optimum on the edge of the window is still an error.
  - **The AVL adapter** (`solvers/avl.py`, #1203): `neutral_point(airplane, cl)`. One own writer
    (`avl_writer.py`) emits the `.avl` text: no BODY (no fuselage is modelled), no CONTROL, Mach 0, `SREF`,
    `CREF`, `BREF` from the kernel's projected geometry function (one authority, ADR 0022), the reference
    point at the geometry origin. The aligned mesh (`avl_mesh.py`): one uniform spanwise distribution over
    the main wing's semi-span, the horizontal tail on the wing's stations over its span plus its tip (a
    station within 0.3 strip widths of the tip is dropped), a fin at the wing's strip width; a mirrored
    surface starts at the centreline, its y exactly 0 with the root chord held (a root stored at −0.25 mm gave
    a strip across its own mirror image and moved BRYAN's neutral point by 3 % MAC; one stored at +1.1 mm
    left a slit between the halves and made JAGUAR's neutral point drift 1.9 % MAC per span doubling). Section positions are not stations. `CLAF = 1 + 0.77 t/c` with
    the thickness from AeroSandbox `max_thickness`, computed in a pool worker. Every contour is repanelled to
    `avl_airfoil_points_per_side` (80) cosine-spaced points per side by `solvers/avl_contour.py`, always and
    not only when too large (AVL stops at 399 contour points; a conditional substitution would be undeclared,
    ADR 0020); AeroSandbox's own `repanel` is not used, it leaves the chord on BRYAN's contour. The chain of
    each surface is read through `surface_chain.oriented_chain`, the same rule as the planform values
    (root first, a surface stored on −y or tip first gives the same mesh, ADR 0022). AVL runs through
    `run_process`; the lift coefficient is constrained (`a c`), not trimmed. AVL exit or output that is not
    understood, or a `CLtot` that misses the request by more than 1e-4, is `internal` (a defect of ours); a
    vortex array overflow of the declared mesh is `avl_array_limit` (AVL signals it either by its overflow message or, on a very fine mesh, by a LAPACK "illegal value" with exit 0; both count). One AVL run never takes longer than `AVL_MAX_RUN_S` (120 s, far above the measured 15 s refined run; AVL can spin forever on a geometry it cannot solve): expiry kills the process group and is a `timeout` error of the quantity (`detail.run_limit_s`), distinct from the request's time budget. The neutral point is that of the clean airplane: a deflected control device is refused there (`unsupported_configuration`, the refusal shared with the AeroBuildup adapter), because its mesh writes no CONTROL. The steady roll is given the flaps of a configuration (the flap bullet below). **Refinement check:** the adapter runs
    the declared mesh and the same mesh refined by `avl_refine_factor` (both counts), returns the declared
    value, and declares `avl_mesh_not_converged` if the two differ by more than
    `avl_refinement_tolerance_mac` of the mean chord, `avl_refinement_unchecked` if the refined mesh
    overflows. Settings (`Provenance.solver_settings`, public keys): `avl_nchord` 10, `avl_nspan` 24,
    `avl_airfoil_points_per_side` 80, `avl_core_ratio` 0.25, `avl_refine_factor` 2, `avl_refinement_tolerance_mac` 0.005, `avl_roll_refinement_tolerance` 0.01, `avl_roll_nchord_front` 12, `avl_roll_nchord_aft` 8, `avl_roll_branch_tolerance` 0.10, `avl_joint_gap_core_radii` 1.0, `avl_joint_offset_steps` 0.1; tool versions
    `avl-binary` and `aerosandbox`. The AVL world adds no regime warning: those come with the
    minimum-drag speed and are inherited. The reference value for BRYAN under these conditions is in
    `scripts/sim_export/crrcsim/AVL_CONVERGENCE.md`.
  - **Joined surfaces share a `COMPONENT`** (`avl_mesh.surface_joints`, `avl_mesh.join_components`,
    gh-1637; canon rule `avl-surface-joint`; every AVL run). AVL damps the influence between surfaces
    of different components with a finite vortex core (`aic.f:96-99`: the larger of `avl_core_ratio`
    times the chord and twice that times the strip width) and applies none inside a component; its manual
    asks for one component where surfaces stand on each other, a T-tail or a winglet, because the core
    "would seriously corrupt the calculation" there (`avl_doc.txt:403-416`). AVL's default gives every
    surface its own component, so until gh-1637 the fin and the tail of a cross tail were damped against
    each other. Measured on HANG_150_CROSS (lateral run, `C_L` 0.61, fin root on the tail root):
    `C_n,beta` 0.0536 with separate components, **0.0752** with fin and tail in one (+40 %).
    - **Why the wing must not share it.** The same measurement with all three surfaces in one component
      is not a third opinion but a singular one: the wing's centre trailing leg (y = 0, z = 12 mm) then
      passes 3 mm from the fin's lowest control points with nothing to damp it, and `C_n,beta` jumps
      between 0.01 and 170 with the wing height. The core between surfaces that do **not** touch is
      what keeps a control point next to a foreign trailing leg finite. A surface is therefore joined
      only to what it meets, and a test per run pins that a wing and a tail group that do not touch
      keep separate components (`test_solvers_avl_components.py`).
    - **The wing and a horizontal tail never share a component, not even through a fin.** A dorsal fin
      whose root chord reaches over the wing, or a fin on the wing root carrying a T-tail, meets both.
      `join_components` makes the joints that do not involve the main wing first and a joint with the
      main wing only if no horizontal tail comes with it; the joint not made is declared as
      `avl_joint_kept_apart` (`warning`). Which link is cut was measured on HANG_150_CROSS with such
      fins (`C_n,beta`, dorsal fin / fin on the wing root with a T-tail): fin and tail joined 0.0642 /
      0.0235, the wing joined too 0.0644 / 0.0243, wing and fin without the tail 0.0338 / 0.0206, all
      separate 0.0360 / 0.0199. The link between fin and tail carries the result; the one to the wing
      is worth 0.3 % and 3.4 %. Pinned for both layouts in all six runs.
    - **Core 0 is no cross-check.** Setting the core to zero for the whole configuration reproduces that
      singular case and cannot be used to verify the joined result; the check that carries is the gap
      scan below, which is continuous.
    - **A joint is found on the geometry, not on a mesh.** An end station (root or tip) of one surface
      meets another if, in the y-z plane, it lies no farther from the other's station line than the
      tolerance below and the two chords overlap in x there. The sections of the document are read
      through `oriented_chain`; a mesh interpolates between its stations, and on WIESEL (fin outline
      cut out around the tail, tail trailing edge 3 mm ahead of the fin's leading edge at the tail's
      height) the declared mesh saw a joint and the refined one none.
    - **A joint must be a station of the surface met.** Without the core a trailing leg must not pass a
      control point closely (`avl_doc.txt:1090-1098`). A tail that crosses a fin inside a fin strip puts
      its centre trailing leg in the fin's plane beside the fin's control points: joined like that,
      D520_DEWOITINE's `C_n,beta` fell from 0.0480 to 0.0411, with a fin station at the joint it rises
      to 0.0540. A fin, a winglet or any other surface that is neither the main wing nor a horizontal
      tail therefore gets a station where another surface meets it (`avl_mesh.joint_stations`, in the
      aligned mesh and in the hinge and trim meshes; a uniform station within `SLIVER_STEPS` of it is
      dropped). The stations of the main wing and of the horizontal tail follow the wing span and are
      not moved: a joint between two of them (twin fins standing mid-span) is **not** joined, the core
      stays, and the run declares `avl_joint_off_station` (`warning`) with the position of the meeting
      and the stations on either side.
    - **Near a station is on it, up to a tenth of a strip** (`JOINT_OFFSET_STEPS` 0.1, setting
      `avl_joint_offset_steps`). A fin stored 0.1 mm beside the centreline has its root inside the
      tail's first strip; with an exact test that was "off-station" and brought the 29 % step back in
      y. Measured in one component on the 24-strip mesh: HANG_150_CROSS, fin 0.1 / 1 / 5 / 10 mm
      beside the centreline (0.3 / 3 / 16 / 32 % of the tail's root strip): `C_n,beta` 0.0752 / 0.0751
      / 0.0729 / 0.0679 against 0.0752 on it; HANG_150, winglet root 0.1 / 1 / 5 / 10 mm inboard of
      the wing tip (0.3 / 3 / 16 / 33 % of the tip strip): `C_l,beta` +0.1 / +1.4 / +9 / +31 %, while
      separate components are 5.5 % off at every offset. The error grows with the offset because the
      leg runs towards the strip's control point (on it at half a strip), so the bound is a fraction
      of the strip, not of the core radius. A pair is joined only if **every** meeting of the two
      within the gap tolerance passes it (the fin's root against either half of the tail, and the
      tail's root against the fin); the offset is declared with the gap in `avl_joint_gap_bridged`.
      A meeting within that bound of an end of a fin or winglet makes no station there (WINDFREAK's
      tip plate had a 0.5 mm strip). **What this does not give:** continuity beyond a tenth of a
      strip. A fin 5 mm beside the centreline is computed with separate components (`C_n,beta`
      0.0534 against 0.0729 joined) and declared; removing that step needs a station of the tail or
      wing at the joint, which the aligned mesh does not make. SPECTRE is such a case: its tip fins
      stand 20 mm inboard of the pointed wing tip, 3 mm from the tip strip's control point.
    - **Crossings are declared, not joined.** Surfaces whose station lines cross away from the ends of
      both (twin fins running through a tail at mid-span) get `avl_joint_off_station` with
      `crossing: true`; nothing is measured that would justify joining them.
    - **The refinement check keeps the declared grouping** (`avl_mesh.components_like`). Whether a
      meeting is on a station depends on the mesh, so the refined mesh of the neutral-point and roll
      runs takes the components of the declared one: the check compares one model on two meshes.
    - **A gap inside the core radius is a joint.** With the identity tolerance (`join_tolerance`,
      1e-8 m) a drawing gap of 0.1 mm moved `C_n,beta` by 29 %. The tolerance is
      `gap_core_radii` (canon rule `avl-surface-joint`, 1.0, **a proposal awaiting the maintainer's
      decision**) times `avl_core_ratio` times the larger of the two chords at the joint. Gap scan on
      HANG_150_CROSS (core radius 0.25 x 0.13 m = 32 mm), `C_n,beta` in one component / in two: 0 mm
      0.0752 / 0.0536, 1 mm 0.0725 / 0.0535, 5 mm 0.0642 / 0.0530, 10 mm 0.0584 / 0.0525, 20 mm
      0.0535 / 0.0516, 30 mm 0.0518 / 0.0510, 60 mm 0.0504 / 0.0503. In one component the value is
      continuous in the gap, and the step where the rule stops joining is 1.6 % at one core radius. The
      geometry is written as stored, the gap stays in the lattice; a bridged gap larger than
      `join_tolerance` is declared as `avl_joint_gap_bridged` (`notice`, ADR 0020).
    - **The chords at a joint need not match.** Measured on HANG_150_CROSS, joined, difference between
      the declared and the refined mesh in `C_n,beta` / `C_n,r`: leading edges and chords equal 0.3 % /
      1.2 %, as designed (leading edge 20 mm apart, chords 130 / 110 mm) 0.5 % / 1.3 %, grossly unequal
      (60 mm, +80 mm) 1.2 % / 1.9 %; separate components before the fix: 8 %. No declaration is made for
      it. What does matter is the strip width across the joint: with the wing and the tail on the
      declared mesh, 2 / 5 / 10 / 20 fin strips give `C_n,beta` 0.0816 / 0.0752 / 0.0718 / 0.0696. The
      aligned mesh gives a fin the wing's strip width (5 strips here); the hinge and trim meshes give
      it at least `MIN_REST_STRIPS`.
    - Surfaces that already share a component (the front and aft piece of a surface split at its
      hinge, Drela's rule 3) keep sharing it; components are numbered from 1 in file order, so no
      surface takes AVL's default.
  - **The hinge moments** (`avl.hinge_moments`, `avl_hinge.hinge_mesh`, #1399; canon
    `control-surface-hinge-moments`). One AVL run per role (aileron, elevator, rudder, flap) at the lift
    coefficient `n m g / (q S_ref)`, no pitch trim, only the surfaces of the role deflected. AVL's `HM`
    sums every surface that shares a control name, and the image of a `YDUPLICATE` surface keeps the control
    index (`amake.f:812-822`), so the model differs from the roll's: **every half of every wing is its own
    explicit `SURFACE`** (a left half runs tip to root, `avl_doc.txt:615-625`), every surface acting in the
    role is **its own control at gain 1** under an internal name `c01`, `c02`, ... that never leaves the
    adapter (ADR 0019), and each half carrying a control is split at its hinge line into a front and an aft
    surface of one `COMPONENT` (Drela's rule 3), the aft one carrying the control, hinge at its own leading
    edge. A *surface* is a run of adjacent segments of one wing with a device of one name and role; the ends
    of a run are stations (sine-to-tip on the main wing, the main wing's stations inside the span on a
    horizontal tail; elsewhere (a fin, and any other surface that is neither the main wing nor a horizontal tail) uniform strips, at least `MIN_REST_STRIPS` = 16 and never wider than the main wing's strip width, so a tall fin gets more. The 16 is the measurement of gh-1538 (real AVL, rudder 5° at cl 0.4: the rudder hinge moment at 16 strips is within 3 % of the 32-strip value on SUPER_TRIDENT, RV7, AERONCA_CHAMP and DARDO; the wing-width rule gave up to 11.8 %); the residual error is about 3 % against 32 strips, and the 32-strip value is not proven converged (RV7 and AERONCA_CHAMP still fell by 2–3 % from 16 to 32). The larger fin mesh passes the same AVL array-limit check as every mesh (`avl_array_limit`). The neutral-point mesh above is not affected). The fuselages are in the run as round bodies of equal area exactly as in the lateral run (`mesh_bodies`, notice `avl_body_equivalent_round`; its refusals apply). Every wing is meshed, so the downwash of the
    wing at the tail and the sidewash at the fin act. **Signs:** the control value is the role's command with
    the sign of its side (aileron: right −, left +; elevator and flap: both +; rudder: right/unmirrored +,
    left −: a rudder command to the right, trailing edge towards +y on a fin, right panel down and left up
    on a V-tail), and `HM` is positive for a positive deflection of that surface (trailing edge down on a
    surface that spreads in y, towards +y on one that stands up; the hinge vector of the image of a mirrored
    fin is −z). The moment is `q S_ref c_ref Chinge`, with the `S_ref`, `c_ref` the AVL file carries (AVL
    prints `Chinge` with four significant digits). **An axis ahead of the leading edge** (a negative
    hinge, format version 6, gh-1544): AVL cannot place a hinge there (`Xhinge < 0` is a leading-edge
    control, `amake.f:420-427`), so such a station carries the control at `Xhinge = 0` with the hinge
    vector of the real axis (`avl_hinge._axis_vector`: first to last axis point in written order,
    reversed on the image of a mirrored fin), and `HM` is the moment about the parallel line through
    each strip's leading edge. The adapter adds per strip `-arm_j N_j / (S_ref c_ref)`
    (`avl_hinge.axis_transfer`), `arm_j = dx_j (h . s_j)` from the mesh (`HingeTransfer`: the mean
    distance of the axis ahead of the written leading edge at the strip's two stations times the
    component of the hinge vector along the strip), `N_j` the strip's normal force over `q` from the
    run's strip file in AVL's full-precision `MRF` format (`c_cl Area / Chord`). The run switches the
    trailing-leg forces off (OPER option `T`): `HM` sums bound vortices only, the strip forces would
    include the legs (2.5 % off on a tapered fin); at zero sideslip the legs carry no lift, so `CLtot`
    and `HM` are unchanged. The switch holds for every hinge-moment run, so the side force and the
    rolling and yawing moments a hinge run prints (`CYtot`, `Cltot`, `Cntot`) lack the legs' share and
    are not to be read. No production code reads them; the only reader is the aero test of the rudder
    sign convention (`test_solvers_avl_hinge_real.side_force`), at `C_L` 0, where the angle of attack and
    so the legs' force are zero. The axis must be one straight line (`hinge_axis_kinked`); a device hinged
    inside the chord on the fin and all-moving above it is one device on one axis (its strips hinged
    on the chord have arm 0, their aft piece starts on the axis). Verified against AVL's own total
    moment about a reference point on the axis (rectangular and swept tapered all-moving wings to
    1e-5, a swept tapered all-moving fin to 2e-3; aero tier). Every other consumer of a hinge (roll,
    flap and lateral meshes, AeroBuildup's control surface and flap contour, the roll segments and
    `hinge_line_averaged`) takes a negative value as 0 (`surface_chain.on_chord`): the whole section
    deflects, and only the hinge moment depends on where the axis lies. **A stabilator** (role
    `stabilator`) is a surface of the elevator role: the elevator applications drive it with the
    elevator's sign convention and its key is that of any device (decision: da3Dalus agent 2026-12-24,
    gh-1561, scope delegated by the maintainer); its axis is the one its document gives, so SNOOPY's
    all-moving tail, ahead of its leading edges on seven ribs, gets the moment about its real axis. Beside
    the hinge moments, `elevator-trim` reads the elevator role (gh-1619, the trim bullet below). **A control tapering to zero chord** (gh-1561): a hinge
    of exactly 1 at the first or the last rib of a device (the hinge line meets the trailing edge, the
    wing chord is normal) is part of the control. AVL interpolates the strip's absolute hinge position
    between the sections (`amake.f:418-419`), deflects the vortices straddling it by their fraction
    (`amake.f:542-548`) and divides `HM` by nothing that vanishes (`aero.f:408-416`). The aft piece of
    the split then has no chord at that station; it is written without an `AFIL` range there (`AFIL 1 1`
    would normalise a camber line of zero length, `NRMLIZ`, `sgutil.f:222-224`; the station's camber and
    `CLAF` enter its strips with weight 0, `amake.f:487-528`). Every rib of such a device is a station (so
    the control is declared where it has a chord), off the device the aft piece takes the cut of the
    nearest station with a control chord (no strip without chord at both ends), and a hinge line closer
    to the trailing edge than the join tolerance of `hinge-line-continuity` meets it (station rounding
    leaves no sliver of chord). Measured: a rectangular fin's rudder hinged 0.6 → 1 converges to the same
    rudder cut off at 0.99 and 0.999 of the height within `Chinge`'s four digits (aero tier). The roll and
    flap runs share the split: an aileron or flap ending at 1 raised `ZeroDivisionError` there before.
    Declared: `hinge_moment_inviscid_estimate` and
    `hinge_moment_pitch_untrimmed` (`notice`), `hinge_front_strip_omitted` (`notice`, one per omitted front strip of a hinge at 0, with the omitted planform area in `detail.omitted_area_m2`, gh-1541), `hinge_axis_at_leading_edge_assumed` (`notice`, one per device with a hinge at exactly 0 and no negative one, gh-1544: a document before format version 6 cannot say whether the real axis lies ahead, then the moment is an underestimate), and the Reynolds and Mach warnings of ADR 0028 per surface and
    device (`regime_by_surface`). **No refinement run**: the approved canon entry asks for none; the mesh
    sensitivity was measured once (#1399, BRYAN, JAGUAR and RV7 with a NACA 0012 stand-in contour): doubling the
    strips and chordwise vortices changes a hinge moment by 1.5-2.2 % for ailerons and elevators and by
    3.5-4.1 % for the RV7's flap and rudder, the thin-airfoil comparison of the aero test by 1 %; it is
    reported in the pull request, not declared at run time.
  - **The elevator trim** (`avl.trim`, `avl_hinge.trim_mesh`, gh-1619; canon `elevator-trim`). One AVL process per
    application and neutral-point world on the hinge-moment mesh above, with every surface acting as elevator
    renamed to the one control `pitch` at gain +1 (both halves; the name never leaves the adapter) and a flap off
    its rest position as the control `flap`, held at its deflection; the moment reference is the bound centre of
    gravity. The run has no bodies, as the neutral-point run (the design centre of gravity is placed by a neutral
    point without the fuselage), and the formula declares `fuselage_not_modelled` for an airplane with a fuselage. The dialogue constrains `C_L` (`a c`), holds the
    pitch control at zero, runs and prints the stability derivatives (`st`), then constrains the pitch control
    by the pitching moment (`d<k> pm 0`) and runs again: the control AVL prints is the value, in degrees,
    trailing edge down positive. Checks: the lift coefficient of both states (`avl_cl_tolerance`; the state at
    rest a defect of ours, the trimmed one `avl_trim_not_converged`), the pitching moment left
    (`avl_trim_moment_tolerance`), and the trimmed deflection against the linear solution of the derivatives at
    rest, `C_m,rest + (C_m,δ − C_m,α C_L,δ / C_L,α) δ = 0` to `avl_trim_branch_tolerance` of `C_m,rest`
    (`avl_trim_branch_inconsistent`). No refinement run and no regime warning of its own.
  - **The steady roll** (`opti.steady_roll`, `avl.steady_roll`, #1211). Both worlds solve the same roll: rotation
    about the stability x axis through the airplane's reference point, the stability-axis rolling moment zero,
    positive to the right.
    - *One orientation rule.* `to_asb_airplane` builds a mirrored surface from `surface_chain.oriented_chain`
      (y ≥ 0, root first), as the AVL writer does, so the sign helper sees the written side +1 in both tools.
      Before #1211 ASB received the surface as stored, and a mirrored wing stored on −y or tip first was a
      different wing to AeroBuildup (BRYAN, clean: C_D 0.246 against 0.070): a latent defect, fixed here and
      pinned by an aero test on the clean airplane.
      Scope change: every consumer of `to_asb_airplane` (the GEO properties, AeroBuildup) now refuses a mirrored
      surface whose sections fold back along y as `unsupported_configuration`, as the AVL mesh already did.
    - *Validity of the AVL world (#1243).* AVL is linear in δ and its primer gives `|pb/2V| <= 0.10` as the
      practical limit. Outside it (`ROLL_RATE_LIMIT`, tested with `>`: 0.10 itself is inside) the `roll-rate`
      formula (and `roll-rate-cruise-target`, which shares `steady_roll_rate`, #1382) declares `world_outside_validity` in the `avl` world (`detail`: `p_hat`, `p_deg_s`, `limit`) and
      the interval is the AeroBuildup world alone (ch. 8.13). The adapter's own `warning` warning
      `avl_roll_rate_beyond_range` stays: it is the tool's statement, the exclusion is the canon's decision.
    - *The inverse, `aileron-deflection-required` (#1400).* The same `steady_roll_rate`, solved for the command.
      AeroBuildup world: the command is marched upward from 0 in steps of `opt_roll_search_step` (5°) until the roll
      rate reaches the target (then Illinois regula falsi to `opt_roll_target_tolerance`, relative) or stops
      increasing (`target_above_method_maximum`, `detail`: `max_roll_rate_deg_s`, `delta_a_deg`, `search_step_deg`: the
      highest value on the step grid, with `p(0) = 0` assumed, not evaluated); `opt_roll_search_limit` (90°) and `opt_roll_max_refinements` (40) only terminate the search (`not_converged`). Every trial is one IPOPT
      solve; only the answer's own warnings are reported. AVL world: one run at `avl_roll_reference_deflection`
      (5°), scaled by AVL's linearity; `world_outside_validity` is decided on the target, `|p̂_target| > 0.10`, and
      carries the AVL angle (`delta_a_deg`); the adapter's `avl_roll_rate_beyond_range` of the reference run is not
      forwarded (it describes the reference, not the answer). A reference `p̂` not above `avl_roll_print_floor`
      (none, noise, reversed device) is `target_above_method_maximum`, as in the AeroBuildup world. A negative
      target gives the mirrored (negative) command; a zero target needs no solve.
    - *AeroBuildup.* IPOPT over α and the stability-axis rate. The window of α and the start value come from
      one sweep on the airplane **without the roll command** (its configured flaps stay): with the deflection the curve has kinks and its first
      local maximum lies far below the stall (trainer: C_L 0.364 at 1° against a clean peak of 1.233 at 16°),
      so a sweep on the rolled airplane brackets nothing. The window only keeps IPOPT on the physical branch;
      local stall under the deflection is reported by the diagnostics of the deflected evaluation. The
      `α + τδ` it reports is the shift before NeuralFoil's 360° blend (which uses the unshifted angle for its
      post-stall weight); the τ pin uses `include_360_deg_effects=False` for that reason.
      The start of the roll rate is the zero of the secant of the stability-axis rolling moment at the
      weight-carrying α (two numeric runs: without roll and at a quarter of the window): IPOPT started from a
      fixed fraction of the window ended in `Infeasible_Problem_Detected` on BRYAN at 20° (fraction 0.1; 0.25
      failed on other cases) although the equilibrium exists. A start is no result; if the secant has no
      damping the fixed fraction 0.1 is the start.
    - *AVL.* The controlled wing is split at the hinge line into a front and an aft SURFACE of one COMPONENT on
      the same span stations (Drela's rule 3, `avl_doc.txt:1110-1117`): front `AFIL 0..x_h`, aft `AFIL x_h..1`,
      the CONTROL on the aft piece with its hinge at the aft leading edge (`amake.f:418-423`), so the deflected
      part is the whole aft strip. A hinge at 0 (a full-chord section, gh-1541: `Xhinge = 0` is a trailing-edge
      control from 0 to the chord, `amake.f:420-423`, and `HM` is the moment of the strip forces about the
      hinge point, `aero.f:408-416`) leaves the front piece without chord at that station: the front is written as
      one surface per run of adjacent stations that have a chord (a run of one station is not written, so the
      front strip between a station with a chord and one without is not meshed, declared per strip by `hinge_front_strip_omitted`), and not at all where the hinge is at 0 everywhere (an all-moving surface is
      only the aft piece). The aft piece is unchanged and has the full chord at those stations. A section with the hinge at 0 is all control surface hinged at its own leading edge; a horn balance (area ahead of the hinge line) cannot be expressed by `rel_chord_root`/`rel_chord_tip` and is not modelled. The aft leading edge is at `x_le + x_h c` with z unchanged (AVL tilts the
      normals, it never rotates the lattice). Off the device the cut is the hinge fraction of the nearest
      controlled station. Declared chordwise counts: front 12, aft 8 (`SPLIT_N_CHORD`); the refinement check
      doubles them and the spanwise count. Reason: on one full-chord surface the control derivative at the
      hinge carries an O(1/N_chord) discretisation error (a camber-slope jump), 4.5 % (BRYAN) and 7.5 %
      (JAGUAR) between the declared and the refined mesh, and aligning the hinge with a panel edge does not
      cure it. The clean file (neutral point) is unchanged. AVL's chordwise limit is 50 vortices per surface
      (`KCMAX`, `amake.f:55`); above it AVL prints an array overflow and returns zero: the adapter refuses
      it as `avl_array_limit` (a refined mesh beyond it is `avl_refinement_unchecked`).
      A refined run that is beyond the arrays or ends in `avl_roll_branch_inconsistent` leaves the declared
      value standing (the declared run passed every check) and declares `avl_refinement_unchecked` with the
      `reason`; a declared run off the branch is an error.
      The other fixed arrays count too: 500 strips (`NSMAX`, mirror images and both pieces of the split
      wing included), 100 surfaces, 6000 vortices; each overflow message is `avl_array_limit`.
    - *Flaps of a configuration (#1212; maintainer 2026-10-26: the approach applications bind
      `airplane-landing`; the flap is geometry, route A).* `airplane-configuration` sets the flaps'
      `deflection_deg`; the tools are given them as the device rows `solvers/devices.flap_segments`: a
      device of role `flap` or `flaperon` off its rest position, on a mirrored surface
      (`flap_on_unmirrored_surface`), with a hinge (`missing_hinge`). The angle is the angle itself, trailing
      edge down positive, the same on both halves. *AeroBuildup:* the contour behind the mean hinge of the
      segment is rotated (`Airfoil.add_control_surface`, rebuilt as a plain `Airfoil` so that NeuralFoil
      normalises it to the leading-edge to trailing-edge chord), on both airfoils that bound the flapped
      strip; a rib where the flap state changes is written twice, the second offset along y by `opt_flap_rib_gap` (AeroBuildup divides by the strip width: two sections at one place give NaN), so
      the next strip keeps its own airfoil (`asb_airplane._xsecs`). `ControlSurface.deflection` stays 0 for
      the flap (Hoerner factor 1, no double count); the `tau * delta` surface is the aileron's model only.
      The reference values of the airplane are measured on the wing without the extra ribs. Any other
      deflected device stays refused, and `sweep` (the polar of the stall break, always the clean airplane)
      refuses a flap too, because it returns no warnings. *AVL:* a `flap` control (SgnDup +1, gain 1) on the
      stations of the flap, driven as a second control variable; the control numbers are the order of first
      appearance in the file (`control_order`), so the commands and the derivative name `Cld0k` follow the
      written file; the flap is held at its angle in both runs, also in the consistency run, and its echo is
      checked. All flaps of a configuration are at one angle (`flap_deflections_differ` otherwise); the
      neutral point stays on the clean airplane. *Flaperon:* the deflection is the symmetric geometric bias,
      the roll command comes on top as the antisymmetric `tau * delta` surface of the same rib and hinge (AVL:
      two controls on the same stations). Where a roll control and a flap meet with different hinges the
      split follows the more forward one and the other is measured from it. Declared:
      `control_surface_fit_range_unknown` (AeroBuildup: single-element plain flap through NeuralFoil; the
      lowest `analysis_confidence` of the sections at the stall or roll optimum is `detail.min_confidence`,
      the mean over each deflected device's span `detail.devices`)
      and `avl_flap_linearised` (AVL: linear in δ, no separation). The rule `flap-model-validity`
      (adopted by the maintainer 2026-10-26) adds two `warning` declarations ("outside the model's trusted
      range", the word `reynolds_outside_band` and `avl_roll_rate_beyond_range` also use), the value still
      computed: `flap_confidence_low` (per deflected device — each deflected flap, and the driven aileron of
      a roll — the area-weighted mean of NeuralFoil's `analysis_confidence` over the sections the device spans
      below `min_confidence` 0.85, the app's `low_re_low_confidence_flag`, duplicated because the kernel
      imports nothing from `app/`, #1342; a section's confidence is the chord blend of its two ends and its
      weight its planform area, as AeroBuildup weights its forces, `aero_buildup.py:686-688, 812-837`, the
      calls paired as AeroBuildup makes them, `a`, `b`, then the mirrored half; the gap strip the conversion
      writes at a flap boundary, `opt_flap_rib_gap` wide, is no section of a device; `detail`: wing, device, mean,
      threshold, the share of the device span below it and the lowest section with its location) from
      `stall-speed` and the AeroBuildup world of `roll-rate`, and `flap_deflection_beyond_validity` (a flap
      above 30 deg; `detail`: limit and flaps) from `stall-speed` and both roll worlds. Both thresholds
      appear in `Provenance.rules_used` and can be overridden by the caller.
    - *Driven stations.* The main wing of a driven run has one sine-to-tip distribution over the half span,
      `y = (b/2) sin(π/2 t)` (AVL's `Sspace` −2 from root to tip, `avl_doc.txt:1043-1048`), the device ends
      exact: their `t` is rounded to a strip count and `t` runs evenly inside each of the three pieces
      (inboard, device, outboard), so the strip widths stay continuous across the ends (Rule 2,
      `avl_doc.txt:1100`); front and aft piece have the same stations, the tail takes the wing's stations
      inside its span. Reason: with uniform strips the roll damping `Clp` has an O(1/N) error at the tip
      (it halves on every doubling; the aileron effectiveness `Cld01` is within 0.5 % at 24 strips);
      bunching at the device ends is no remedy (cosine inside each piece is worse than uniform).
      Declared mesh: 24 strips, refined 48, chordwise (12, 8) and (24, 16); the 6000-vortex limit allows a
      refined mesh of 64 strips, not one of 80. Doubling check, p̂ at C_L 0.7, δ 20°:

      | N declared → refined 2N | BRYAN | JAGUAR |
      |---|---|---|
      | 12 → 24 | −0.88 % | +0.24 % |
      | 16 → 32 | +0.92 % | +0.43 % |
      | 20 → 40 | −0.09 % | +0.73 % |
      | **24 → 48** | **+0.15 %** | **+0.69 %** |
      | 28 → 56 | +0.20 % | +0.66 % |
      | 32 → 64 | +0.37 % | +0.67 % |
      | 40 → 80 | refined run beyond `NVMAX` (`avl_refinement_unchecked`) | same |

      p̂ of the declared mesh is 0.28643 (BRYAN) and 0.27927 (JAGUAR). Caveat: from 48 to 96 strips `Clp` and
      `Cld01` still move by about 0.5 % each, in opposite directions, so p̂ is flat partly by cancellation.
      The check is on p̂, the canon output; `Clp` and `Cld01` of these runs are never exposed as converged
      values. 24 strips was kept over 16 because 16 → 32 is within 0.1 % of the 1 % bound for BRYAN.
    - *Branch consistency.* In the same AVL session, after the trimmed roll, the run holds `p'b/2V` and the
      aileron at zero and prints the stability derivatives; the linearised rate `-Cld01 δ / Clp` must agree
      with the trimmed one to 10 % (plus the print floor 2·10⁻⁴), otherwise the adapter raises
      `avl_roll_branch_inconsistent` (`not_converged`, both values in the `detail`). A numerical sanity check
      of the solver, no domain threshold: the nonlinearity measured on the fleet is 0.2–0.4 % (BRYAN 0.27932
      against 0.28005; the unsplit file 0.2623 against 0.2634), whereas BRYAN at 96 spanwise strips lands
      on a spurious branch (0.825 against 0.347, the state without roll at 7.1° instead of 4.2°) with no
      AVL message, and every other check of the run (`C_L`, residual moment, control echo) passes.
  - Adapters know no canon names. They return warnings without `quantity`; the engine sets `origin` to
    the quantity of the node whose call produced them.
- Data: KAT (the fitted components) and APC (the fitted propeller's measured table) are **plain reads of
  `AircraftInput.components`** (ch. 8.11), like GEO reads the geometry. The tool codes classify the
  formulas; they are no data sources. The kernel loads nothing on its own and calls nothing back (D14).

### 8.9 Canon import — from the canon document to the canon model

The kernel does not read the canon document. It interprets **its own canon model**. Changes to the canon
reach the kernel **only through an import**, a deliberate, reviewable step:

```
python -m aero_kernel.importer <canon-document-dir> [--check]
```

| Stage | Does | Fails when |
|---|---|---|
| 1 Parse | reads the front matter of every formula and quantity entry (fields above); never prose | a required field is missing or malformed |
| 2 Normalise | slugs, unit spellings to one closed symbol set (`1` for dimensionless, `—` folded into it), roles, kinds, tools to closed vocabularies; resolves `[[…]]` references | an unknown unit, kind, tool or role |
| 3 Validate | JSON Schema of the canon model; consistency rules (ch. 8.6); dimensional check | any rule is violated |
| 4 Diff | compares with the committed `canon_model.json` in the output directory and reports, per formula, changed `inputs`, `outputs` and application bindings (parameter → slug), formulas added or removed, and per quantity added, removed or changed `unit`; it names no affected implementation or test and classifies nothing as breaking (decision 2026-11-21, gh-1443) | — (only reports; without a committed or loadable model the report says so) |
| 5 Write | writes `canon_model.json` (sorted, stable formatting), its content hash and the importer version; writes `IMPORT_REPORT.md` (diff, findings, Appendix A table, stage-2 approval table and unmapped inputs) | — |

**What the importer reads (maintainer decision 2026-10-14, migration in #1181).** Every entry carries its
structure in the front matter; the prose explains, the importer never reads it. **The definition of the
fields, the `when` vocabulary and the quantity types is the canon `README.md`, section "Machine-readable
fields"** (in the canon document, #1181). This document does not repeat them, so the two cannot drift
apart; the importer's JSON Schema is written against that section. What the importer adds on top:

- **Formula entries** are recognised by `entry: formula`, **quantity entries** by `kind: quantity`.
- **Parsing.** Plain YAML with PyYAML `safe_load`. The canon uses no key or value that YAML 1.1 reads as a
  boolean (`on`, `off`, `yes`, `no`, `y`, `n`); a precondition names its parameter with `parameter:`.
  A boolean where the schema expects a string is a stage-1 finding.
- **`# ESCALATED:` comments** mark an undecided field. An entry that carries one is a stage-1 finding: the
  importer imports nothing until the maintainer has decided it (all or nothing, below).
- **`cost:`** is taken only where the entry sets it; otherwise derived from `tool` (ch. 8.7).

**The model** (`canon_model.json`, JSON Schema `canon_model.schema.json`) holds, per namespace, `quantities`
and `formulas` with **every field the canon README section "Machine-readable fields" defines, 1:1**, same
names and nesting — this document does not re-list them, so a new field cannot be forgotten here. The
fields the README keeps for readers and for approval are dropped, and this is the **complete** list —
any other README field is carried: `canon` (it becomes the dict key, the slug), `entry` and the quantity's
`kind: quantity` (document-structure markers; the container says which it is), `output` (a readable copy
of `outputs` / `produce`, checked equal by `check_canon.py`), `status` (the approval state; it changes no
value, every result is `validated: false`), `shape` (an approval classification), `tags` (except the six taxonomy families, below), `tex`,
`source_status` and `dimensional_check`. A new README field is carried unless this list is extended.
Normalisation adds nothing but: `bind` values become a quantity reference or `{const, source}`; absent
optional fields get their stated default (`when`/`given` absent = always, precondition `applications`
absent = all, `cost` derived, ch. 8.7); the default application is written out explicitly; the `embeds`
closure (ch. 8.5) is stored alongside the listed embeds. **Taxonomy (#1218).** The tags of the families `module/`, `point/`, `stage/`, `group/`, `discipline/`
(quantities) and `direction/` (formulas) are carried as the structured fields `module`, `point`, `stage`,
`group`, `discipline` and `direction`, and a probe quantity's `checks: <slug>`. The values of the families
are stated once, in `taxonomy.yaml` (label, explanation, order, properties; tool codes with names; the
world-to-tool mapping), and the model carries it as the namespace's `taxonomy`. Stage 3 validates the tags
against it (`importer/tag_rules.py`): an unknown value, a missing tag where the quantity's place in the
calculation requires one, a target outside a target module, a group that disagrees with its stage or
module, an undeclared tool or world, a probe that checks nothing. A quantity has at most one tag per family
(stage 2). The navigator and the kernel read the vocabulary from the model.
Fixture models in
`tests/fixtures/` follow exactly this shape and are validated against `canon_model.schema.json`. The model
also holds `schema_version`, `content_hash` and `importer_version`. References are slugs; namespaces are written `<namespace>:<slug>` (`calc:stall-speed`,
later `sizing:…`), and a bare slug in a request means `calc:`.

**Shape and identity of the model file** (decided for #1174, unit 6):
- **Types first, schema generated.** `canon/model.py` holds the Pydantic types (frozen, `extra="forbid"`,
  invariants in the model, ch. 8.11). `canon_model.schema.json` is generated from them (`python -m aero_kernel.canon.schema_file [path]`) and committed; a
  test fails when the committed schema differs from the generated one. Never hand-written.
- **Layout.** `{schema_version, content_hash, importer_version, namespaces: {"calc":
  {quantities: {<slug>: …}, formulas: {<slug>: …}}}}`, dict keys bare slugs. **Every reference inside the
  model is fully qualified** (`calc:stall-speed`, embeds items `calc:stall-speed.clean`); application ids
  and parameter names stay bare. Every `embeds` and `embeds_closure` item is normalised to
  `<ns>:<slug>.<application-id>` (a bare slug of a single-application formula as that application's id, `.default` when it is the implicit one); a bare item does not load.
  Absent `when`, `given` and check `applications` are stored as `null` (= always / all). Only a request's bare slug means `calc:`. **Outside the model** — results, errors (`formula`,
  `quantity`), messages and world assignments — a `calc:` slug is written bare, a slug of any other
  namespace qualified — except a requested quantity's own slug (`QuantityResult.slug` and its error's
  `quantity`), which echoes the request's spelling exactly, so the caller can match it (an unknown slug
  cannot be normalised anyway). Two request entries that name the same quantity in different spellings
  (`stall-speed`, `calc:stall-speed`) are a duplicate: qualifying a slug is syntactic (bare = `calc:`), so
  `ComputeRequest` compares the qualified forms and rejects the request as malformed; the graph never sees
  a duplicate and keeps request order. World assignments key formulas by bare slug, so two uncertain formulas of the same
  bare slug in different namespaces are a model error (`GraphModelError`) until a second namespace needs
  them.
- **`schema_version`** is the integer `2` (`Literal[2]`; 2 since the taxonomy and the tag fields, #1218), raised on every change of the model's shape. The
  loader reads it **before** type validation, so a newer model reports its version, not a cascade of
  unknown fields; any other version is `internal`, escalate. The loader raises `CanonLoadError` carrying
  that `KernelError`; turning it into per-quantity results is the api's job (`compute()` never raises,
  ch. 8.1). `importer_version` is a non-empty string. **There is no source-commit pointer** (maintainer,
  2026-10-18, decision e): the model names no git commit, and the importer runs no git at all. Which commit
  shipped a model is found from its content: `git log -S <content_hash> --
  aero_kernel/canon/canon_model.json`. The blocking `--check` keeps model and canon in step, whatever merge
  strategy lands them.
- **`content_hash`** is `"sha256:" + hex` of the canonical JSON of `namespaces` only — the canon's content,
  not its provenance (`importer_version` and the hash itself are outside it), so two imports of identical
  content from different commits hash alike. Canonical JSON is the one used for
  cache keys (ch. 8.4): sorted keys, separators `,` `:`, UTF-8 without ASCII escaping, floats as `repr`;
  one helper in `canonical.py`, shared with the cache. The model's validator recomputes it: a hand-edited model does not
  load.
- **Closed vocabularies live in the model types**, so the importer's stage 2 and 3 check against them:
  `kind` (law, procedure, optimization, fit, rating), `tool` (APP, ATM, GEO, AB, AVL, OPT, KAT, APC),
  `role`, `type`, the `when` terms, `on_violation`, `cost` and **`unit`** (the canon's symbols after
  normalisation, `—` folded into `1`).
- **The model checks its own structural integrity** (a fixture or a file that breaks it does not load):
  every reference resolves; every application binds every input and produces every output (`null` =
  unexposed); a precondition names an input, a postcondition an output; `worlds` (≥ 2, unique, snake_case)
  exactly with `uncertainty: interval`; `given` slugs are bound by their application, role input/target,
  and have no entry in `defaults`; `positive` and `at_most` only on input/target scalars, `positive` with an `at_most` > 0, and a default
  is > 0 for a `positive` quantity and not above `at_most`; `variables` exactly with `embeds`;
  `embeds` ⊆ `embeds_closure` and every closure item resolves. **Cross-formula rules stay with the
  importer** (ch. 8.6): one producer per quantity, unit consistency, closure correctness and acyclicity,
  cost derivation, and the two-stage approval (#1251): a quantity's `data:` sources (`<kind>:<location>`, five closed kinds) belong to quantities no formula produces and their locations are looked up in the repository files (`importer/data_sources.py`); stage 2 is derived in `importer/approval.py` and reported in `IMPORT_REPORT.md`. The implicit application is written out with id `default`.
- **The embeds closure** is a field of each embedder, `embeds_closure`: the sorted, de-duplicated items
  reachable through `embeds` (the direct ones included), computed by the importer.
- **Loader** (`canon/load.py`): version pre-check, Pydantic validation (the JSON Schema is generated from
  the same types; `jsonschema` is a test dependency only, used to validate fixtures against the committed
  schema), and — once a registry exists — that every registered implementation and check has its slug and
  id in the model (ch. 8.6).
- **`values` against the canon** — `unknown_quantity`, `not_an_input`, `non_positive_value`, `value_above_maximum` (ch. 8.11) —
  are `validate.validate_values(values, model)`, built with the model types (unit 6), called next to
  `validate_aircraft` in step 1.

Rules:
- **All or nothing.** Any failure in stages 1–3 writes nothing. The importer lists the findings with file,
  field and message; they are fixed in the canon document, not in the model.
- **The model is never edited by hand.** It is only produced by the importer, so model and document cannot
  drift apart unnoticed.
- **Idempotent.** Importing the same canon document twice yields a byte-identical model.
- **`--check`** runs stages 1–3 in memory, writes nothing, needs no git, and compares the result with the
  committed model by `content_hash`, `schema_version` and `importer_version`. A finding **or** a mismatch exits 1, and the CI step **fails the build**: the
  shipped model is the kernel's own artefact (ch. 8.4), so a canon change re-imports the model in the same
  change. Canon authors run it instead of the structural part of `check_canon.py`.
- **Vocabulary drift.** The canon README defines the `when` vocabulary and the quantity types; the model's
  Literals copy them. An importer test reads those two README tables and fails when they differ from the
  Literals, so the two cannot drift apart unnoticed.
- **A breaking change** in the diff requires the affected implementations and golden values to be updated in
  the same change set (the traceability test, Q11, enforces it).
- **Schema version.** `canon_model.json` carries the schema version. The kernel refuses to load a model with
  an unknown schema version (`internal`, escalate).
- **Several canons.** The calculation canon and, later, the sizing canon (K31) are imported into separate
  namespaces of the same model format.

### 8.10 Asynchronous API and concurrency

The kernel behaves like an asynchronous Python API: `compute()` is a coroutine, it never blocks the
caller's event loop, it can be cancelled, and it limits its own resource use.

- **Non-blocking.** All heavy work runs off the event loop:
  - CPU-bound solver work (AeroBuildup, NeuralFoil, IPOPT via `asb.Opti`) runs in **worker processes**
    (`max_workers` slots, each a single-process `ProcessPoolExecutor`, #1336). The
    spawn context mirrors `app/services/cad_service.py`, because CasADi/IPOPT and numpy do not reliably
    release the GIL.
  - AVL runs as a plain `subprocess.Popen` (pipes, `start_new_session=True`); its `communicate()` runs in a
    thread pool the runtime owns. There is no asyncio subprocess transport (#1188: cancelling asyncio's
    start task can hang the shutdown forever, CPython gh-103847, not fixed for 3.11/3.12).
  - Formula code itself runs on the loop; it is cheap by contract (ch. 8.12). Only the solver adapters
    leave the loop. There is no size threshold.
- **Concurrency from the graph.** Independent nodes of the subtree and world assignments (A11) run
  concurrently (`asyncio.TaskGroup`). The dependency graph decides what may run in parallel, never the
  formula code.
- **Bounded.** Execution resources are never global. The kernel always **owns** its worker processes (maintainer
  D12, 2026-10-16: no injected executor; restorable from `a2825d72` if the app ever needs one):
  - The **stateless `compute()`** takes two optional keyword arguments, `max_workers=` and
    `max_concurrency=` (default `os.cpu_count()` each; `api.py`). The limit counts concurrent **solver calls** (pool tasks and AVL subprocesses); graph
    nodes waiting on them cost nothing. It creates its workers on the first solver call and shuts them down
    before returning, so it stays free of state (Q20); its model functions live only as long as the call.
    Spawning costs about a second; callers that compute often use `CachedKernel`.
  - **`CachedKernel`** owns one `SolverRuntime` — its workers, their model functions and one limit — for
    its lifetime (#1336, `api.py`). It is created lazily on the first compute and closed by `async with`
    or `aclose()`; the keywords `max_models_per_worker` (default `aero_model.MAX_MODELS_PER_WORKER` = 2),
    `max_workers` and `max_concurrency` are passed at construction. The app runs both its cached and its
    fresh compute on 4 workers and 4 concurrent solver calls (`canon_service.KERNEL_WORKERS`, maintainer
    2026-11-01: the machine must stay responsive), so its model functions take at most about 2.2 GB. The app closes its process-wide
    facade on shutdown, on the facade's own kernel loop (`canon_service.close_kernel`, called from the
    FastAPI lifespan in `app/main.py`).
  - **Worker slots and model affinity** (#1336, `runtime.SolverRuntime._choose`). A plain pool cannot send
    a job to a chosen worker, so a repeat would land on any worker and every worker would build its own
    copy of a model function. The runtime therefore has `max_workers` slots, each one process, created on
    the slot's first job. A request that carries a `model_key` (`runtime.RoutedRequest`: the Opti
    requests) is routed by a parent-side mirror of each worker's model LRU: an idle worker believed to hold
    the key; else an idle running worker with room; else a new one; else the idle worker used least
    recently (its oldest function makes room). A job without a key takes the idle running worker used
    least recently, or a new one. Routing is a guess: a wrong one (a busy holder, a failed build) costs a
    build, never a value and never a wait.
  - **The worker's model cache** (`aero_model.ModelCache`) is process-local and bounded to
    `max_models_per_worker` functions, least recently used out. The runtime installs it in the worker
    process with the worker's first job (`runtime._run_in_slot`; the pool initializer stays
    `silence_worker_logging`), so the parent process never holds a function or any state of that module.
  - **Memory bound.** A built function holds about **280 MB RSS** (BRYAN and CHEKKER, NeuralFoil `xlarge`,
    2026-10-31), and an IPOPT solve through it adds another 200–300 MB while it lives. The model memory of
    a runtime is at most `max_workers × max_models_per_worker × ~280 MB`, plus the solves in flight: with
    the app's settings (`canon_service.KERNEL_MODELS_PER_WORKER` = 2, `max_workers` = `os.cpu_count()`)
    about 0.56 GB per worker. Serialising a function costs 433 MB and 1.4 s each way, so one is never
    shipped between processes.
  - **Submissions are gated** by a second semaphore equal to the number of worker slots; a permit is
    returned only when the worker's job has really ended (also one whose caller was cancelled), so every
    submitted job finds an idle worker and nothing waits in a pool's own call queue.
  - **Closing.** Once `aclose()` has begun, the runtime refuses work: a call not yet running in a worker
    fails with `RuntimeError("… closed")`, never with a `CancelledError` nobody asked for, and no new worker is
    ever created; no call starts after closing began. `aclose()` drains this runtime's running jobs off the
    loop, then shuts every worker down in `asyncio.to_thread` (waiting for the processes, cancelling what is
    pending): when it returns, no work of this runtime is running.
  - **Threads for AVL.** The runtime also owns one `ThreadPoolExecutor` (`max_workers = max_concurrency`)
    for the subprocesses' `communicate()`, created with the runtime and shut down in `aclose()`; the loop's
    default executor is never used.
  - Nothing starts at import. Resources are not results: they never change a value.
- **Cancellation.**
  - Cancelling the `compute()` task cancels all child tasks.
  - It kills running AVL subprocesses (their whole process group) and removes their temporary directories.
    The spawn is synchronous, so there is no start to interrupt. On a cancel or timeout the kernel sends
    `SIGKILL` to the group (`os.killpg`), then waits a bounded 5 s for `communicate()` to reap the child,
    ignoring further cancels during that wait only, and re-raises. Past the bound, one `WARNING`
    `process not reaped (<tool>)` (ADR 0020); the stuck `communicate()` thread then holds one slot of the
    runtime's thread pool for the rest of its life, and `aclose()` still returns (`shutdown(wait=False)`),
    but if a descendant escaped the process group, interpreter exit waits until it exits, because
    `concurrent.futures` joins its workers at exit (AVL forks nothing: rare, accepted). The pid-reuse race between exit and `killpg` is not closed
    (no `WNOWAIT`; KISS).
  - Work already running in a worker is allowed to finish but its result is discarded, because
    pool workers cannot be interrupted safely. The cancelled caller's concurrency slot is free at once; the
    worker takes no other job until it has finished, and then keeps its model functions (it is reused, not
    replaced).
  - **A dead worker** (`BrokenProcessPool`, logged at `WARNING`) discards only its own slot and the mirror
    of its model cache, before the slot is free again; the other workers and their functions stay, and the
    slot's next job starts a fresh process.
  - `asyncio.CancelledError` is always re-raised, never turned into a result.
- **Time budget** (built with the solver path, #1201). `ComputeRequest.time_budget_s` (default `None` = no budget) is one wall-clock budget for
  the whole request, enforced with `asyncio.timeout` around the graph run. A budget that is not a finite number > 0 is an
  input error (`non_finite_number` / `non_positive_value`, `input_path` `request.time_budget_s`). Quantities still open when it expires, and
  those waiting for them, get `error.category = timeout`; quantities already finished are returned, also when their
  layer did not complete. The running tasks are cancelled; pool jobs finish and are discarded.
- **Cache under concurrency (`CachedKernel` only).** The cache is used from one event loop only, so it needs no lock. **In-flight
  deduplication**: when two concurrent requests need the same key, the second awaits the first one's future
  instead of computing it again; a run that is not stored is recomputed by each waiter (ch. 8.4).
- **No hidden loop.** The kernel never calls `asyncio.run`, never creates or closes the caller's loop and
  keeps no loop-bound global state. It works inside FastAPI, in pytest-asyncio and in plain
  `asyncio.run(compute(...))` from scripts.
- **Not in v1: `compute_iter()`** (maintainer, 2026-10-14). An async generator yielding each
  `QuantityResult` as soon as it is final can be added later without changing `compute()`; first the canon
  is built and checked against real calculations.

### 8.11 Input and request

**Everything is pushed** (maintainer D14, 2026-10-16): *the kernel is given all the data it needs, then it
computes; if something is missing, that was the caller's mistake or intent.* There is no runtime callback out
of the kernel of any kind — no provider, no lookup, no database access, no file read.

```python
class AircraftInput(BaseModel):  # extra="forbid"
    airplane: AirplaneGeometry  # docs/geometry-format/airplane-geometry.schema.json
    components: Components | None = None  # the fitted components, a contract of its own (below)
    values: dict[str, float]  # canon slug → value in the quantity's canon unit


class ComputeRequest(BaseModel):
    quantities: list[str]  # canon quantity slugs, not formula slugs
    include_long_runs: bool = False  # ch. 8.7
    # time_budget_s: added with the solver path (ch. 8.10)
```

`AircraftInput` and `ComputeRequest` are pure data with a JSON form and a JSON Schema.

**`Components` — the fitted parts, pushed** (D14). The app resolves the parts fitted to the aircraft from
its component tree and catalogue and passes them as data; selecting a part from the catalogue is the app's
(or a later design canon's), never the kernel's. Rules:
1. **A contract of its own**, separate from the geometry format (which has no components, D11), with its own
   JSON Schema and `schema_version`; the kernel accepts only the version it was built for.
2. **The full measured propeller table**: the fitted propeller's diameter plus `C_T(J)` **and** `C_P(J)`
   for **every** RPM block of the APC data, because the propeller speed is a solver variable (torque
   balance, the thrust optimisers) and is interpolated across blocks; never a single reduced curve.
3. **Absence survives the push**: a value the catalogue does not have (e.g. the motor resistance `R_m`,
   #1149) arrives **absent**, never filled, estimated or defaulted by the app. Route selection by data
   (`optional:`, Q-PT-6) and the warning that declares the route depend on it (ADR 0020).
4. **The cache key comes from the input only**: the components are direct input values of the nodes that
   read them (ch. 8.4); no provider hash exists.
5. **KAT and APC are plain input reads** (ch. 8.8): `airplane-components` and `propeller-table-lookup` read
   `AircraftInput.components` as `airplane-geometry` reads the geometry.
The canon quantity `airplane` (type `airplane`) is **geometry only**: `AircraftInput.airplane`. The fitted
parts are the separate canon input quantity **`components`** (type `components`, S15, on the canon's main
since `84599128`), bound to `AircraftInput.components`; only the formulas that read parts bind it, so a
change of parts expires only their subtree (A1). A missing `components` is the ordinary `missing_input` of
that one quantity (ch. 8.11, 8.13), `input_path` `components`. The field list is defined with the first KAT
formula, `airplane-components` (gh-1397), `schema_version` 1, was extended by `propeller-table-lookup` (gh-1411) to `schema_version` 2 and by the spar capacity (gh-1427) to `schema_version` 3, in `components.py`; the names and units are the
catalogue's, a field with `?` may be absent:

```
Components { schema_version: 3, motor?: Motor, battery?: Battery, propeller?: Propeller, materials?: {key: Material} }
Material   { name, bending_strength_pa?, source? }                                         # Pa, free text
Motor      { kv_rpm_per_volt, max_power_w?, io_no_load_a?, rm_ohm?, efficiency_pct? }   # rpm/V, W, A, ohm, %
Battery    { capacity_mah, cells, mass_g?, c_rate?, cell_voltage_v?, chemistry? }       # mAh, 1, g, 1/h, V, enum
Propeller  { diameter_in, table?: PropellerTable }                                      # inch
PropellerTable { blocks: [RpmBlock] }      RpmBlock { rpm, j: [..], ct: [..], cp: [..] }  # rpm, 1, 1, 1
```

The fields the catalogue requires are required; the others stay optional (absence survives, rule 3). The
propeller's performance table (APC's PER3 data, every rpm block) came with `propeller-table-lookup` and
`schema_version` 2: the caller pushes it, the kernel reads no file, and an absent table is `missing_input`
naming `components.propeller.table`. `validate.py`
reports a non-finite number, a number <= 0 (the no-load current may be 0) and an efficiency above 100 % at
`components.<part>.<field>`; an absent field is no finding. The table is checked at the input (rules `components-propeller-table-shape` and `-ordered`): at least one block, at least two points per block with `j`, `ct`, `cp` of one length (`malformed_table`), `rpm` > 0 and strictly increasing, `j` >= 0 and strictly increasing within a block (`table_not_increasing`). The engine carries the type like the geometry
(`_CARRIED_TYPES`); the components are a direct input of the nodes that read them and enter their cache key by
their JSON form. A quantity of type `components` in `values` is `not_an_input`.

**The materials table** (`schema_version` 3, gh-1427). A material's key is a plain name that the spars of the
geometry refer to (`spare_list[i].material`), never a storage id (ADR 0019). `bending_strength_pa` is the
**published breaking strength in bending** as its source states it: no safety, resistance or knock-down factor is
folded in anywhere (maintainer, 2026-11-19), and the kernel applies none; an already reduced allowable must not
be pushed. It is absent where the catalogue has none, never defaulted or estimated; `source` travels with it. No
density is carried: nothing reads one (ADR 0021). Version handling follows the rule of this contract: **an older
document is refused** (`schema_version` 1 or 2 names the contract and the version), and it is re-pushed with the
number raised, since version 3 only adds the optional `materials`. `validate.py` reports a strength <= 0 at
`components.materials["<key>"].bending_strength_pa` (`non_positive_value`, rule `components-positive-numbers`).

**The spar capacity** (`spar_capacity.py`, gh-1427; unreachable until its reader `spar-break-load-factor`, gh-1429,
ADR 0021). `bending_capacity(wing, y, materials)` returns a **typed outcome**: `BendingCapacity` (a value),
`NoSparAtStation`, or `CapacityUnknown` (the front spar is present but has no section), so that a caller cannot
treat "unknown" as "skip"; a station outside the half span or not a number is the error `station_outside_wing`.
The front spar alone bends the wing (BR-W16): at a station it is the spar with the smallest
`spare_position_factor` among those **present** there (a spar ended by `spare_start`/`spare_length` is not
present); a present front spar without a section makes the capacity unknown, the rear spar never stands in for
it; several spars present need distinct finite positions (`front_spar_not_determinable`, rule
`spar-front-determinable`). A segment's `section` is the smallest the spar has within it and is held constant; a
spar continued over several segments is read from the entry of the segment that owns the station; the extent
follows the creator's construction (`VaseModeWingCreator.py:807-819`), and a partial extent in the chained modes
`follow` / `*_backward` is `spar_extent_not_determinable`. Whether a spar's material key resolves, and whether the
material has a strength, is decided only here (`spar_material_missing`, `spar_material_unknown`,
`spar_material_without_strength`, rule `spar-capacity-material`), so a missing material never aborts a quantity
that does not need it. `validate.py` checks the section (`invalid_spar_section`, rule `spar-section-admissible`)
and the extent fields it now reads (`invalid_spar_extent`, rule `spar-extent-admissible`).

**An absent catalogue value is returned as absent** (maintainer 2026-12-25, gh-1575, superseding the
complete-data rule of gh-1397). `airplane-components` reads each optional field on its own: an output read
from a field the part does not carry is `Absent` naming `components.<part>.<field>` (`e_bat` and `u_bat` name
the cell voltage, `i_bat_max` the C-rate), the other outputs keep their values (ch. 8.5, absent outputs). A
missing **part** (motor, battery or propeller), whose required fields are then absent too, still fails the
formula with `missing_input` naming the part. The read substitutes nothing: a default is taken only by the
formula that uses the value, through `ctx.default` (below). In slice 1 the only such default is the motor
efficiency of route A and, from slice 3, the nominal cell voltage, a **keyed** default (`keyed_by: chemistry`,
`by_key`: the value per chemistry; `ctx.default(parameter, key=...)`; a battery with no chemistry takes the
plain `value`), taken by the readers of the pack voltage and of the rated energy; the default `I_0` is a later slice.

**Binding of canon input quantities to the input:**
- **Units.** A value is given, and a result returned, in the unit the canon model declares for the
  quantity — SI-coherent, with the canon's declared exceptions: angles in `deg` (and `deg/s`), energy in
  `Wh`, the battery charge in `mAh` and its C-rate in `1/h`, the motor constant in `rpm/V`. The kernel converts none of them; a formula converts internally
  where a tool needs radians or SI base units.
- **What `values` may hold.** Only slugs of **scalar** canon quantities with `role: input` or `role:
  target`. An unknown slug is an `input_errors` entry, code `unknown_quantity`; a slug of a derived or
  output quantity (no override of a computed value), or of a non-scalar input (`airplane`, which arrives as
  `AircraftInput.airplane`), is `not_an_input` — "not an input of `values`", the message naming where the
  quantity comes from instead; both with `input_path = values.<slug>`.
- **What a request may name.** Only quantities with `role: derived` or `output`. An unknown slug is, per
  quantity, `error` / `invalid_input` / `unknown_quantity`; an input or target slug is `not_requestable`
  (its value is the caller's own); the rest of the request is computed.
- The quantity `airplane` (type `airplane`) is `AircraftInput.airplane`.
- Every other quantity with `role: input` or `role: target` is `AircraftInput.values[<slug>]`. Today these
  are `aircraft-mass`, `centre-of-gravity-measured`, `altitude`, `flight-speed`, `angle-of-attack`, `load-factor`,
  `gravity`, the control-device angles (`flap-deflection-takeoff` /
  `-landing`, `aileron-deflection`, `elevator-deflection-up` / `-down`, `crow-flap-deflection` /
  `crow-aileron-deflection`; deg, geometry sign convention, no default) and the `*-target` quantities. Assumptions are values like any
  other (R1); whether a value is assumed or measured is not the kernel's concern.
- **The frame of position quantities** (#1203): `neutral-point` and `centre-of-gravity-measured` are x coordinates in
  the geometry frame of `airplane`, x aft positive, in metres. The app's own CG field follows in #1209.
- **Kernel configuration** (maintainer, 2026-10-26, #1299). The numeric tolerances of the kernel's self-checks are
  `config.yaml` in the canon root, imported into `namespaces.calc.config` (closed keys, `KernelConfig`) and read
  through `aero_kernel/config.py`. Not overridable by the caller; part of the model hash and so of the build digest;
  reported as solver settings. `AvlAdapter` and the `rules` it shares with the engine (`Solvers.rules`) hold the
  overridable domain limits.
- **Validation rules** (maintainer, 2026-10-25, #1260). A requirement on the input data or a limit of a tool is a
  canon rule in `rules.yaml` (README, "Validation rules"); its thresholds are parameters, not literals. The
  importer carries them into `namespaces.calc.rules`. `aero_kernel/rules.py` resolves a threshold for one call
  (the canon value, or the caller's `AircraftInput.rule_overrides`) and remembers what it handed out;
  `provenance.rules_used` declares it. The geometry rules run once in `validate_aircraft`, on every path.
  A model that lacks a rule the kernel reads is a defect (`KeyError`), never a silent skip.
- **Defaults** (maintainer, 2026-10-17, S5). A missing value is computed with its **default**, and the
  caller can set or override every value. Defaults are never hard-coded and never in a quantity entry:
  - **One settings file in the canon document**, `_reversa_sdd/calculations/canon/defaults.yaml`: a mapping
    `<quantity slug>: {value, unit, basis, source, regime}` — `value` in the quantity's canon unit, `basis` what kind of value it is (`definition`, `standard`, `sourced`, `convention` or `start`; a `convention` is a chosen value without a published source, adopted on the maintainer's word, #1219; a `start` is a starting value the designer is expected to change, #1258), `source` the citation,
    `regime` the RC/UAV check (ADR 0028: why the value holds for chord Re 3·10⁴–1·10⁶ and Mach ≤ 0.3, or
    that it is regime-independent, e.g. standard gravity). The quantity entries carry no `default:` field.
  - **The importer** validates it (stage 3: every slug exists, has role `input` or `target` and type
    `scalar`; `value` finite, for a `positive` quantity > 0 and not above its `at_most`; `basis` one of the five terms, `source` and `regime` non-empty; no slug
    twice) and writes it **into the one model artefact**, `canon_model.json`, as
    `namespaces.calc.defaults: {<slug>: {value, unit, basis, source, regime}}`. There is no second file and no
    second loader: the defaults load, hash and check with the model (`content_hash`, the build digest,
    `importer --check`), and the model's own validators cover them (ch. 8.9).
  - **When a default counts as taken:** a node whose implementation is actually **called** binds a supplied
    input or target that has no value but a default (an absent `optional:` parameter with a default takes
    the default, not `None`). A node that stops at rows 1–7 of ch. 8.13 — not applicable, an error, or
    skipped — takes none: provenance never claims a default for a result whose formula was not called. A
    called formula that then fails still took it (it may be the cause of the failure, ADR 0020).
  - **Defaults of catalogue reads** (gh-1575). A derived quantity read from a catalogue field
    (`data: component:…`) may have a default as well (`motor-efficiency` 0.75, #1290). The read returns
    the value absent; the engine **offers** the default to a reader that lists the parameter in
    `optional:`, and the reader takes it with `ctx.default(<parameter>)` only on the route that uses the
    value (route A of the drive train; route B does not read the efficiency and claims nothing). A take is
    in `provenance.defaults_used`, logged like every default, stored with the node's cache entry so that a
    hit declares it again, and declared by the `notice` `catalogue_default_used` (`detail`: `datum`,
    `quantity`, `value`, `unit`, `source`; ADR 0020, ADR 0028).
  - **Reporting.** Every default taken is in `provenance.defaults_used` (`{slug, value, unit, source}`,
    sorted by display slug) and
    logged once per call at `INFO` (ch. 8.14). A **target** default additionally gives the `notice`
    warning `default_target_used` (`origin` = the target slug), inherited by every quantity that reads it
    (ch. 8.2); a physical-constant default (`role: input`, e.g. `gravity`) gives none.
  - **ADR 0020.** A target default stands in for a decision the designer did not make, so it is a
    substitution; the `notice` warning declares it (domain practice, because it is sourced and
    regime-checked). A constant's default is the constant's value, not a substitution, so the provenance
    entry is its declaration. The log level is not the declaration: ADR 0020 asks for the result warning,
    which exists; `INFO` only keeps the operator log free of design choices.
  Without a default, the quantities that need it get `invalid_input`, code `missing_input`, with
  `input_path = values.<slug>`; the rest of the request is computed. **Exception:** an application whose
  `given` names the missing slug does not exist, so its outputs are `not_applicable`, code `not_given`
  (ch. 8.5); an application that reads the same slug without `given` still gets `missing_input`. A
  parameter listed in `optional:` receives `None` instead (ch. 8.5). The same holds for the absent output
  of a catalogue read, with the datum as `input_path` (ch. 8.5).
- **The passed mass always wins** (maintainer, 2026-10-14). Mass comes only from
  `values["aircraft-mass"]`; the geometry's `total_mass_kg` is not used. Otherwise no "what if?"
  calculation at a different mass would be possible. If both are set and differ, the call is **not**
  aborted, but a warning is issued: code `conflicting_mass`, severity `notice`, `origin` =
  `aircraft-mass`, message with both values. Like every warning it is inherited by all quantities whose
  subtree reads the mass (ch. 8.2).
- **Airfoils are inline.** The kernel loads nothing on its own (ch. 8.8), so `airfoil` in
  `AirplaneGeometry` is a NACA designation or inline coordinates. A file path is `invalid_input`, code
  `unresolved_airfoil`; resolving paths is the caller's job (the test fleet uses a test helper).

**Units.** The format is metres and degrees (AIRPLANE-GEOMETRY.md §2); the spar fields `spare_*` are
**metres** in the format (millimetres only in the app's database, which the kernel never sees). The
format's real millimetre fields are `hinge_spacing`, `side_spacing_root` / `side_spacing_tip`,
`turbulator.height_mm` and every field of `servo`. Parsing `AirplaneGeometry` converts exactly these to
metres: the JSON key stays the format's (alias), the Python attribute carries the SI unit in its name
(`height_mm` → `height_m`, `hinge_spacing` → `hinge_spacing_m`); the format key is a `validation_alias` only, so a dumped
model has SI keys that a re-parse rejects (`extra="forbid"`) instead of scaling a second time. That validator is the only place where
units are converted; after parsing everything is SI. `AirplaneGeometry` mirrors the format's JSON Schema
(`docs/geometry-format/airplane-geometry.schema.json`); a test checks that every schema field is
accepted.

**Input models carry types, not physics.** `AircraftInput`, `AirplaneGeometry` and `ComputeRequest`
declare structure and types only: `extra="forbid"`, required vs optional, enums, strict numbers (a `bool`
or a string where a number belongs is a `ValidationError`). They carry **no physical constraint** — no
`gt=0`, no `allow_inf_nan=False`, no minimum section count — because physically inadmissible but
well-typed input must come back as `input_errors` with an `input_path` (ch. 8.1), produced by
`validate.py`, not raised. Result and canon-model types are the opposite: their invariants live in the
model (ch. 8.3).

**Validation (step 1, physical admissibility only).** `validate.validate_aircraft(aircraft: AircraftInput) ->
Validation` returns `errors` (`KernelError`s of category `invalid_input`, all of them, not the first) and
`warnings` (input facts the engine attaches to every dependent: `conflicting_mass`, origin
`aircraft-mass`; `geometry_deflection_ignored`, origin `airplane`; `fuselage_section_equivalent`, origin
`airplane`, once per fuselage section with `n_lower` different from `n`, which the ASB conversion maps to the
symmetric section of equal cross-section area, `superellipse.equivalent_exponent`, #1307; for an admissible
input with canopies `canopy_merged_into_fuselage`, `canopy_merge_exponent_clamped` and `canopy_off_centre`, origin
`airplane`, from `solver_bodies.merged_bodies`, #1355; with spinners `spinner_merged_into_body` and
`spinner_merge_exponent_clamped`, origin `airplane`, from the same producer, #1375; `fuselage_axis_straightened`, origin `airplane`, from
`body_axis.aerobuildup_bodies`, #1358). It needs no canon model but the kernel configuration's area tolerance; the checks
of `values` slugs against the canon (`unknown_quantity`, `not_an_input`) are a second function added with
the canon loader, not a stub now (ADR 0021). **A rule exists only for a field the kernel reads**;
CAD-only fields (`number_interpolation_points`, servo geometry, step paths) are not validated. One rule,
one code, one test:

| code | rule |
|---|---|
| `non_finite_number` | NaN or ±inf anywhere in the geometry fields the kernel reads or in `values` (exact leaf path, tuple elements as `[i]`) |
| `non_positive_length` | a chord ≤ 0; a fuselage semi-axis `a`, `b` < 0 at the first or last section, ≤ 0 at an interior section (a lofted fuselage closes to a point or a line at its ends; team-lead 2026-10-22, BRYAN nose/tail points); a wing whose span — the summed Euclidean length of its `xyz_le` chain — is 0 (path: its `x_secs`) |
| `non_positive_exponent` | a fuselage super-ellipse exponent `n` or `n_lower` ≤ 0 |
| `non_positive_thickness` | an airfoil of thickness ≤ 0 (inline contour, or NACA thickness digits `00`) |
| `too_few_sections` | a wing or a fuselage with fewer than two `x_secs` |
| `duplicate_section` | two adjacent sections of a wing at one spanwise station: the same y and z of the leading edge (a section of zero span, NaN in AeroBuildup; #1342); `input_path` the second one |
| `invalid_fuselage_contour` | a fuselage section's `contour` (format 7.1b, #1349: the full outline as a closed loop, the closing segment implicit) with fewer than `fuselage-contour.min_contour_points` (3) points, a repeated consecutive point (last to first included), two segments that cross or touch other than at a shared vertex, or a signed area ≤ 0 (not counter-clockwise with y right, z up); or a degenerate contour (a point, or all points exactly collinear) at a section other than the first or the last, where it would pinch the body (at the ends it is admissible and the polygon rules do not apply). `input_path` the point (`…contour[i]`) or the contour. Checked only on finite points (the walk reports the others). The kernel reads the contour for this check only; no solver reads it, and it is not compared with the a/b fit (the contour exists because the fit deviates; maintainer 2026-11-04) |
| `inconsistent_fuselage_contours` | a fuselage in which some sections have a `contour` and others none, or the contours differ in point count (the loft joins point i to point i); one finding per section that differs from the first section with a contour, `input_path` its `contour` |
| `invalid_body_attachment` | a body's `attached_to` (#1355, rule `body-attachment`) that names the body itself, a name that is not a body of the aircraft, or a body whose `attached_to` chain leads back to it (one finding per body in the cycle); or a body of `role` `canopy` without `attached_to`, or attached to another canopy; or a body of `role` `spinner` (#1375) without `attached_to`, or attached to a canopy or a spinner. `input_path` the body's `attached_to`. The role is the writer's, never inferred from a name |
| `canopy_outside_parent` | a section of a `canopy` whose `xyz[0]` lies ahead of the first or behind the last `xyz[0]` of the body it is `attached_to` (ends included, no tolerance); compared only when both bodies have at least `minimum-sections.min_sections` sections with finite positions. `input_path` the section's `xyz[0]`. The solvers see each canopy merged into its parent (rule `canopy-merge`, #1355 slice 2) |
| `spinner_not_adjoining_parent` | a `spinner` (#1375, rule `body-attachment`) that adjoins neither end of the body it is `attached_to`: neither its largest `xyz[0]` equals the parent's smallest (tractor) nor its smallest the parent's largest (pusher), exactly, no tolerance; compared only when both bodies have at least `minimum-sections.min_sections` sections with finite positions. `input_path` the `xyz[0]` of the spinner section that should lie at the joint (its rearmost when the spinner is nearer the parent's front, else its foremost). The solvers see each spinner merged into its parent (rule `spinner-merge`) |
| `invalid_airfoil_contour` | inline coordinates with fewer than 3 points, or whose first and last point do not both lie at the contour's largest `x` (a blunt trailing edge is allowed; no tolerance is invented) |
| `unresolved_airfoil` | an airfoil string that is not a NACA 4-digit designation (`^naca\d{4}$`, case-insensitive, no spaces): the only kind a solver builds without loading data; a 5-digit or 6-series section is passed inline |
| `segment_on_last_section` | the last `x_sec` carries a `trailing_edge_device`, `spare_list` or `turbulator`: there is no segment for it, so the kernel would silently drop it |
| `flaperon_with_flap_or_aileron` | a device of role `flaperon` together with a device of role `flap`, `aileron` or `elevon` anywhere in the airplane: the flaperon is the mix of both, so the set is meaningless |
| `control_surface_without_device` | a `control_surface` without the `trailing_edge_device` it is a projection of: its role would be unknown |
| `missing_surface_type` | a wing without its `surface_type` (D9: required, never inferred) |
| `implausible_hinge_position` | a `rel_chord_root` / `rel_chord_tip` below the rule `hinge-position-plausible`'s `min_hinge_fraction` (−5): a negative value is an axis ahead of the leading edge (format version 6, gh-1544), further ahead it is a degenerate section; the rule is read only for a negative value; `input_path` the field |
| `invalid_spar_extent` | a spar's `spare_start` < 0, `spare_length` <= 0, `spare_position_factor` outside [0, 1], or a zero `spare_vector` (rule `spar-extent-admissible`); non-finite values are `non_finite_number`; `input_path` the field |
| `invalid_spar_section` | a spar `section` (format version 3, rule `spar-section-admissible`) with a dimension <= 0, a tube wall of at least half the outer diameter, or a capped flange of at least half the height; `input_path` the section |
| `main_wing_count` | not exactly one wing of `surface_type` `main_wing` |

`values` are checked here for finiteness only. **Their admissibility comes from the canon model, never
from a slug written in code:** a quantity entry may declare `positive: true` (strictly > 0 by definition —
a mass, a density, gravity; a fact, not a design judgement, A10), and the canon-loader unit checks every
supplied value of such a quantity, code `non_positive_value`, `input_path = values.<slug>`, together with
`unknown_quantity` and `not_an_input`. A quantity may also declare `at_most: <number>` (an efficiency is at
most 1); a supplied value above it is `value_above_maximum`, same path. `validate_aircraft` names no quantity slug except in the two
input-fact warnings, whose origins §8.11 fixes (`aircraft-mass`, `airplane`). A dict key is the identity of a wing or fuselage (paths use
it); a differing `name` is a label and no finding. The geometry's `total_mass_kg` is never used, so only its
finiteness is checked. `detail` carries `{"value": …}`: the number, or `"nan"` / `"inf"` / `"-inf"` as a
string (free JSON fields stay finite, ch. 8.3). Findings come section by section in document order (within a section in rule order), then `values` by
slug.

The kernel never reads `control_surface` (a derived projection; role and hinge come from the device,
angles from `values`), so a disagreement between the two is no finding. From a `trailing_edge_device` it
reads exactly `role`, `rel_chord_root`, `rel_chord_tip` (the hinge line), `symmetric`, `mix_gain_primary`,
`mix_gain_secondary` (AVL mixing of dual roles), and `deflection_deg` only to report it ignored; its span is
the segment it sits on. Every other device field is unread and not validated.

`input_path` is a path into `AircraftInput`: attribute names joined by `.`, list indices as `[i]`, dict
keys as `["…"]` with JSON string escaping (`airplane.wings["Main wing"].x_secs[2].chord`), except that a
`values` key matching the slug pattern is written dotted (`values.aircraft-mass`) and any other `values`
key bracketed. Paths use the **format's** field names (the JSON keys, e.g. `hinge_spacing`), not the SI
attribute names, so the caller can find the field in its document. Regime is not validated (ch. 8.2).

**Control devices are angles; stops are not limits** (maintainer, 2026-10-14). For **every** control device
— flap, aileron, elevator, rudder, crow — the canon works with deflection **angles in degrees**, given as
design inputs (`flap-deflection-landing`, `aileron-deflection`, `elevator-deflection-up`, the full-crow
angles, …) or solved for as results
(`aileron-deflection-required-approach`); never with a fraction or percentage of a stop. The geometry's
`positive_deflection_deg` / `negative_deflection_deg` are the designer's construction data, possibly a
first draft; the canon is used to find out which stop a wanted performance needs. The kernel therefore
**never reads, checks, clamps or warns** about a stop — not in validation, not in a formula, not in an
adapter — and `not_applicable` never follows from a stop. A deflection value is only validated for being
finite. **No fixed angle range bounds a deflection** (D6, 2026-10-14): a number would be invented, since
neither tool documents one. What remains is per method world (ch. 8.13):
- **A method that saturates** (AeroBuildup: clean airfoil at `α_eff = α + τ·δ`, no flap separation) is
  searched upward from 0 until its result stops increasing. That computed maximum is the method's own
  limit; a target above it is `target_above_method_maximum` (ch. 8.1) in that world — never a clipped
  angle (ADR 0020), never a judgement (A10).
- **A linear method** (AVL, linear in δ) is solved directly; it always has a solution.
- Everything else is a **warning carrying values**, no pass/fail: tool validity conditions from the adapter
  (ch. 8.8) and labelled reference points the entry cites (Sadraey §12.4.3, separation onset about
  20–25°, transport/GA, not checked at model Reynolds numbers; ADR 0028).

**The geometry's current deflections are not read either** (2026-10-15). `deflection_deg` on a
trailing-edge device and `deflection` on its `control_surface` are the state an editor last computed in,
not a design input. The kernel's aircraft is the geometry with **every control device at 0°**; a
configuration or a formula sets the angles it needs from `values` (`flap-deflection-landing`,
`aileron-deflection`, …) or solves for them (trim, `aileron-deflection-required-*`). `values` always
wins, as with the mass: a non-zero geometry deflection is ignored and reported once per device as a
`notice` warning `geometry_deflection_ignored` (`origin` = `airplane`, `detail` = device and angle),
inherited like `conflicting_mass`. From the device the kernel reads its **role** (which surface acts as
flap, aileron, elevon, …), its hinge geometry and its span, never an angle.

**Requests name quantities.** A formula with several outputs runs once per application and world; each
requested output is its own `QuantityResult`. Requesting two outputs of the same formula calls it once.

### 8.12 Formula implementation contract

```python
@formula("stall-speed")
async def stall_speed(x: Inputs, ctx: Context) -> dict[str, Value]:
    stall = await ctx.solvers.opti.stall(x["airplane"], ...)  # leaves the loop
    ...
    return {"stall_speed": v_s, "cl_max": cl_max}  # output parameter names, snake_case
```

- **One coroutine per formula.** `x` maps the formula's **parameter names** (canon `inputs:`) to values, as
  bound by the application; the formula never sees which application or quantity it serves. It returns a
  dict over its **output parameter names**, every one of them. Values are floats in the quantity's canon unit (ch. 8.11) or instances of
  the structured types in `schema.py`, one per quantity `type` of the canon `README.md`: `scalar` → `float`,
  `airplane` → `AirplaneGeometry`, `curve` → `Curve`, `curve_pair` → `CurvePair`, `polar` → `Polar`. A new
  type is a canon decision first, then a type here.
- **`ctx`** carries: `solvers` (the adapters), `world` (the active world of this formula, if it has
  worlds), `warn(code, message, detail=None)` — the severity follows from the closed warning table, as an
  error's flags follow from its category —, `embedded(item)` (built with the first embedder, `static-thrust-to-weight`, gh-1411: `@relation` and `Context.embedded`) and
  `default(parameter)` (gh-1575): the canon default the engine offers for an absent optional parameter
  read from a catalogue read; the formula calls it only where its route uses the value, the take is
  recorded and declared (`catalogue_default_used`, ch. 8.11), and a parameter without an offer is a
  `KeyError` (a defect of the formula). A scratch context shares its parent's offers and takes. Nothing
  else: no cache, no request, no global.
- **Formula code is cheap.** It runs on the event loop. Anything heavy goes through an adapter; adapters
  run CPU work in the process pool and AVL as an async subprocess (ch. 8.10).
- **Picklability** concerns only adapters: what they send to the pool is a module-level function and plain
  data. Formulas themselves never cross a process boundary.
- **Failure.** Raise `FormulaError(category, code, message, hint, detail=None, parameter=None)` for an
  expected failure. Formulas and adapters may raise only `invalid_input` (e.g. `missing_input` for an
  optional parameter that is needed after all, naming its `parameter`; the engine derives `input_path`), `unsupported_configuration`,
  `not_converged` and `tool_unavailable`; `timeout`, `upstream_failed`, `not_implemented` and `internal`
  belong to the engine. The engine turns a `FormulaError` into a `KernelError`, adding `quantity`,
  `formula`, `application`, `world` and `retryable`/`escalate` from the category. Any other exception
  becomes `internal`. Never return a substitute value (ADR 0020).
- **Preconditions** are separate functions, `@precondition("stall-speed", "<check-id>")`, run only for the
  applications the canon scopes them to (ch. 8.5), taking the same
  `x` and returning `held | violated | unchecked` with a message. **Postconditions**,
  `@postcondition("stall-speed", "<check-id>")`, take `x` and the implementation's full return dict `y`
  and return the same three states.
- **Embedded relations** (ch. 8.5; built with the first embedder, `static-thrust-to-weight`, gh-1411: `@relation` and `Context.embedded`). The module of an embedded formula exposes its relation as a plain,
  module-level function over parameter names (numpy- and CasADi-compatible where an OPT formula embeds
  it); its `@formula` coroutine and every embedder call that one function, so there is one implementation
  per relation (ADR 0022). For an embedded optimisation the function is its problem (built into a given
  `asb.Opti` or solved at given values of the embedder's variables); the formula's module decides which and
  documents it. An embedder obtains it **only** through `ctx.embedded("<slug>.<application-id>")`, which
  returns the relation with that application's constants and quantity bindings already applied (the values
  arrive through the embedder's inputs) and its postconditions; the embedder passes only its `variables:`.
  Evaluated as a whole, the handle runs the postconditions on every call; built into an outer problem,
  the embedder passes the solved values to the handle's `check(...)`. The engine **records** the items each
  run requests through `ctx.embedded`; the embedding tests assert that they equal the formula's `embeds`
  (S7: no static source scan).
  **What is built (gh-1411, the first embedders `static-thrust-to-weight` and `motor-propeller-part-load`)
  and what is deferred.** Built: `@relation(slug)` registers the formula's plain module-level function
  (`Registry.relation_of`); the engine gives each node's `Context` the registered relations of the
  formula's canon `embeds` (`Engine._relations_of`), by embed item; `Context.embedded(item)` returns that
  **raw relation function** and the **context itself records** each distinct item it hands out
  (`Context.embedded_requests`; the engine does not record); an item the formula does not embed is a
  `KeyError` (a defect of the formula). The embedding tests assert that the recorded items equal the entry's
  `embeds`. The engine hands out the relations of the formula's `embeds_closure`, not only the direct embeds (gh-1415: an embedder of `motor-propeller-part-load` is handed the relations that one reaches through the same context), so the recorded requests of such an embedder equal its closure. The embedder passes **all** of the relation's inputs (the constants and bindings of the
  embedded application are not applied by the handle: the default applications of the propulsion
  relations have none), and a relation that reaches another relation takes the context as its first
  parameter and goes through `ctx.embedded` too (`equilibrium`). The embedders never import a relation
  function to call it: typed accessors (`formulas/propulsion.py`) only give the handed-out item its
  signature. Deferred, because no embedded formula needs them yet: handing out the relation with
  application constants and bindings applied, running the embedded formula's postconditions through the
  handle (`check(...)`), and the optimisation form of an embedded relation.
- **Registration** is by decorator at import of `aero_kernel.formulas`.
  - **Shape.** `registry.Registry` holds, per qualified formula slug, one implementation, its embeddable
    relation if any, and per `(slug, kind, check id)` one check function. The decorators `formula`,
    `relation`, `precondition` and `postcondition` are methods of a registry; the module-level names are
    those of the **default registry**, which `aero_kernel.formulas` fills at import and then **freezes**
    (any later registration raises). A frozen registry is a static table of code, not call state, so the
    stateless rule (ch. 8.4) holds; the shipped `Build` holds the frozen default, and tests build their own
    `Registry()` and `Build` for `evaluate` instead of touching the default.
  - **Signatures.** `@formula(slug)` on an `async def f(x, ctx) -> dict`;
    `@relation(slug)` on the module-level relation function (ch. 8.5); `@precondition(slug, id)` on a
    plain `def check(x) -> CheckResult`, `@postcondition(slug, id)` on `def check(x, y) -> CheckResult`
    (`CheckResult`: `held | violated | unchecked` plus a message). Decorators stack, so one check function
    serves several `(slug, id)` pairs — one implementation per check (`optimum_at_first_cl_peak` for
    `stall-speed` and `butterfly-approach`). A duplicate registration or a non-coroutine `formula` is a
    `RegistryError` at import — a programming error, never a result.
  - **Parameter names are not repeated in code** (precedence note at the top). Considered and rejected,
    because each is a second, hand-kept copy of what the model owns: names in the decorator
    (`inputs=…, outputs=…`), a typed `Inputs` model per formula, keyword parameters in the signature; and an
    AST scan of `x["…"]`, which is fragile; and a hand-kept interface fingerprint (S6), which could only
    fire if CI was bypassed, since model and code ship together. The body still *reads* `x["name"]` — use,
    not a declaration. **Q11 instead:** every formula's unit test builds `x` **from the model** (a test
    helper maps the bound quantities' values to the formula's parameter names), so a renamed or added
    parameter fails that test; the engine's check that an implementation returns exactly the output
    parameters (otherwise `internal`) covers the output side.
  - **Traceability.** `Registry.check_traceability(model) -> TraceabilityReport(findings, not_implemented,
    ok)` reports a registered slug or check id the model does not have (`unknown_formula`,
    `unknown_check`) and a check registered on the wrong side (`check_kind_mismatch`); loading the `Build`
    runs it, and the formulas unit asserts it is `ok` on the shipped model. A model formula without an implementation
    is no finding but `not_implemented` at runtime (Q1). A registered `@relation` counts as a registration: a
    relation for a slug the model does not have is `unknown_formula` (gh-1436).

### 8.13 Graph semantics

**Operating points.** A named condition is part of the quantity's name (A2): `stall-speed`,
`minimum-drag-speed` and `approach-speed` are separate quantities, each produced by its own application.
They need no operating point from the caller. The generic inputs (`flight-speed`, `altitude`,
`angle-of-attack`, `load-factor`) are ordinary input values (O10, A2: a generic quantity may be an input,
never an output), so one call evaluates one operating point. Several operating points are several calls;
`CachedKernel` makes the shared subtree free. There is no operating-point expansion in the graph.

**Named conditions inside one call** follow the same rule, quantity by quantity. Where a formula needs a
value at a fixed condition, the chain up to it has an application per condition, each producing a
quantity that names it: the take-off and landing stall speeds read `airplane-takeoff` /
`airplane-landing` (type `airplane`, produced by `airplane-configuration` from the design inputs
`flap-deflection-takeoff` / `flap-deflection-landing`; without flaps it is the unchanged aircraft, not a
fallback). `airplane-configuration` sets the given deflection as the flaps' state (`deflection_deg`)
exactly, **also beyond the stops** (ch. 8.11). Its `flap_deflection` is `optional:`: without flaps an absent
deflection gives the unchanged aircraft (no warning); with flaps it is `missing_input`, and its dependents
`upstream_failed`. A deflection given for an aircraft without flaps has nothing to act on: unchanged
aircraft plus a `notice` warning `deflection_without_flap`, because a supplied value is not used. A sampled curve over angle of attack is a quantity of type `polar`
whose slug names its evaluation condition (A2): `polar-stall`, the clean sweep at `V_S` with solver
drag, an output of `stall-speed` read by `stall-break`. The negative extremum `C_L,min` is not
read off that polar but is `stall-speed`'s `inverted` application (`n` bound to `{const: -1, source}`)
at its own Reynolds number. The engine needs nothing beyond applications for any of
these.

**Functions of a variable the formula solves for** are not quantities. Thrust over airspeed is not a curve
`T(V)` handed to the optimisers: they solve for `V` and `n_prop` themselves and embed the propulsion
relations (ch. 8.5). `thrust-at-airspeed` stays a scalar at the given `flight-speed`; the static value is
`static-thrust-to-weight` embedding the same relations at `V = 0`. One relation, one implementation, no
sampled grid and no `-static` chain.

**Worlds (A11, ADR 0027).**
- A formula with `uncertainty: interval` declares its worlds in the canon. Each world is a run of the same
  implementation with `ctx.world` set; worlds are not separate formulas (A7).
- **A world set per geometry fact** (ADR 0031, maintainer 2026-12-24, #1206). Besides the plain `worlds`, a
  formula may declare `worlds_by_fact: {fact: <when term>, when_true: [...], when_false: [...]}`; `worlds` then
  lists the union (each set has at least two unique worlds, the two sets together are exactly `worlds`). The
  taxonomy maps every world of the union to its tool, as before. The set is chosen **before the run** from the
  aircraft's `when` facts (`graph.facts_from_geometry`, from `surface_type` and device roles only):
  `CanonGraph.subtree(...)` returns the subtree with the union, and `Subtree.for_facts(facts)` returns it with
  every such node's `worlds` replaced by the chosen set; the engine computes on the chosen subtree only. Asking
  an unchosen subtree for world assignments, or choosing by a fact that has no implementation yet, is a
  `GraphModelError`: the union is never a run's world set (no silent default). First user: `neutral-point`
  (`has_horizontal_tail` true: textbook, Pappas, AVL; false: textbook, AVL — ADR 0032, #1559; the false set is
  a subset of the true one, so the union is the tailed set).
- A **world assignment** fixes one world per uncertain formula in the subtree, written
  `neutral-point=avl,roll-rate=aerobuildup`, formulas sorted by slug, so JSON and cache keys are
  deterministic. **This format is binding** wherever a world appears (`Interval.worlds` keys, the `world`
  of a warning or error): non-empty `<formula-slug>=<world>` pairs, slug kebab-case
  (`[a-z][a-z0-9]*(-[a-z0-9]+)*`), world snake_case as in the canon's `worlds:` (`[a-z][a-z0-9]*(_[a-z0-9]+)*`):
  lowercase letters and digits, the first character a letter, unique slugs, sorted by slug, joined by `,` without spaces. A single formula's
  world is one pair (`neutral-point=avl`), never a bare world name. One parse/format helper in `errors.py`
  (which imports no other kernel module) validates it; `schema.py` imports it from there. The engine runs the **Cartesian product** over the
  uncertain formulas in a quantity's subtree (A11 rule 3); a node outside an uncertain formula's subtree
  runs once and is shared by all assignments.
- The interval of a quantity is min and max over its assignments; `worlds` lists every assignment with its
  value. Never interval arithmetic. For `curve` and `curve_pair` min and max would be pointwise over the swept
  variable, which must be the same grid in every world (else `internal`); not built (gh-1424): a requested curve under more than one world is `not_implemented` (`uncertain_curve`) until a curve formula has worlds; for `airplane` and `polar` there is
  no min/max, only `worlds`.
- Worlds follow **value edges**, not `embeds:`. A formula that reads an uncertain quantity (`cg-envelope`
  reads `neutral-point`) is in its subtree and runs once per assignment like any node; all its outputs
  carry the interval, also those that do not depend on it numerically (zero width). Splitting such
  outputs into separate formulas is a canon decision, not an engine rule.
- **A failed assignment** makes the quantity an error, not a narrower interval: the error of the failed
  assignment, with `detail.worlds_ok` holding the values that did compute. A silently narrowed interval
  would be an undeclared fallback (ADR 0020). Example: `aileron-deflection-required-approach` with the target above the
  AeroBuildup maximum is an error even though AVL, linear in δ, returns an angle; the AVL value is in
  `detail.worlds_ok`.
- **A world outside its validity** (ADR 0027 point 8, maintainer 2026-10-25, #1243). A world whose method states a
  range and whose result lies outside it declares that with `ctx.warn("world_outside_validity", …)` and still
  returns its values; the warning (`notice`, the world on it, `detail`: the value and the limit) *is* the
  exclusion. The merge drops an assignment from `min`, `max` and `Interval.worlds` when a
  `world_outside_validity` warning is anywhere in the subtree of that assignment (a dependent of an excluded
  world is excluded with it); the warnings of the dropped assignment stay on the quantity. This is not a
  failure: a failed assignment is still never dropped, and with a failed and an excluded assignment the
  failure is reported. One remaining assignment gives an interval with `min == max`. **Every assignment
  excluded** gives an error, `unsupported_configuration`, code `all_worlds_outside_validity`, no world,
  `detail.worlds_excluded` (assignment → value); like every error it carries no warnings. `detail.worlds_ok`
  of another failure lists the excluded assignments too, since they computed. The roll rate is the first
  user (ch. 8.8).
- **Which failure is reported.** When several assignments fail, the quantity's error is that of the failed
  assignment whose run has the lowest row in the status order below, then the lexicographically smallest
  assignment key. The row is the run's, not the error code's: a failure the formula raises while computing
  is row 8 whatever its code (a `missing_input` raised by a formula is not the engine's row 5).
  `detail.worlds_ok` holds the values that did compute. A failure that is the same in every assignment — a
  failed node shared by all of them (outside every uncertain subtree), or a refusal every world raises
  alike, such as the neutral point's unsupported layout — has its cause in no world: the error carries no
  `world` and `worlds_ok` is `{}`. `upstream_failed` is decided per assignment: a dependent inside an
  uncertain subtree is `upstream_failed` in exactly the assignments where its predecessor failed.
- **Continuous causes** (a parameter evaluated at its bounds, A11 rule 2) and the **monotonicity check**
  (rule 4) are declared in the canon model but not in v1: such a formula returns `not_implemented`, code
  `continuous_uncertainty`. The core chain has only method worlds.

**Status of a node — one order** (2026-10-17, replacing the predecessor-only table). A node takes the
**first** status that applies:

| # | Applies when | Node | reason / code |
|---|---|---|---|
| 1 | its own `when` / `given` is unmet | `not_applicable` | `condition_not_met` / `not_given` |
| 2 | a read predecessor is `not_applicable` | `not_applicable` | `depends_on_not_applicable` |
| 3 | in this order: its `when` term has no fact yet; it reads a value whose type v1 cannot carry; it has no implementation | `error` | `not_implemented` (`unsupported_value_type` for the read) |
| 4 | a read predecessor is `error` | `error` | `upstream_failed` (ch. 8.1 for retryable/escalate) |
| 5 | a read input has no value and no default, or a read predecessor returned the value absent (ch. 8.5) and the parameter is not `optional:` | `error` | `missing_input` (`input_path` = the datum for an absent value) |
| 6 | it is a `minutes` formula and `include_long_runs` is off | `skipped` | `long_run_not_included` |
| 7 | a read predecessor is `skipped` | `skipped` | `depends_on_skipped` |

The principle: report first what **no change by the caller would alter**. A quantity that does not exist
for this aircraft (1, 2) is not applicable whatever else fails; a kernel gap (3) remains even if the
caller supplies more; a failure (4, 5) is what the caller can fix; a skip (6, 7) is only the caller's
choice, and reporting it first would promise a value that turning long runs on would not deliver.

**An absent output is not a status** (gh-1575). The catalogue read that returns it is `ok`, so its readers
inherit nothing from it (rows 2 and 4 do not apply): an `optional:` reader receives `None`, any other reader
stops at row 5. Requested directly, the output is `not_applicable` / `not_given` — an outcome of that one
output, decided where the result is built, not a row of this table.

Every error propagates the same way, `missing_input` included: the quantity that reads the missing value
directly gets `missing_input`, its dependents `upstream_failed` with the cause in `detail.causes`. A
predecessor counts only if the node actually reads it; an unused output of a multi-output formula does not
propagate. `Subtree.propagate` is the one home of rows 2, 4 and 7; the engine applies the order. How the
statuses of several producers of one `per_control_surface` quantity combine is specified in ch. 8.5 (the union).

### 8.14 Logging

Logs are **diagnostics**, not the contract: values, warnings and errors reach the caller only through the
`ComputeResult` (ch. 8.3). Logs answer a different question: *did the code run the way it was meant to?*
They are the first thing a developer or an agent reads to check a change and to trace an error.

**Library rules.**
- One logger per module, `logger = logging.getLogger(__name__)`, all below `aero_kernel`. The package root
  adds only a `logging.NullHandler`. The kernel never configures handlers, levels or formats and never
  calls `basicConfig`; that is the caller's job (app, pytest, scripts).
- Messages are English (ADR 0029), lazily formatted (`logger.debug("cache hit %s", key)`), and carry the
  context as `extra`: `call_id` (a short id per `compute()` call), `quantity`, `formula`, `application`,
  `world`. With `call_id` the lines of one call can be followed through concurrent tasks.

**Levels.**

| Level | What | Examples |
|---|---|---|
| `DEBUG` | every step of the engine, to check the code runs as intended | subtree and order; per node: start, end, duration, status; cache hit/miss with key prefix; world assignment; solver call with its settings and duration; precondition result |
| `INFO` | one summary line per `compute()` call and per import, plus one line per default taken (S5) | request (slugs, `include_long_runs`), result counts per status, total duration, cache hits; importer: entries added/changed/removed |
| `WARNING` | the kernel ran, but in a degraded way an operator should know about | tool unavailable, time budget exceeded, a process-pool worker died |
| `ERROR` | a programming error | every `internal` error with its traceback, logged exactly once where it is translated (`internal_error_from_exception`, `exc_info=exc`); the exception text goes only here, never into the result (ADR 0019) |

- **Every default taken is logged** (maintainer, 2026-10-14), once per `compute()` call and slug, as its
  own `INFO` line in addition to the summary line, so also on a full cache hit: `"default used: %s = %s %s (%s)"` with slug, value,
  unit and source, `extra` = `call_id`, `quantity` (the slug), `role`. Always `INFO` (maintainer,
  2026-10-17), whatever the role (ch. 8.11). The same applies to an `optional:` parameter that
  is absent: one `INFO` line per call and parameter, `"optional input absent: %s.%s, route %s"` (formula,
  parameter, route), alongside its result warning (ch. 8.5), `extra` = `call_id`, `formula`, `application`. The engine does not know which route a formula selects by data, so `route` is the node's application id (`default` for a formula without `applications:`); a route with a result warning names itself in that warning (`detail.route`) (gh-1442).
- **Otherwise not logged as `WARNING`:** domain warnings (regime, preconditions, `conflicting_mass`) and
  expected outcomes (`not_applicable`, `skipped`, `not_converged`). They are in the result; at most `DEBUG`.
- **No bulk data.** Geometry and polars are never logged in full, only their hash, size and the values that
  matter for the step. No user data above `DEBUG`.
- **Process-pool workers do not log.** A worker returns its diagnostics (duration, iterations, solver status)
  with its result; the adapter logs them in the parent process. That avoids lost or interleaved lines
  from spawned processes.
- **Tests use the logs.** Engine tests assert key `DEBUG` events with `caplog` (e.g. "cache hit", "node
  skipped") where the log is the cheapest proof of behaviour, such as Q7 and Q18.

## 9. Decisions (references only)

- **ADRs:**
  - 0003: ASB is the default, AVL an exception
  - 0019: no internals in the interface
  - 0020: one warning channel
  - 0021: nothing inert
  - 0022: one producer per quantity
  - 0026: solver drag
  - 0027: intervals over worlds
  - 0028: regime by flow physics
  - 0029: English source tree
- **Register entries:**
  - K26: neutral-point worlds
  - K27: lateral stability from AVL
  - K28/K29: triggering
  - K30: ISA
  - K32: stall up to the first C_L peak
- **Canon rules** A1–A11 in `ANFORDERUNGEN.md` §4.

## 10. Quality scenarios (= test cases)

| No. | Scenario | Test |
|---|---|---|
| Q1 | A new canon formula without implementation | The request returns `not_implemented` with the slug; no code changed |
| Q2 | All 57 canon entries mapped onto the model | Appendix A complete; the import succeeds without a schema change |
| Q3 | Every value is traceable | The result carries slug, application, tool and canon model hash; the shipping commit follows from the hash (`git log -S`) |
| Q4 | The solver does not converge | `not_converged`; successors `upstream_failed`; other quantities still compute |
| Q5 | Layout without a separate flap and aileron | `butterfly-max-mix` is `not_applicable`, code `condition_not_met`: no error, no substitute value. `stall-speed-landing` computes and equals `stall-speed` (no configuration, not a fallback) |
| Q6 | Every error category | Serialises to JSON with `message` and `hint` |
| Q7 | Second identical call | `CachedKernel`: no formula call, `from_cache` true; stateless `compute()`: formula called; values bit-identical across both |
| Q8 | Input mass ≤ 0 | `invalid_input` with `input_path`; Re < 3·10⁴ only warns |
| Q9 | Boundary to `app/` | Test: no import from `app/`, `cad_designer/`, `scripts/` |
| Q10 | No AeroSandbox installed | `tool_unavailable`, no ImportError |
| Q11 | A canon change with a changed input of an implemented formula | the import diff marks it breaking; that formula's unit test, which builds `x` from the model, fails until the implementation is updated |
| Q12 | Runtime independence | `compute()` works with `_reversa_sdd/` absent; only `canon/canon_model.json` is read |
| Q13 | Import twice | byte-identical `canon_model.json` |
| Q14 | A canon entry with an unknown unit | the import fails at stage 2 with file and field; no model written |
| Q15 | A `minutes` quantity requested without `include_long_runs` | `status: skipped`, `reason.code = long_run_not_included`, dependents `depends_on_skipped`, all other quantities computed |
| Q16 | Event loop stays responsive | while a `seconds` computation runs, a concurrent `asyncio.sleep(0.01)` task is delayed by < 50 ms |
| Q17 | Cancellation | cancelling `compute()` during an AVL run kills the subprocess and leaves no temp directory; `CancelledError` propagates |
| Q18 | In-flight deduplication | on one `CachedKernel`, two concurrent identical requests cause exactly one formula call |
| Q19 | Time budget (with the solver path) | budget exceeded → open quantities `timeout`, finished ones returned |
| Q20 | Stateless interface leaves no state | after `compute()` returns, no cache entry, pool or other object created by it remains; a second call computes again |
| Q21 | — | removed with the cache scopes (S2 = b, 2026-10-17); the number is kept so the others stay stable |
| Q22 | Multi-output formula | requesting two outputs of one application calls the implementation once |
| Q23 | One world fails | the quantity is `error` with `detail.worlds_ok`; no narrowed interval |
| Q24 | Missing input value | only the quantities needing it get `missing_input`; the rest compute |
| Q25 | Pre-/postcondition violated | `on_violation: warning` → value plus `warning` warning; `error` → `precondition_violated` (implementation not called) / `postcondition_violated` (value discarded); the importer rejects an output in `preconditions:` and an input in `postconditions:` |
| Q26 | Status precedence | mixed failed/skipped/not-applicable predecessors give the status of ch. 8.13 |
| Q27 | Cache key | inputs differing in the last bit of a float give different keys; a changed source file changes every key |
| Q28 | Mass differs from the geometry's `total_mass_kg` | computed with the passed mass; `conflicting_mass` warning on every quantity that depends on the mass, none on the others |
| Q29 | Target not set | `roll-rate-cruise` (`given: [cruise-speed-target]`) is `not_applicable`, code `not_given`; a quantity reading `cruise-speed-target` without `given` gets `missing_input` |
| Q30 | Embedded relation and optional parameter | with `flight-speed` = 0, `thrust-at-airspeed` equals the thrust inside `static-thrust-to-weight` bit for bit (one relation function); without `motor-circuit-resistance` both run route A with a `notice` warning naming the route, no `missing_input`, where the motor publishes `max_power_w` (built by gh-1575); without `R_m` and without that limit both are `missing_input` naming both data; route B without `I_0` is still `missing_input` until its default (gh-1575 slice 2) |
| Q31 | Defaults taken | without `gravity` and without `approach-speed-margin-target`: `approach-speed` computes; `provenance.defaults_used` lists both with value and source; `caplog` has one `INFO` line for `gravity` and one `INFO` line for the target, each with `call_id`, also on a second, cached call; the result carries `default_target_used` (`notice`) on `approach-speed` and its dependents, and no warning for `gravity` |
| Q32 | Embedding (engine half built with the first embedder) | `importer --check` rejects an embedding cycle, an embedded formula with worlds, and an embedded input that is neither bound, produced in the closure nor generic; the traceability test fails when an embedder does not call the embedded relation function; `cg-envelope` (split off `mass-envelope`, #1420; not implemented) with `neutral-point` in three worlds runs three times and returns `cg-envelope-over-mass` as a pointwise interval |
| Q33 | Flap deflection: beyond the stop, flapless, missing | `flap-deflection-landing` larger than the flap's `positive_deflection_deg`: `airplane-landing` carries exactly the given deflection, `stall-speed-landing` computes, no error, no clamp and no warning about the stop. Flapless, no deflection given: `airplane-landing` is the unchanged aircraft, `stall-speed-landing` equals `stall-speed`, no warning, one `INFO` line. Flapless with a deflection: same values plus `deflection_without_flap`. Flaps, no deflection: `stall-speed-landing` is `missing_input` (`values.flap-deflection-landing`), `approach-speed` `upstream_failed`; `stall-speed` still computes |
| Q34 | Angles, not stops | `roll-rate-approach` at a given `aileron-deflection` beyond the aileron's stop computes, no stop warning; `aileron-deflection-required-approach` for a target above the AeroBuildup maximum: that world fails with `unsupported_configuration`, code `target_above_method_maximum` (maximum roll rate and its δ_a in `detail`), the AVL world computes, the quantity is `error` with the AVL value in `detail.worlds_ok` — no clipped angle, no narrowed interval. AVL at `|p·b/2V| > 0.10` carries the `warning` warning from the adapter and, since #1243, leaves the interval (`world_outside_validity`, ch. 8.13): with BRYAN and JAGUAR at 20° the roll rate is the AeroBuildup world alone |
| Q35 | Roll without ailerons; crow from the landing configuration | an aircraft without a surface acting as aileron, flaperon or elevon: `roll-rate-approach` and `aileron-deflection-required-approach` are `not_applicable` (`condition_not_met`), no `missing_input` for `aileron-deflection`; a wing whose devices are flaperons only has `has_aileron` but not the butterfly condition — flaperons never count toward it (D10), with one flaperon or several; butterfly needs a device of role `flap` and one of role `aileron` or `elevon`, otherwise the butterfly quantities are `not_applicable`; with separate flaps and ailerons the butterfly curves start from `airplane-landing` (maintainer E2, 2026-10-15): at mix `s` the flap is at `flap-deflection-landing + s · (crow-flap-deflection − flap-deflection-landing)` and the aileron at `s · crow-aileron-deflection` (absolute end angles at `s = 1`, independent of the stops); at `s = 0` the stall speed agrees with `stall-speed-landing` to solver tolerance and `butterfly-approach-speed-curve(0)` equals `approach-speed` exactly (normalised by `V_S0(0)` of the same sweep) |
| Q36 | Embedded postcondition and variables (engine half built with the first embedder) | a stub `stall-speed` whose optimum is not the first C_L peak at one sweep mass: `mass-envelope` is `error`, `postcondition_violated`, `detail.embedded = stall-speed.clean` with that mass; with `m_current` set, the embedded `m` still takes every sweep value (`variables:`), never the current mass; the importer rejects a bare `stall-speed` in `embeds:` and a closure input that is neither variable, input nor produced |
| Q37 | Postcondition on a curve | a stub stall solve that lands on the post-stall peak at one mix `s`: `butterfly-approach` is `error`, `postcondition_violated` (`optimum_at_first_cl_peak`, the failing `s` in `detail`); all four butterfly outputs are discarded, none returned; the check function is the one `stall-speed` uses |
| Q38 | Non-scalar quantity requested in v1 | requesting `polar-stall` together with `stall-speed`: `polar-stall` is `error`, `not_implemented`, code `non_scalar_result`, no formula called for it; `stall-speed` computes and its formula, which also returns the polar internally, runs once |
| Q39 | Crow that never reaches the approach speed (interim, #1402) | `butterfly-max-mix` is `error`, category `unsupported_configuration`, code `unsupported_configuration`, the message says "fully mixable": the stall speed stays below the approach speed flown without crow up to `s = 1`, so there is no largest mix; the result is in `detail` (`mix`, `v_s0_m_s`, `v_app_m_s`, `glide_angle_deg`), the hint says it is a result and not a failure. The kernel has no mechanism for a declared absent output yet; the maintainer decides (Soll, #1402). An approach speed at or below `V_S0(0)` gives `s_max = 0` and an empty glide-angle curve; a mix off the first `C_L` peak is named even where there is no crossing; the glide angle at `V_app(s)` is read from `OptiAdapter.level_flight_point` (`atan2(C_D, C_L)`), the kernel's one lift-equals-weight solve |
| Q40 | Curve requested (gh-1424) | requesting a `curve` quantity: `ok` with `curve: {x, y}` and no `value`; under more than one method world: `error`, `not_implemented`, code `uncertain_curve` (`test_curve_result.py`) |

## 11. Risks and technical debt

| Risk | Consequence | Handling |
|---|---|---|
| **The canon format is new.** #1181 made every entry machine-readable (PR #1182); the importer is the first program to read it in full. | Format gaps surface only when the importer runs against the real canon. | The importer is built and tested against the real canon document (`importer --check` in CI); its findings are fixed in the canon (ch. 8.9). Loader, graph and engine unit tests keep small hand-written fixture models in `tests/fixtures/`, validated against `canon_model.schema.json`. No entry carries an `# ESCALATED` field any more. |
| 55 of 57 canon entries are `draft` | Tests run against unapproved entries | Intended (Epic #1173); golden values are called "regression" |
| CI has no aero dependencies | Solver formulas are untested in the fast tier | Mock the adapters; job `aero-kernel-aero` (#1177) |
| Solver convergence (stall plateau, bounds) | `not_converged` occurs often | Robustness run (#1178), K32 procedure |
| The `stall-speed` prose still carries register-era context (implementation tables, conflict notes) next to the structured fields | A reader may take the prose for the binding | Resolved by #1181 for the importer: the applications are front-matter fields with canon slugs, and the importer never reads prose (ch. 8.9). The prose is for approval only. |

## 12. Glossary

| Term | Meaning | German (canon) |
|---|---|---|
| **Quantity** | named physical quantity with unit and role (`input`, `derived`, `output`, `target`) | Größe |
| **Formula** | one relation between quantities; `kind`: law, procedure, optimization, fit, rating | Formel |
| **Application** | a formula with bound inputs and a condition (`when`, `given`); produces one or more named quantities | Anwendung |
| **Binding** | which quantity is bound to an input of a formula | Bindung |
| **Precondition** | what must hold for the inputs so that the application means what it claims; checked before the call | Vorbedingung |
| **Postcondition** | what a computed output must satisfy to mean what it claims; checked after the call, also inside an embedder (ch. 8.5) | Nachbedingung |
| **Embedding** | a formula evaluating another formula's relation inside itself, over its own `variables` (`embeds:`, ch. 8.5); not a value edge | Einbettung |
| **World** | one method that runs through the whole chain for an uncertain quantity (A11) | Welt |
| **Probe** | a second path to a quantity, only as a check (A7) | Probe |
| **Canon document** | the human-readable canon in `_reversa_sdd/calculations/canon/` (external source) | Rechenkanon |
| **Canon model** | the machine-readable, versioned JSON image of the canon inside the package, interpreted by the kernel | — |
| **Import** | the deliberate step that translates the canon document into the canon model (ch. 8.9) | — |
| **Cost class** | `instant` / `seconds` / `minutes` | Kostenklasse |
| **Operating point** | mass, altitude, speed and controls of one flight condition (O10); one call evaluates one (ch. 8.13) | Betriebspunkt |
| **Parameter** | the name of a formula input or output inside the formula; applications bind it to a quantity | — |
| **Curve** | the result of a `curve` quantity: samples `x` (strictly rising) and `y` in the quantity's unit, one per point of the swept variable (ch. 8.3) | Kurve |
| **World assignment** | one world chosen per uncertain formula of a subtree (ch. 8.13) | — |

---

## Appendix A — mapping of all 56 canon formulas

How the columns are filled:
- **in → out:** counted from the "Produces … from" line.
- **applications:** the number of bindings, from the entry's `applications:` (1 without). Hand-kept until
  the importer generates this table; only the rows touched by #1181 decisions are current.
- **preconditions:** whether the entry has them in structured form.
- **cost class:** derived from the tool (ch. 8.7), unless the entry declares `cost:` (marked *declared*). Only
  `mass-envelope` declares one: `minutes`, the long run of the approved plan of epic #1173 (K28).

Generated from the canon files. The importer (#1174 or its follow-up) replaces this table with one generated from the canon
model (part of `IMPORT_REPORT.md`).

| Formula | kind | tool | shape | in → out | applications | preconditions | worlds | cost class | v1 |
|---|---|---|---|---|---|---|---|---|---|
| `advance-ratio-from-speed` | law | APP | law | 3 → 1 | 1 | – | – | instant | later · implemented (#1411) |
| `aerobuildup-evaluation` | procedure | AB | law | 6 → 2 | 1 | – | – | seconds | core chain · implemented (#1334) |
| `aileron-deflection-required` | procedure | OPT | law | 8 → 2 | 1 | – | A11 | seconds | core chain · implemented (#1400) |
| `air-density-isa` | law | ATM | law | 1 → 1 | 1 | – | – | instant | core chain |
| `airplane-components` | procedure | KAT | law | 1 → 13 | 1 | – | – | instant | probe · implemented for complete data (#1397) |
| `airplane-configuration` | procedure | GEO | law | 2 → 1 | 2 | – | – | instant | core chain |
| `airplane-geometry` | procedure | GEO | law | 1 → 3 | 1 | – | – | instant | core chain |
| `aspect-ratio` | law | APP | law | 2 → 1 | 1 | – | – | instant | core chain |
| `battery-mass-from-capacity` | law | APP | law | 2 → 1 | 1 | – | – | instant | later · implemented (#1411) |
| `best-angle-of-climb` | optimization | OPT | law | 5 → 2 | 1 | – | – | seconds | implemented for complete data, route B (#1414) |
| `best-rate-of-climb` | optimization | OPT | law | 5 → 2 | 1 | – | – | seconds | implemented for complete data, route B (#1414) |
| `butterfly-approach` | optimization | OPT | law | 10 → 4 | 1 | – | – | seconds | later · implemented (#1402) |
| `cg-envelope` | optimization | OPT | law | 7 → 1 | 1 | – | A11 | minutes (declared) | core chain · split off `mass-envelope`, not implemented: no trim solve in the centre of gravity in the kernel (#1420) |
| `cg-for-target-margin` | law | APP | law | 3 → 1 | 1 | – | – | instant | core chain |
| `cruise-target-performance` | procedure | OPT | law | 14 → 2 | 1 | – | – | seconds | later |
| `dive-speed` | procedure | OPT | law | 5 → 1 | 1 | – | – | seconds | implemented for complete data, route B (#1414) |
| `drag-polar` | law | APP | approximation | 3 → 1 | 1 | – | – | instant | later · implemented (#1401) |
| `dynamic-pressure` | law | APP | law | 2 → 1 | 1 | – | – | instant | core chain |
| `endurance-and-range` | procedure | OPT | law | 15 → 2 | 1 | – | – | seconds | later |
| `endurance-and-range-optimum` | optimization | OPT | law | 15 → 2 | 1 | – | – | seconds | later |
| `induced-drag-factor` | law | APP | law | 2 → 1 | 1 | – | – | instant | later · implemented (#1401) |
| `lateral-static-stability-app` | procedure | AVL | law | 6 → 4 | 1 | – | – | seconds | core chain |
| `lateral-static-stability-md` | procedure | AVL | law | 6 → 4 | 1 | – | – | seconds | core chain |
| `lift-coefficient-required` | law | APP | law | 5 → 1 | 1 | – | – | instant | core chain |
| `lift-to-drag-ratio` | law | APP | law | 2 → 1 | 1 | yes | – | instant | core chain · implemented (#1334) |
| `maneuvering-speed` | optimization | OPT | law | 7 → 1 | 1 | – | – | seconds | later · implemented (#1381) |
| `mass-envelope` | optimization | OPT | law | 7 → 4 | 1 | – | – | minutes (declared) | core chain · implemented for complete data, route B (#1420); `climb-rate-over-mass` is a curve result (#1424), `speed-range-over-mass` is not requestable (curve_pair) |
| `max-level-speed` | optimization | OPT | law | 5 → 1 | 1 | – | – | seconds | probe · implemented for complete data, route B (#1414) |
| `max-lift-to-drag-parabolic` | law | APP | law | 3 → 1 | 1 | – | – | instant | later · implemented (#1401) |
| `max-mass-structure` | law | APP | law | 2 → 1 | 1 | – | – | instant | later |
| `roll-rate-cruise-target` | procedure | OPT | law | 9 → 1 | 1 | – | A11 | seconds | later · implemented (#1382) |
| `roll-rate` | procedure | OPT | law | 5 → 2 | 1 | – | A11 | seconds | core chain |
| `max-sustained-turn-rate` | optimization | OPT | law | 6 → 2 | 1 | – | – | seconds | implemented for complete data, route B (#1414) |
| `mean-geometric-chord` | law | APP | law | 2 → 1 | 1 | – | – | instant | core chain |
| `min-sustained-turn-radius` | optimization | OPT | law | 6 → 2 | 1 | – | – | seconds | implemented for complete data, route B (#1414) |
| `minimum-drag-speed-closed-form` | law | APP | approximation | 4 → 1 | 1 | – | – | instant | later · implemented (#1401) |
| `minimum-drag-speed` | optimization | OPT | route | 5 → 2 | 1 | – | – | seconds | core chain |
| `minimum-sink-speed` | optimization | OPT | law | 5 → 1 | 1 | – | – | seconds | core chain |
| `motor-propeller-equilibrium` | procedure | APP | law | 9 → 1 | 1 | – | – | instant | probe · implemented for complete data, route B (#1411) |
| `motor-propeller-part-load` | procedure | OPT | law | 13 → 4 | 1 | – | – | seconds | later · implemented for complete data, route B (#1411) |
| `neutral-point` | procedure | AVL | law | 7 → 1 | 1 | – | A11 (world set by `has_horizontal_tail`, ADR 0031) | seconds | core chain |
| `parabolic-polar-fit` | fit | OPT | law | 6 → 2 | 1 | – | – | seconds (tens of seconds: 10 to 90 s measured, declared) | probe · implemented (#1401) |
| `propeller-table-lookup` | procedure | APC | law | 2 → 1 | 1 | – | – | instant | probe · implemented for complete data, route B (#1411) |
| `sink-rate` | law | APP | law | 3 → 1 | 1 | – | – | instant | core chain · implemented (#1401) |
| `spanwise-loads` | procedure | AVL | law | 6 → 3 | 1 | – | – | seconds | later · implemented (#1398) |
| `spar-break-load-factor` | procedure | APP | law | 3 → 2 | 1 | – | – | instant | later |
| `speed-from-stall-margin` | rating | APP | approximation | 2 → 3 | 3 | – | – | instant | probe |
| `spiral-parameter` | law | APP | law | 5 → 1 | 1 | – | – | instant | core chain |
| `stall-break` | procedure | OPT | law | 7 → 2 | 1 | – | – | seconds | later |
| `stall-speed` | optimization | OPT | law | 5 → 4 | 4 | yes | – | seconds | core chain |
| `stall-wing-loading-limit` | law | APP | law | 3 → 1 | 1 | – | – | instant | later |
| `static-margin` | law | APP | law | 3 → 1 | 1 | – | – | instant | core chain |
| `static-thrust-to-weight` | law | APP | law | 2 → 1 | 1 | – | – | instant | later · implemented for complete data, route B (#1411) |
| `thrust-at-airspeed-from-coefficient` | law | APP | law | 4 → 1 | 1 | – | – | instant | later · implemented (#1411) |
| `vertical-tail-volume` | law | APP | law | 1 → 1 | 1 | – | – | instant | core chain |
| `weight-from-mass` | law | APP | law | 2 → 1 | 1 | – | – | instant | core chain |
| `wing-loading` | law | APP | law | 3 → 1 | 1 | – | – | instant | core chain |
| `zero-lift-angle` | optimization | OPT | single | 5 → 2 | 2 | – | – | seconds | later · implemented (#1334) |

*57 entries; core chain 27, probes 6, later 24. `airplane-configuration` added, `inverted-max-lift-coefficient` removed (its output is `stall-speed`'s `inverted` application).*

**Finding from the mapping.** All 57 entries fit the model (five `kind`s, eight tools, three `shape`s,
worlds, cost classes). The missing piece was not a concept but **machine-readability** in the canon; #1181
delivered it (PR #1182), so the importer generates this table from now on.
