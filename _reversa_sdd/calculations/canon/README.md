# The canon — the formulas this application is approved against

> The register below (`../`) records **what the code does**. This directory records
> **what it is supposed to do**. The difference between the two is the finding, and
> the agreement between them is the test.

## Why a second level

The register has 1112 nodes. Reviewing them is not possible and would not help: the
same physics appears many times over. `V_stall` is computed in six files. Sea-level
air density is defined nine times. Gravity eleven times, in two values.

So the review unit is wrong. The right unit is the **distinct statement**: one entry
per quantity, one per relation, with every implementation pointing at it. That
collapses ~1100 nodes into an order of ~200 statements across the whole application,
and roughly 25–35 for a single chain.

Two things follow that the node register could never give:

**An approved formula is a test oracle.** A *fachlicher* test — one that asserts a
domain truth rather than a code path — needs something to assert against. Without a
canon there is only regression testing, which cements whatever the code does today,
including its defects.

**Duplicates stop being opinions.** Once `g` is one canonical quantity, eleven
definitions are eleven implementations of it — a join, not a judgement. Once a
relation is approved, "the code diverges from the literature" becomes "implementation
X does not compute approved formula Y", which is a check.

## Two registers, not one

The duplicates come in two kinds, and one register would hide the second.

**`quantities/`** — the vocabulary. Symbol, unit, meaning, and a role: `input`
(supplied from outside the chain), `derived`, `output` (reaches the user), or `target` (a
requirement the result is measured against, A9). The set is closed.
Nine definitions of `ρ₀` are a *quantity* duplicate.

**`formulas/`** — the physics. A relation between canonical quantities, in symbols,
with its source. Every implementing node is listed with how closely it agrees.

The distinction earns itself immediately: static margin has **three producers using
three different relations** — `(X_np − x_ref)/c_ref`, `(x_np − cg_x)/mac·100`, and
`−C_mα/C_Lα`. That is not one quantity computed three times. It is one quantity with
a **conflict**, and a formula-only register would show it as three formulas and lose
the point.

**Identity is the quantity, not the expression.**

## One formula, several applications

A formula can be applied more than once with different inputs. That is not duplication
and it is not a conflict — it is the normal shape of a design calculation, and the canon
has to say so, or it cannot tell the two apart.

**Stall speed is the worked example.** There is one problem — the smallest speed at which the
aircraft carries `n · m · g` — whose optimality condition is the familiar law

```
v_stall = sqrt(2 · m · g / (rho · S_ref · cl_max))
```

with `cl_max` an **output**: the lift coefficient at the optimum, at its own Reynolds number. The
canon applies it four times, differing in the configured airplane and the load factor they bind:

| application | binds | produces | exists when |
|---|---|---|---|
| `clean` | `airplane`, `n = 1` | `stall-speed`, `max-lift-coefficient` | always |
| `takeoff` | `airplane-takeoff`, `n = 1` | `stall-speed-takeoff`, `max-lift-coefficient-takeoff` | always — without flaps equal to the clean values |
| `landing` | `airplane-landing`, `n = 1` | `stall-speed-landing`, `max-lift-coefficient-landing` | always — without flaps equal to the clean values |
| `inverted` | `airplane`, `n = −1` | `inverted-max-lift-coefficient` | always |

Separate **quantities** — they are different conditions, with different values (or, without flaps,
the same value by definition). One **formula**. Four **applications** binding it differently.

Two consequences follow, and both are mechanical:

**In the code there should be one function, called once per application**, not one
implementation per application. Separate implementations where the canon declares one formula is
duplication, and it can be detected by a join rather than by reading.

**A configuration that does not exist is not computed.** The application carries a
condition: an aircraft without a separate flap and aileron has no crow curve
(`butterfly-approach`). Where the configuration exists by definition, it is computed, and never
falls back silently to another one — a wing without flaps has a landing stall speed equal to the
clean one because its landing configuration is the same aircraft (maintainer, 2026-10-14).

### Two axes, not one

An entry carries two independent classifications, the way the register already carries
confidence and the Ist/Soll axis separately (`../MARKERS.md`).

**`kind`** — what sort of statement it is. This decides **what approval asks**.

**Source and scale are asked of every entry.** Nothing here is source-free: a procedure
implements a published standard or solves an equation that has one, and a fit has an
origin for its fitted model. The kind decides what is asked **in addition**.

| kind | why it exists | asked *in addition* to source and scale |
|---|---|---|
| **law** | a closed-form relation | — |
| **procedure** | *because no closed solution exists* | the **assumptions** under which it holds · **when it converges** · what it returns when it does not |
| **fit** | a regression over computed points, not a derivation | its **domain of validity** · its **rejection criteria** |
| **rating** | a preference, not physics | whether **this** weighting is the one you want — that part is a decision, not a fact |

The procedure row is the one that had to be added — and it is the one most easily
misread. **A procedure is not invented here.** It has two origins, and both are citable:

- the **relation** it solves — an equation, or a published standard such as the U.S. 1976
  atmosphere;
- the **method** it solves it with — bisection, Brent, Newton, Picard, an interior-point
  solver.

Its assumptions and its convergence behaviour then follow from that method. Brent's method
converges when the root is bracketed and the function is continuous on the interval; that
is a published property, not a preference. So "under which assumptions, and when does it
converge" is a question with a **literature answer**, exactly like the source of a law.

Which is what makes an undeclared failure return a defect rather than a style choice: the
method offers a guarantee, and the code either honours it or silently returns something
the method never promised.

That gate finds things immediately. The trim solver runs with `max_iter=120`,
`max_runtime=0.35` and `behavior_on_failure="return_last"`
(`operating_point_generator_service.py:685-687`): a non-converged iterate is returned
**silently**, and because the budget is wall-clock, the same aircraft can trim differently
on a loaded machine. No criterion is declared and no warning is emitted (ADR 0020).

Path 1 splits **32 laws · 10 procedures · 3 fits · 1 rating**.

**`shape`** — how the entry relates to the others. This decides **whether there is
anything to decide**.

### The four shapes

Collapsing the speed chain showed that "two producers of one quantity" hides four
different situations, and only the last is a decision.

| shape | what it is | verdict |
|---|---|---|
| **single** | one relation, applied wherever it is needed | approve it once |
| **route** | the same quantity reached two ways — a closed form and a numerical search | ✅ legitimate, and it **generates a test**: they must agree |
| **approximation** | a rule of thumb standing where a law belongs | ⚠️ label it; never approve it *as* a law |
| **duplicate** | the **same statement** declared in more than one place | ⚠️ consolidate to one authority — and the divergence between the copies is the finding |
| **conflict** | two **different** laws claiming one quantity | ⚠️ decide it |

**Duplicate versus conflict — the discriminator is one question: do the declarations say
the same thing?**

If yes it is a duplicate. That is a maintenance defect while the copies agree, and a
correctness defect the moment they drift — which they do. Gravity is declared eleven times
in two values, sea-level density nine times, and the target static margin four times as
`0.12` seeded, `0.08` substituted by the loading path, `0.10` by the sizing path and
`0.075` in a docstring. An aircraft without the stored row gets a *different design target*
depending on which service asks.

If no it is a conflict, and it is a correctness question today rather than eventually.

A duplicate entry records **whether its copies still agree**. That is the field worth
reading: `duplicate, copies agree` is technical debt, `duplicate, copies have diverged` is
a defect with a reproduction waiting to be written.

This shape also gives the mechanical findings a home. [`../findings.md`](../findings.md)
already computes duplicate literal values across the whole register by a join — those rows
belong on the quantity they duplicate, not only in a findings list. A finding lives where
it binds the calculation.

A fifth situation is not about the canon at all but about the code: one law, implemented
inconsistently across several call sites. That is an **implementation conflict**, and the
application concept is what resolves it — the stall speed is the example.

**The route shape is the one worth dwelling on.** `V_md` is reached both in closed form,
`sqrt(2(W/S) / (rho·sqrt(C_D0/k)))`, and numerically as `V(argmax C_L/C_D)`. Those are not
rivals; they are the same statement under a parabolic-polar assumption. So the canon does
not choose between them — it records that **they must agree**, and where they do not, the
polar is not parabolic. That is a fact about the aircraft, not a defect, and it is exactly
the kind of assertion a *fachlicher* test can carry.

The approximations are the opposite. `V_md = 1.4·V_S` contains no `C_D0`, no `e`, no aspect
ratio; it cannot distinguish a glider from an aerobatic model. It may still be the right
thing to show at cold start — but it is labelled as an approximation, and it never becomes
the approved law for the quantity.

## What may be left out — and what may not

A skeleton that keeps everything is unreadable; one that drops the wrong things is worse
than none. So exclusion needs a **typed reason**, and two kinds are never eligible.

| may be excluded | why |
|---|---|
| an **input quantity** | it belongs to `quantities/`, not to `formulas/`. Excluded from the formula register, not from the canon. |
| a member of **another chain** | say which chain, so a later path picks it up |
| an **echo** — the same value republished under a second key | record the rename on the quantity it echoes |
| **presentation** — colours, labels, axis limits, log lines | nothing downstream reads a number from it |
| **plumbing** — timestamps, CRUD helpers, loop indices | no influence on a result |

**Never excluded:**

**A fallback constant.** It changes the answer. A substituted value is an edge of type
`fallback`, and path 1 found 178 of them — that class *is* the ADR 0020 surface. "It is a
constant, not a relation" is true and beside the point.

**A second declaration of a quantity that already exists.** That is a duplicate, and
surfacing duplicates is why the canon exists at all. "It is a design parameter, not a
formula" is true and beside the point.

The distinction that went wrong on path 3: **"this is not a formula" and "this does not
belong in the canon" are different statements.** Path 3's proposal put five fallback
constants and three competing declarations of the target static margin into `unassigned`,
each with a defensible reason — and the defensible reasons hid that the seeded default is
`0.12`, the loading path substitutes `0.08` when the row is missing, and the sizing path
`0.10`. Two services that both feed the CG envelope, two different answers to the same
missing input.

## Naming

One readable scheme, `<quantity>_<configuration>_<unit>`:

```
v_stall_clean_mps      v_stall_takeoff_mps      v_stall_landing_mps
cl_max_clean           cl_max_takeoff           cl_max_landing
```

Spelled out. **No regulatory shorthand** (`V_S0`, `V_S1`) and no abbreviations (`to`,
`ldg`) — those are readable only to someone who already knows the convention, which is
the opposite of what a canon is for. The unit suffix stays: in a codebase carrying
millimetres inside a metre model (ADR 0001) it is a guard, and `mass_kg` and
`wing_area_m2` already do it.

**A Reynolds-dependent quantity carries the condition it was evaluated at.** `CL_max,stall`
rather than `CL_max`, because at model Reynolds numbers the peak lift coefficient is a
function of speed and a bare name hides which state it holds in. This is the naming
counterpart of a precondition: what the precondition demands, the name makes visible — and
in this case the name alone would have exposed the defect, since the application computes
`CL_max,v_max` and substitutes it where `CL_max,stall` belongs.

The scheme is not new. `field_length_service` already writes `cl_max_landing` on line 361
and `v_s0_mps` on line 368 — seven lines apart, in one function. One of the two
conventions already exists and is the right one; it only has to win.

## Approval

Each formula carries a `status` — stage 1 of the two-stage approval (below); a quantity carries none:

| status | meaning |
|---|---|
| `draft` | proposed by extraction. **Cites nothing, decides nothing.** |
| `approved` | the maintainer has read it, the source is real, and its validity in the RC/UAV regime (ADR 0028) is stated |
| `superseded` | replaced by another entry, which is named |

Three gates before `approved`:

1. **Source** — a specific citation, or an explicit statement that none exists and the
   relation is adopted on the maintainer's authority. 🔴 NO SOURCE FOUND is a legitimate
   outcome; a fabricated citation is the worst possible entry, because everything
   downstream cites it.
2. **Regime** — does it hold in the RC/UAV regime (chord Re 3·10⁴–1·10⁶, bubble-sensitive below
   7·10⁴; Mach ≤ 0.3; RC equipment)? A relation derived for transport aircraft is not
   disqualified, but the limitation is stated (ADR 0028, superseding 0023; mass is not a criterion).
   Low Reynolds number, low wing loading and hand launch are where it usually bites.
3. **Implementations** — every implementing node either agrees, or its deviation is
   declared and justified.

### Figures

Maintainer 2026-10-25 (#1252): "Grafiken liefern deutlich bessere Erklärungen als reine Formeln. Wenn
es möglich ist, einen Wert oder eine Formel anhand einer einfachen Grafik zu visualisieren, dann müssen
wir das im Navigator tun — insbesondere bei geometrischen Themen."

- **The rule.** An entry whose quantity or relation a simple picture explains has a figure. Geometric
  entries (a length, an area, a position, an angle, a distribution along the span) always do; the approval
  checklist gets the item **Figure** for them: the figure exists, is current, and shows the definition.
- **What a figure shows.** The definition on one simple example with numbers: inputs labelled, the result
  marked, and the typical misreading where one exists (the MAC length read as a position, the area
  without the centreline gap next to the span with it). Numbers come from a stated hand example computed
  in the script (and checked against the real tool in the aero tier, `test_canon_figures_aero.py`),
  never typed into a drawing and never invented.
- **How it is made.** `figures/<name>.py` defines `CAPTION` and `build() -> str` (SVG text); the shared
  `figures/_svg.py` and `figures/_example.py` hold the drawing helpers and the hand example. `scripts/build_canon_figures.py`
  writes `figures/<name>.svg` (deterministic, committed); CI runs it with `--check`, like the navigator.
- **How an entry names it.** A quantity entry carries `figure: <name>` in its front matter (a dropped
  field: the canon model does not carry it). Several entries may name one figure. The caption is the SVG's
  `<desc>`, written once, in the script. The navigator embeds the SVG inline in the quantity's panel
  (click to enlarge); it builds from the figure files and the front matter and knows no figure itself.
  A named figure that does not exist, and a figure no entry names, are errors.

### Preconditions belong to the binding

A formula can be exact and its application still wrong, because the inputs bound to it do
not mean what the law assumes. Those conditions are recorded **on the application**, not
in a separate list of findings — the whole point of the canon is that a finding lives
where it binds the calculation.

The stall speed is the case that made this necessary. `V_S = sqrt(2W/(rho·S·C_L,max))` is
exact. But `C_L,max` is a function of Reynolds number, steeply so in the model range: at
low Re the boundary layer stays laminar further aft, separates against the adverse
gradient, and forms a laminar separation bubble that caps the suction peak. So the law
only means "stall speed" if `C_L,max` was evaluated **at the stall condition** — which
makes `V_S` an implicit equation, since Re depends on `V_S` in turn.

The application therefore carries the requirement, its consequence, whether the code holds
it (🟢 held · 🔴 violated · ⚪ unchecked), and **the test that settles it**. A violated
precondition is a defect of the path, not of the law.

This is what turns the canon into a computation kernel rather than a document: the
formulas say what is true, the applications say under which bindings, and the
preconditions say what has to hold for the binding to mean anything. Each of the three is
separately approvable and separately testable.

### Where the designer decides — the source axis

A quantity in this application does not simply have a producer. It has a **source type**,
and for one of the three the **designer** chooses, not the system.

| source type | what it means | in the code |
|---|---|---|
| **design choice** | only ever set by the designer; never computed | `DESIGN_CHOICE_PARAMS` — 7 entries incl. `target_static_margin`, `g_limit` |
| **dual-sourced** | an estimate *and* a calculated value coexist, and the designer decides which is active | `estimate_value` (never null) · `calculated_value` (nullable) · `active_source` (default `ESTIMATE`) · `divergence_pct` |
| **computed** | no assumption row exists; the value has one producer | `x_np`, `MAC` |

The middle row is the one a graph easily gets wrong. `mass` and `cg_x` are **not** outputs
of the component tree — they are quantities the designer may *let* the tree compute. The
tree's sum is a **candidate**, `divergence_pct` says how far it sits from the estimate, and
`active_source` records the decision. **The system must not make that decision.**

### The loop back to the designer

Not every edge feeds another calculation. Some feed the **designer**, and the graph has to
say which.

The component tree's completeness status — `valid` / `partial` / `invalid`, propagated
bottom-up — is the example. Its purpose is **not** to gate the sum. It tells the maintainer
*where to look next*: which nodes still carry no weight, so the estimate can be improved
where it matters. A green-and-red tree is a working instrument, not a validation rule.

Reading it as a gate is the mistake to avoid: it would make the machine refuse a number the
designer knowingly accepts as provisional. **An estimate is not an error state.** The whole
`estimate_value` / `calculated_value` / `active_source` machinery exists precisely because
provisional is the normal condition of a design in progress (ADR 0010).

So a target graph shows three things a producer-only graph cannot: **where the designer
switches**, **what information that decision rests on**, and **which edges run back to the
human rather than onward to the next formula.**

### What is actually approved: the target graph

The per-formula checklist is the **evidence**. The artefact the maintainer approves is the
**target graph of a path** — the same computation drawn without violated preconditions,
silent substitutions or duplicate authorities (`PFAD3.md` §8 is the first one).

That is the right unit, because the graph is what carries the system-level statements, and
none of them is visible in a single formula file:

- **one authority per quantity** — which producer wins, and which becomes a check
- **which inputs must be supplied**, and from where
- **where an estimate is legitimate** and therefore must declare itself
- **where a check sits** instead of a second producer

Forty-six formula files cannot be judged as a whole. One graph can — and the difference
between the actual graph and the target graph is the work list, item by item, each with its
evidence a page above.

So the order runs: the per-entry gates produce the evidence, the target graph is the
decision, and the entries inherit their approval from it.

### Two stages

Approval happens twice, and the order matters.

**First the formula** — the law itself. Is the relation right, does it have a source, does
it hold in the RC/UAV regime (ADR 0028), do the dimensions balance? This is approved once and inherited by
every application.

**Then the application** — the law bound to a specific problem: which `cl_max`, which
density, under which condition. Applications chained together are the **computation
paths**, and those are what can be drawn and checked.

The order reflects where the defects actually are. **Almost every defect found in this
codebase is an application defect, not a formula defect.** The contradiction in
`field_length_service` was never a wrong stall-speed formula — the formula is correct.
What was wrong was which `cl_max` got bound to it. That is why the code reads as
unremarkable: every individual line is right, and only the path shows the error.

~~**One rule orders the work: a formula is only approvable once its inputs are approved.**
Otherwise approval rests on unapproved ground. That is what makes the traversal run
from the input parameters to the outputs, and it gives the only honest progress
measure — *what fraction of the paths reaching a user-visible number is approved*.~~

**Superseded 2026-10-25 (#1251) by the two-stage approval below.** The rule had two readings
(formula level: an input is approved when its producer is; quantity level: the quantity's own
`status`), and neither caught a formula whose input has *no mapping to our actual data* — the
motor circuit resistance is the case: a correct, sourced relation whose input no catalogue field
carries. The traversal still runs from the input parameters to the outputs, and the progress
measure is unchanged.

### Two-stage approval: the formula, then its inputs

Decision (maintainer, 2026-10-25): "die fünf Quellarten sind ok".

**Stage 1 — formula approved.** The relation is sourced (or adopted on the maintainer's authority),
the method is named, regime and limits are declared, the implementations agree: the three gates
above, without "inputs approved". Stage 1 is the formula's `status`, set by the maintainer.

**Stage 2 — inputs approved.** Derived, never set by hand, and **transitive** (maintainer, 2026-10-25:
"für die finale Freigabe muss die ganze Kette stimmen, sonst lässt es sich nicht berechnen; eine einfache
Traverse des Baums"). Every input of the formula is either (a) a supplied quantity with a **demonstrated
source in our data**, recorded on the quantity as `data:` (below), or (b) produced by formulas that satisfy
**both** stages themselves — stage 1 approved and stage 2 holding for *their* inputs, recursively. The
formulas a formula embeds (its `embeds` closure) count the same way. Only both stages, over the whole
chain, make a formula fully approved — a test oracle. A gap is reported at its root, with the formulas it
passes through: `<quantity>: no data source (the catalogue does not carry it) via airplane-components`.

**Pure data reads (maintainer, 2026-10-25).** `data:` is also allowed on a quantity produced by a
formula that is a *pure data read* — criterion: `tool: KAT`, a formula that takes its outputs from the
parts catalogue (today `airplane-components`). Such a quantity names the catalogue field it is read from
(`motor-voltage-constant: component:brushless_motor.kv_rpm_per_volt`) or, where it is computed from
catalogue fields in the same formula, the fields and defaults it rests on (`battery-voltage`). The
importer checks that each field exists. A quantity of such a formula **without** `data:` is one the
catalogue does not carry (a catalogue field no component type has); a formula consuming it reports it as unmapped in stage 2. Every other produced quantity takes
its approval from its producer and may not carry `data:`.

**Quantity status is derived, not a field.** A produced quantity is `approved` when every producer satisfies both stages over its whole chain, otherwise `draft`;
a supplied one is `approved` exactly when its `data:` is set and resolves, otherwise `unmapped`.
A `status:` in a quantity entry is a finding.

**The five kinds of data source:**

| kind | location | what it proves |
|---|---|---|
| `geometry` | a dotted property path in `docs/geometry-format/airplane-geometry.schema.json` | the geometry format carries the value |
| `component` | `<component_type>` or `<component_type>.<field>` of the component-type seed, or a column every component has (`mass_g`) | the parts catalogue carries it |
| `default` | a key of `defaults.yaml` | the canon states it with its source |
| `app` | `<Class>.<field>` of a pydantic model under `app/schemas/` | the designer enters it in the app |
| `evaluation` | a name | it is the result of the evaluation or of the selection graph (Urmodell) |

A quantity may also name `consistency:` sources — `<kind>:<location>` like `data`, validated the same way — that only check the supplied value and never supply it (`aircraft-mass`: `geometry:total_mass_kg`, #1302). They do not count for the approval; the navigator draws them in their frame marked "consistency check only".

A `geometry` source refines the cross-cutting input `airplane`, a `component` source the input `components`
(`DATA_KIND_PARENT` in `aero_kernel/canon/model.py`). The navigator draws a framed kind as one frame per
collection in the data-source column (`battery`, `brushless_motor`, `propeller`; `airplane` for geometry)
with the field sources inside; the whole-collection source (`component:battery`, `geometry:$`) is that
frame, not a node of its own. The frame carries the edge from the input and is selectable (it selects
all its fields), so selecting a quantity lights its field source and, one step further, the input.
`default`, `app` and `evaluation` sources have no parent quantity and no frame.

An unmapped input is a **finding listed in `IMPORT_REPORT.md`** ("Approval, stage 2"), not an error:
the report is the work list, and the navigator shows on every formula "formula ✓ / inputs k of n"
with the missing inputs and why (no source, or produced by a formula that is not approved).

## Machine-readable fields

Every entry carries its structure in the YAML front matter; the prose explains it. A program
that reads the canon — the `aero_kernel` importer (#1174), `scripts/check_canon.py` — reads
**only these fields, never the prose**. This section is the definition of the fields;
`aero_kernel/ARCHITECTURE.md` §8.9 cites it. The fields were added to all entries in #1181.

**Two rules hold for every field.** Field names, ids and vocabulary terms are English. And the
fields **state what the entry already says** — no value, source, world, condition or
precondition appears here that the entry does not state, and none of them is a threshold or a
pass/fail limit: the canon computes, it does not judge (A10).

Keys and values avoid YAML 1.1 booleans (`on`, `off`, `yes`, `no`, `y`, `n`), so a YAML 1.1 and a
YAML 1.2 reader see the same front matter. A parameter is never named `n` (the load factor's parameter is
`n_load`); a unit or symbol that is one of them — the newton `N`, the load factor `n` — is quoted.

### Formula entries

The existing fields (`canon`, `entry`, `kind`, `tool`, `shape`, `status`, `output`, `tags`,
`tex`, …) stay. Added:

| field | required | what it holds |
|---|---|---|
| `inputs` | always | parameter → default quantity slug, one key per input of the formula; `null` where the quantity is bound per application |
| `outputs` | always | parameter → default quantity slug, one key per output; `null` where it is produced per application |
| `applications` | only for several applications, a condition, or a constant binding | a list; each item has `id`, optional `bind` (parameter → quantity slug or `{const: <value>, source: "<citation>"}`), optional `produce` (parameter → quantity slug), optional `when` (a term of the vocabulary below; absent = always) and optional `given` (a list of quantity slugs; see below) |
| `preconditions` | only where the entry states them | a list of `{id, parameter, on_violation}` with an optional `applications: [<id>, …]`: `parameter` names an **input** parameter (the check runs before the call), `on_violation` is `warning` or `error`, `applications` names the applications the check belongs to (absent: all of them — preconditions belong to the binding) |
| `postconditions` | only where the entry states a check on a result | the same shape as `preconditions`, but `parameter` names an **output** parameter: the check runs after the call, on the inputs and all outputs — also those an application writes as `null` |
| `embeds` | only where the canonical form evaluates another canon relation inside itself | formulas whose relation the canonical form evaluates inside itself, listed directly as `<slug>`, or `<slug>.<application-id>` per application whose checks apply when the formula has several applications; transitive (the importer computes the closure); an item embeds that application as written — its bindings (quantities and constants) and its checks; a bare slug is the single default application. Every quantity the embedded applications bind is a `variables` entry, produced inside the closure, or an input of the embedder; constants are never re-bound; the embedded formula's postconditions run on every embedded evaluation, its preconditions do not; no formula with `uncertainty: interval` in the closure. Not a value edge — nothing is read from them. Tools are named by `tool:` |
| `variables` | required with `embeds`, forbidden without | quantity slugs the embedder solves for or sweeps itself (or fixes in its own canonical form); inside the closure they are always the embedder's variables, also if the embedder binds the same quantity as an input |
| `optional` | only where the entry picks its route by data, or, on a world-free catalogue read (`tool: KAT`), for an output it may return absent | a list of parameter names: an **input** parameter may arrive as `None` when neither a value nor a default exists or its producer returned it absent; an **output** parameter of a `KAT` read may be returned absent (`Absent`, the caller left the field out of the pushed components; #1575); what follows is stated per route in the entry (below) |
| `uncertainty` | only where the entry already says `interval` | `interval` (A11) |
| `worlds` | with `uncertainty: interval` | the method worlds, as the entry names them, in snake_case; with `worlds_by_fact` their union |
| `worlds_by_fact` | only where the entry states a different world set per layout (ADR 0031, #1206) | `{fact, when_true, when_false}`: `fact` a term of the `when` vocabulary below, `when_true` / `when_false` the worlds (each at least two, unique) where it holds / does not hold; the two sets together are exactly `worlds`. The kernel chooses one set from the aircraft's facts before the run; the union is never a run's world set |
| `cost` | optional, interim (O14 question 3 is open) | `instant`, `seconds` or `minutes`; set only where the entry says the computation takes minutes. Without it the importer derives `instant` or `seconds` from `tool` (ARCHITECTURE §8.7) |

**Direction tag.** The tag `direction/design` marks the entries that turn a target into a
construction quantity — the borderline cases kept in this canon by O1 (maintainer, 2026-10-05):
`cg-for-target-margin`, `stall-wing-loading-limit`, `aileron-deflection-required` (then
`aileron-throw-fraction`). Every other entry is analysis: what a given airplane does. Further design
calculations belong to the design canon (K31), not here. Like all tags it is for readers and tools (the
navigator's Analysis / Design filter). The importer carries it as the formula's `direction`; an entry without the tag has the default direction of the taxonomy.

**Parameters.** A parameter name is snake_case and local to the formula (`cl_max`, `rho`,
`v_s_cfg`), taken from the canonical form's symbols where it has them. Quantity slugs are
kebab-case and appear only as binding targets. Every input and every output of the formula has
exactly one parameter.

**Applications.** An entry without `applications:` has exactly one application: every
parameter bound to its default, condition "always". An application starts from the defaults
and overrides them with its `bind` and `produce`; after that, every input parameter must be
bound — to a quantity or to a constant with its source — and every output parameter must be
produced: bound to a quantity, or explicitly to `null` (the implementation still returns it; the
application does not expose it). An output parameter absent from the merged `produce` is an error. Two applications of one formula produce the same quantity only when its type is `per_control_surface`; their entries are united. One formula, several applications is the shape described in "One formula, several
applications" above; the preconditions belong to the binding, as described in "Preconditions
belong to the binding".

**`embeds`** lists **direct** embeds only. Embedding is transitive, and the importer computes the
closure. **Input rule:** every quantity the embedded applications bind (after defaults) is a `variables`
entry, an input of the embedder, or produced inside the closure (for example `propeller-speed`, `thrust-coefficient`,
`advance-ratio`). No formula with `uncertainty: interval` is in the closure.

**`optional`** — an absent optional parameter leads to one of three outcomes, and the entry states which
one per route: (1) a **declared method limitation** — the formula takes the route that needs no value
and a `notice` names the route (ADR 0020); (2) the **canon's own definition** — the absent
value means something stated, and there is no warning; (3) the value **is needed after all** — no
value, `missing_input`. An **absent output** of a catalogue read (#1575) is, requested directly, `not_applicable` / `not_given` naming the datum; an `optional` reader receives `None` and may take the value's default from `defaults.yaml` on the route that uses it (declared by the `notice` `catalogue_default_used`); any other reader is `missing_input` naming the datum. Routes are chosen by data, never by method worlds.

**Validity of a world** (ADR 0027 point 8, #1243) — a world whose method states a range is excluded from the interval where its own result lies outside it: the entry states the range, its source and the exclusion, and the kernel declares it with the warning `world_outside_validity` (world, value and limit). It is no field of the front matter and no failure: the other worlds form the interval; if none is left the quantity is an error. Used by the roll entries (AVL, `|pb/2V| ≤ 0.10`).

**`given`** — an application that exists only when the caller supplies certain values lists them:
`given: [<slug>, …]`. Each slug has role `input` or `target`, has no default in `defaults.yaml`, and is bound by that
application. The application exists only if all of them are supplied; otherwise it is not computed —
not computed differently. `when` speaks about the geometry, `given` about what was supplied.

**`on_violation`** says what the entry says happens when the pre- or postcondition is violated: a value
that is unsafe or must not be used → `error`; a caveat → `warning`. Where the entry does not say,
the field is `warning` and the gap is listed in `STAND.md`.

**Escalated fields.** Where the entry text does not decide a field — an ambiguous binding, a
constant without a stated source, a condition the text implies but does not state — the field is
left out and the front matter carries a comment `# ESCALATED: <reason>`. The question is with the
maintainer; `check_canon.py` reports the gap of a parameter the reason names as *open*, not as an
error. Every other gap of the entry stays an error. The importer (#1174)
cannot import such an entry until it is decided.

#### Vocabulary of `when`

Closed. Each term is a predicate over facts of the aircraft geometry; a new term needs a canon
entry that states the condition. Exception: terms over the surface-type ontology (`surface_type`,
#1187) are defined complete now, without a using entry — "Das ist doch eine klare Ontologie … gilt
nicht als unbenötigter Code" (maintainer, 2026-10-17).

| term | holds when |
|---|---|
| `has_aileron` | the geometry has at least one control surface that acts as an aileron: trailing-edge devices with `role` `aileron`, `flaperon` or `elevon`. Without it the roll quantities are `not_applicable` (`roll-rate`, `roll-rate-cruise-target`, `aileron-deflection-required`) |
| `has_no_aileron` | the complement of `has_aileron`: no trailing-edge device with `role` `aileron`, `flaperon` or `elevon`. The vocabulary has no negation (maintainer, 2026-10-27, #1275: "bei `when` bleiben und die Anzahl an Mechanismen klein halten"), so the complement is one term (`turn-sideslip`) |
| `has_horizontal_tail` | a horizontal_tail or v_tail surface (surface_type, #1187); a V-tail counts as horizontal tail (`neutral-point`, `horizontal-tail-volume`, `horizontal-tail-arm`: S_h,eff = Σ S_i·cos²ν_i, maintainer decision 2026-10-27, #1208); it also chooses the world set of `neutral-point` (`worlds_by_fact`, ADR 0031, #1206; tailless worlds textbook and AVL, ADR 0032, #1559) |
| `has_separate_flap_and_aileron` | a pure flap (`role` `flap`) and an aileron-acting surface (`role` `aileron` or `elevon`); flaperons do not count — "Man hat entweder Flaperons oder Ailerons und Flaps" (maintainer, 2026-10-17, D10) (`butterfly-approach`) |
| `has_vertical_tail` | a wing of surface_type `vertical_tail` or `v_tail` (#1187): the type follows the function, not the position or the planform, so a centre fin or tip fin typed `vertical_tail` counts and an untyped geometric fin does not (D9; `spiral-parameter`, `vertical-tail-arm`, `vertical-tail-volume`) |
| `has_elevator` | the geometry has at least one control surface that acts as an elevator: trailing-edge devices with `role` `elevator`, `elevon`, `ruddervator` or `stabilator` (an all-moving tail turns about the axis its document gives, format version 6; decision: da3Dalus agent 2026-12-24, gh-1561, scope delegated by the maintainer; for the trim it counts as the pitch control, gh-1619) (`control-surface-hinge-moments`, `elevator-trim`, `elevator-reserve`) |
| `has_flap` | the geometry has at least one surface that acts as a flap: trailing-edge devices with `role` `flap` or `flaperon` (`control-surface-hinge-moments`) |
| `has_rudder` | the geometry has at least one control surface that acts as a rudder: trailing-edge devices with `role` `rudder` or `ruddervator` (`control-surface-hinge-moments`) |

### Quantity entries

**Tags and the taxonomy.** Five tag families classify the quantities, one the formulas. Their values —
label, order, explanation and properties of each — are stated once, in [`taxonomy.yaml`](taxonomy.yaml)
(#1218); this README does not repeat them. The importer validates every tag against it and writes both
into the canon model (`module`, `point`, `stage`, `group`, `discipline` on a quantity, `direction` on a
formula, the taxonomy itself in the namespace). A quantity carries at most one tag per family (more is a
finding), and the importer requires the tags its place in the calculation asks for:

| family | which quantities carry exactly one |
|---|---|
| `module/<name>` | every quantity no formula produces (inputs and targets), and every reference |
| `stage/<name>` | every intermediate quantity — produced by a formula and consumed by another |
| `point/<name>` | every final result — a quantity no formula consumes |
| `discipline/<name>` | every derived quantity except the references |
| `group/<name>` | every reference (a quantity of a stage the taxonomy marks `reference`); inside other stages optional |

A target stands in a module that holds targets, and only a target does; a group agrees with the stage
and module the taxonomy gives it. A family the taxonomy leaves empty is not used by the canon and
accepts no tag. A new tag value is a new entry in `taxonomy.yaml`, with its explanation. The cross-cutting
modules are drawn by the navigator in their own column; the navigator reads names, order, explanations
and properties from the model and holds none of them (maintainer, 2026-10-24: the navigator is generated
from the canon alone).

**Decisions behind the values.** The sentences below are carried over word for word from the former
per-tag paragraphs; they record maintainer decisions and are the authority for the corresponding
`taxonomy.yaml` entries.

- Disciplines: "`discipline/<name>` naming the question it answers (maintainer, 2026-10-24)".
- Stages: "`stage/<name>` naming its role in the calculation chain (maintainer, 2026-10-24)".
- Groups: "A `references` quantity also carries the `module/<name>` of the cross-cutting module it derives from
  and one `group/<name>`: `air-state` (atmosphere), `weight-and-loading` (mass and balance),
  `geometry-references`, `configurations`, `powertrain-motor-propeller` and `powertrain-battery`
  (construction; the powertrain is motor, battery and propeller — `battery-voltage` belongs to motor and
  propeller, the only place it is used). A module thus holds its inputs and the references derived from
  them. The `aero-model` stage is subdivided the same way (maintainer, 2026-10-24): `aero-forces` (lift,
  drag, dynamic pressure, lift coefficient, lift-to-drag ratio), `aero-lift-curve` (slope, zero-lift angle),
  `aero-stall` (C_L,max, α_S, the stall polar), `aero-parabola` (the fitted parabola, display only). The navigator draws `references` as its own column
  right of the cross-cutting inputs — intermediate values, kept apart from the input column (maintainer,
  2026-10-24)."
- Points: "`point/<name>` naming the operating point or configuration it belongs to (maintainer, 2026-10-24)".
- Modules: "`conventions` (defined values: measurement conventions with a default in `defaults.yaml`, neither a target nor a physical input, e.g. `stall-break-fraction`, `tail-efficiency`)". "`construction`, `mass-and-balance` and `atmosphere` are
  **cross-cutting**: nearly every formula depends on them (maintainer, 2026-10-24); the navigator draws
  them upright in a column on the far left, below the top row of layer-0 modules (an XY split), and
  shows their edges only on selection."

**Tools and worlds.** `taxonomy.yaml` names every tool code a formula's `tool` field may hold and maps
every method world of a formula's `worlds` field to the tool that computes it (`aerobuildup` → `OPT`,
`avl` → `AVL`, `textbook` and `pappas` → `APP`), so that the result of a world can be tied to the
version and settings of its tool (#1221). A tool or world the taxonomy lacks is a finding.

**Probe.** A quantity that only verifies another carries `checks: <slug>` — the quantity whose value it
checks (`minimum-drag-speed-probe` checks `minimum-drag-speed`). The importer carries it; the navigator links
probe and value. The slug of a probe says nothing.

The existing fields (`canon`, `kind`, `symbol`, `unit`, `role`, `uncertainty`, `tags`; a quantity has no `status`, it is derived)
stay. Added:

| field | required | what it holds |
|---|---|---|
| `type` | always | the kind of value, from the closed set below |
| `checks` | only on a probe | the slug of the quantity the probe verifies (see Probe above); must be another quantity of the canon |
| `positive` | optional, only on `type: scalar` with role `input` or `target` (positivity is a property of a number) | `true` when the quantity is strictly greater than zero **by its definition**; omit otherwise (`false` is an error — one spelling). A default of such a quantity (`defaults.yaml`) must be > 0 (a mass, a density, gravity) — a fact about the quantity, not a design judgement (A10). A supplied value ≤ 0 is rejected. Not set where zero or a negative value is meaningful (angles, deflections, altitude, a speed that may be 0). Example: `aircraft-mass` carries `positive: true` |
| `abscissa` | required on `type: curve` and `type: curve_pair`, forbidden on every other type | the slug of the scalar quantity the curve runs over (`crow-mix`, `aircraft-mass`, `wing-station`); it must exist and be a `scalar`. The quantity is listed so that a curve says what its `x` is and in which unit; it is not an input anybody supplies |
| `at_most` | optional, only on `type: scalar` with role `input` or `target` | the largest admissible value, a number (an efficiency is at most 1). A supplied value above it is rejected (`value_above_maximum`); a default of such a quantity must not exceed it. Example: `tail-efficiency` carries `positive: true` and `at_most: 1` |
| `data` | optional; for a quantity no formula produces, or one a pure data read (`tool: KAT`) produces; on any other produced quantity it is a finding | where the quantity comes from in our data: one `<kind>:<location>` or a list of them, the kinds and locations of "Two-stage approval". The importer validates the kind and, where it can read the repository, that the location exists: a geometry path in the schema, a component type or field in the seed (`app/services/component_type_service.py`), a `defaults.yaml` key, an `<Class>.<field>` under `app/schemas/`. `evaluation` is not checked. Example: `aircraft-mass` carries `data: geometry:total_mass_kg` |

#### Validation rules — `rules.yaml` (maintainer, 2026-10-25, #1260)

"Solche Validierungsregeln gehören auch in den Kanon! Der Kanon soll unsere Anforderung genau abbilden." A
requirement on the input data and a limit of a tool are canon statements, and every threshold in them is a
parameter, never a number in the code ("Ich mag keine Magic Numbers im Code!"). They live in one file,
`rules.yaml` in the canon root, next to `defaults.yaml` but separate from it, so that input defaults and rule
parameters are not confused. The file is optional; an empty file means no rules. It is a mapping
`<rule-id>: {applies_to, kind, on_violation, criterion, codes, parameters}`:

- `applies_to` — `{quantity: <input quantity>}` (e.g. `airplane`: a requirement on the input data, checked once
  at the input, **on every path**, because a rule that hangs on a formula is skipped by a request that does not
  pass through it) or `{formula: <slug>}` (a requirement of that formula or a limit of its tool);
- `kind` — `input` (a requirement on the input data), `tool` (a stated limit of a tool: the kernel refuses what
  the tool cannot do rather than approximating it) or `probe` (the agreement tolerance of a probe with the value
  it checks);
- `on_violation` — `error` or `warning`;
- `criterion` — the rule in words; a threshold is named by its parameter;
- `codes` — the error codes the kernel reports for a violation; a test finds each of them in the kernel's code,
  so a rule cannot name a check that does not exist;
- `parameters` — `<name>: {value, unit, basis, status, source, regime, positive?, at_most?}`. `positive: true`
  and `at_most` bound the parameter as they bound a supplied quantity: the canon's value must lie inside them, and an
  override outside them is refused (`non_positive_value`, `value_above_maximum`; #1346). `basis` is `definition`, `standard`,
  `sourced` or `convention`; `status` is `adopted`, or `pending` while the value is a proposal the maintainer has
  not decided (the kernel refuses to read a pending value). `source` and `regime` are as for a default.

The caller (an expert user with a very unusual aircraft) may override an adopted parameter with
`AircraftInput.rule_overrides`, key `<rule-id>.<name>`. Every threshold the call used is declared in
`provenance.rules_used` (`{rule, parameter, value, unit, basis, overridden}`), like a default taken (ADR 0020). An
override of an unknown or a pending parameter is an `invalid_input`. The navigator shows the rules and their
parameters at the quantity or formula they guard.

Value bounds of a supplied quantity are not rules in this file: they are the quantity fields `positive` and
`at_most`. What guards the API itself (an unknown slug, a value given for a computed quantity, the time budget)
is a programming guard and stays in the code.

#### Kernel configuration — `config.yaml` (maintainer, 2026-10-26, #1299)

"Ich würde das in eine config.yaml packen, die aber nicht vom Anwender überschrieben werden kann." The numeric
tolerances of the kernel's own self-checks (AVL mesh refinement, the solver-echo checks, the stall postconditions)
are not canon statements, not rules and not defaults. They live in `config.yaml` in the canon root as
`<name>: {value, unit, guards, basis, source}` with a **closed set of keys** (the model refuses a missing or an
unknown one) and `basis` one of `solver-precision` (the digits a tool prints), `decision` (fixed by the maintainer)
or `numerical` (a margin over floating-point noise). The importer carries the file into the canon model
(`namespaces.calc.config`), so a changed value changes the model hash, the build digest and every cache key; the
kernel runs without reading YAML. There is **no override path**: no `AircraftInput` field, no rule parameter, no
value slug. The adapters report the values as solver settings of their tool in the provenance. A domain limit
(`avl-roll-rate-validity`, `hinge-line-continuity`) is not configuration: it stays an overridable rule in
`rules.yaml`.

#### Defaults — `defaults.yaml`

Defaults do not live in the quantity entries. They live in one file, `defaults.yaml` in the canon root,
as a mapping `<slug>: {value, unit, basis, source, regime}` (maintainer, 2026-10-17, #1174; `basis` added 2026-10-24, #1219):

- `value` — in the quantity's canon unit;
- `unit` — that unit, repeated so the file reads on its own;
- `basis` — what kind of value it is, one of five terms: `definition` (true by definition of the quantity,
  e.g. load factor 1 in level flight), `standard` (a published standard value: ISA, standard gravity),
  `sourced` (taken from a cited source, also where the source offers a band and the entry picks an edge)
  and `convention` (a chosen value **without a published source**, adopted on the maintainer's word,
  e.g. `stall-break-fraction`) and `start` (a defined starting value for a design, expected to be changed
  by the designer; it may be sourced, the `source` field carries the citation independently of the basis;
  e.g. `static-margin-target`, `altitude`, `limit-load-factor`, `battery-specific-energy`, `tail-efficiency`).
  Maintainer 2026-10-25 (#1258): "belegter Startwert finde ich gut". `start` is distinct from `convention`: a
  convention is fixed by us so that a calculation is defined and the designer normally does not change it;
  a starting value is meant to be set by the designer. The navigator marks every quantity whose computation
  rests on a `convention` default, and its whole downstream closure (the "Conventions" view); starting values
  get their own marker ("starting value — to be set by the designer") and their own group in the data-source
  layer, so the convention marking stays meaningful;
- `source` — the citation;
- `regime` — the ADR 0028 check of why the value holds for RC/UAV (chord Re 3·10⁴–1·10⁶, Mach ≤ 0.3,
  no wheel brakes), or `regime-independent`.

A default is also allowed as the **fallback of a derived quantity read from a catalogue field** (`data: component:...`, e.g. `cell-voltage-nominal`, `motor-efficiency`; #1245, #1290): the producer applies it where the field is absent and declares it with a `notice` (ADR 0020).

Only a value the canon states with its source gets an entry. Taking a default is visible
(INFO, `provenance.defaults_used`).

The navigator shows every default, whatever its basis (#1239): the "Defaults" view lists the quantities that carry one;
on the quantity it gives value, unit, basis, source, regime and the quantities and formulas that rest on it. The
generator fails if a default maps to no quantity of the navigator. A constant bound in an application (`{const, source}`,
e.g. `n_load` = ±1 in the stall-speed applications) is not a default: it is fixed by the application, cannot be overridden,
and is shown at the binding as a "fixed constant (not overridable)" with its source.

#### Quantity types

Closed. The unit is the unit of the values. A dimensionless quantity is written `unit: 1` — one spelling
for the whole canon (#1181); the `airplane` and `components` types carry `—` (not a number). A `polar` has a unit per
column: α in `deg`, the coefficients `C_L`, `C_D` in `1`; its `unit` field says `1`.

| type | what the value is |
|---|---|
| `scalar` | one number in the declared unit (an interval over worlds when the producer has `uncertainty: interval`) |
| `airplane` | the aircraft geometry: geometry, sections, airfoils — not a number |
| `components` | the fitted-components document: motor, battery, propeller with its APC table — not a number |
| `curve` | one value per point of a swept variable (the crow mix `s`, the mass `m`), named in the symbol. The quantity names what it runs over in `abscissa:` (a scalar quantity of the canon; the quantity's `unit` is the unit of `y`, the abscissa's unit the unit of `x`). The kernel returns it as a result: `x`, `y`, `x_quantity`, `x_unit` (gh-1424); over more than one method world it is not defined yet (`not_implemented`) |
| `polar` | the sampled whole-aircraft coefficients over angle of attack — α, C_L, C_D, of equal length — at one evaluation condition, which the slug names (A2); no `C_m`, since no formula reads it (removed with the static-margin probe, #1347) |
| `curve_pair` | two curves over the same swept variable that bound a range — a lower and an upper edge; not returnable as a result yet (`non_scalar_result`) |
| `per_control_surface` | **output only**: one value per control surface, keyed by `<wing>.<device>[_left\|_right]`: the wing's name (required, unique), the device's `name` from the geometry (derived exactly as the geometry format derives it when omitted) and `_left` / `_right` for a mirrored device, e.g. `Seitenleitwerk_links.rudder`; twin fins are separate devices; no length limit; not tied to the mixing names of #955, nor to any solver-internal name. Each entry maps the id of the producing application to a number in the declared unit, so a dual-role surface carries one value per role. Several applications of one formula may produce the same `per_control_surface` quantity; it is the union of the applicable applications' entries. A role without surfaces makes its application not applicable (`when`); when no application applies, the quantity is not applicable (the `when` rule). Two surfaces with the same key are an invalid input (`invalid_input`) |

### One example per kind

A **law** with a precondition and the single default application (`sink-rate`):

```yaml
kind: law
tool: APP
output: sink-rate
inputs: {v: flight-speed, cl: lift-coefficient, cd: drag-coefficient-parabolic}
outputs: {w_sink: sink-rate}
preconditions:
  - {id: lift_coefficient_positive, parameter: cl, on_violation: error}
  - {id: drag_coefficient_positive, parameter: cd, on_violation: error}
```

A **procedure** with declared uncertainty and a world set chosen by a geometry fact (`neutral-point`):

```yaml
kind: procedure
uncertainty: interval
tool: AVL
output: neutral-point
inputs:
  airplane: airplane
  m: aircraft-mass
  g: gravity
  rho: air-density
  v_md: minimum-drag-speed
  eta_h: tail-efficiency
outputs: {x_np: neutral-point}
worlds: [textbook, pappas, avl]
worlds_by_fact:
  fact: has_horizontal_tail
  when_true: [textbook, pappas, avl]
  when_false: [textbook, avl]
```

An **optimization** that exists only under a condition (`butterfly-approach`):

```yaml
kind: optimization
tool: OPT
output: butterfly-stall-speed-curve, butterfly-approach-speed-curve, butterfly-glide-angle-curve, butterfly-max-mix
inputs:
  airplane: null
  m: aircraft-mass
  g: gravity
  n_load: null
  rho: air-density
  mu: dynamic-viscosity
  a: speed-of-sound
  v_app: approach-speed
  delta_f_ldg: flap-deflection-landing
  delta_f_crow: crow-flap-deflection
  delta_a_crow: crow-aileron-deflection
outputs:
  v_s0_curve: butterfly-stall-speed-curve
  v_app_curve: butterfly-approach-speed-curve
  gamma_curve: butterfly-glide-angle-curve
  s_max: butterfly-max-mix
applications:
  - id: crow
    bind: {airplane: airplane-landing, n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    when: has_separate_flap_and_aileron
preconditions:
  - {id: approach_speed_positive, parameter: v_app, on_violation: error}
  - {id: crow_aileron_not_negative, parameter: delta_a_crow, on_violation: error}
postconditions:
  - {id: optimum_at_first_cl_peak, parameter: v_s0_curve, on_violation: error}
```

An **optimization** with several applications, sourced constants and
postconditions on outputs, some of them scoped to applications (`stall-speed`):

```yaml
kind: optimization
tool: OPT
output: stall-speed, max-lift-coefficient, angle-of-attack-stall, polar-stall, inverted-max-lift-coefficient, stall-speed-landing, stall-speed-takeoff, max-lift-coefficient-landing, max-lift-coefficient-takeoff
inputs: {airplane: airplane, m: aircraft-mass, g: gravity, n_load: null, rho: air-density, mu: dynamic-viscosity, a: speed-of-sound}
outputs: {v_s: null, cl_max: null, alpha_s: null, polar: null}
applications:
  - id: clean
    bind: {n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed, cl_max: max-lift-coefficient, alpha_s: angle-of-attack-stall, polar: polar-stall}
  - id: takeoff
    bind: {airplane: airplane-takeoff, n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed-takeoff, cl_max: max-lift-coefficient-takeoff, alpha_s: null, polar: null}
  - id: landing
    bind: {airplane: airplane-landing, n_load: {const: 1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); straight level flight means L = W"}}
    produce: {v_s: stall-speed-landing, cl_max: max-lift-coefficient-landing, alpha_s: null, polar: null}
  - id: inverted
    bind: {n_load: {const: -1, source: "definition of the load factor n = L/W (as stated in max-mass-structure); inverted level flight means L = −W"}}
    produce: {v_s: null, cl_max: inverted-max-lift-coefficient, alpha_s: null, polar: null}
postconditions:
  - {id: cl_max_at_stall_reynolds_number, parameter: cl_max, on_violation: error}
  - {id: alpha_range_past_inverted_stall, parameter: polar, on_violation: error, applications: [inverted]}
  - {id: optimum_at_first_cl_peak, parameter: cl_max, on_violation: error, applications: [clean, takeoff, landing]}
  - {id: optimum_at_first_cl_trough, parameter: cl_max, on_violation: error, applications: [inverted]}
```

An **optimization** that embeds other formulas — per application where the embedded formula has several —
with its own variables, a long run (`mass-envelope`):

```yaml
kind: optimization
tool: OPT
output: speed-range-over-mass, climb-rate-over-mass, max-mass-level-flight, max-mass-lift-off
inputs:
  airplane: airplane
  components: components
  m_current: aircraft-mass
  g: gravity
  rho: air-density
  mu: dynamic-viscosity
  a: speed-of-sound
  v_s_to: stall-speed-takeoff
  v_to: takeoff-speed
  k_v: motor-voltage-constant
  i_0: motor-no-load-current
  r_m: motor-circuit-resistance
  u_bat: battery-voltage
  u_cell: cell-voltage-nominal
  p_mot_max: motor-max-power
  d_prop: propeller-diameter
  eta_mot: motor-efficiency
  airplane_to: airplane-takeoff
outputs:
  speed_range: speed-range-over-mass
  roc_curve: climb-rate-over-mass
  m_max_level: max-mass-level-flight
  m_max_to: max-mass-lift-off
embeds:
  - stall-speed.clean
  - stall-speed.takeoff
  - max-level-speed
  - best-rate-of-climb
  - motor-propeller-equilibrium
  - advance-ratio-from-speed
  - propeller-table-lookup
  - thrust-at-airspeed-from-coefficient
variables: [aircraft-mass, flight-speed]
optional: [r_m, i_0, p_mot_max, eta_mot, u_bat, u_cell]
cost: minutes
preconditions:
  - {id: takeoff_speed_above_stall_speed, parameter: v_to, on_violation: error}
  - {id: current_mass_positive, parameter: m_current, on_violation: error}
```

A **fit** (`parabolic-polar-fit`):

```yaml
kind: fit
tool: OPT
cost: seconds
output: zero-lift-drag-coefficient, oswald-efficiency
inputs:
  airplane: airplane
  m: aircraft-mass
  g: gravity
  rho: air-density
  mu: dynamic-viscosity
  a: speed-of-sound
  ar: aspect-ratio
  cl_max: max-lift-coefficient
outputs: {cd0: zero-lift-drag-coefficient, e_osw: oswald-efficiency}
```

A **definition** (kind `law`) with three applications of one formula (`speed-from-stall-margin`); each binds its
margin `k_S` to a target quantity whose default in `defaults.yaml` carries the source (a constant would be written
`k_s: {const: <value>, source: "<citation>"}`):

```yaml
kind: law
tool: APP
output: approach-speed, touchdown-speed, takeoff-speed
inputs: {v_s_cfg: null, k_s: null}
outputs: {v: null}
applications:
  - id: approach
    bind: {v_s_cfg: stall-speed-landing, k_s: approach-speed-margin-target}
    produce: {v: approach-speed}
  - id: touchdown
    bind: {v_s_cfg: stall-speed-landing, k_s: touchdown-speed-margin-target}
    produce: {v: touchdown-speed}
  - id: takeoff
    bind: {v_s_cfg: stall-speed-takeoff, k_s: takeoff-speed-margin-target}
    produce: {v: takeoff-speed}
```

A **quantity** (`gravity`) — its default is in `defaults.yaml`:

```yaml
kind: quantity
symbol: g
unit: m/s^2
role: input
type: scalar
positive: true
```

### What `check_canon.py` checks

`poetry run python scripts/check_canon.py` (default: this directory) runs the dimensional check
(informational) and the structural check, which fails on any error:

- `inputs` / `outputs` are mappings with snake_case keys; every bound slug exists;
- the quantities bound in `inputs` and `bind` equal the **from** line; those in `outputs` and
  `produce` equal the **Produces** line and the `output` field;
- every quantity's **Used by** / **Produced by** line names exactly the formulas that read / write it;
- every application binds every input and produces every output — to a quantity or explicitly to
  `null` (open, not an error, when an `# ESCALATED:` reason names the parameter); `bind` / `produce` keys are parameters; constants carry a source; `when`
  terms are in the vocabulary above; `given` slugs exist, are inputs or targets without a default in `defaults.yaml`, and
  are bound by their application;
- preconditions name an input parameter, postconditions an output parameter; both say `warning` or
  `error`, and their `applications` name existing application ids of that formula; `worlds` exist exactly with
  `uncertainty: interval`; `cost` is one of the three classes;
- `embeds` items resolve to a formula or `formula.application`, and a formula with several
  applications is named per application; the closure is acyclic, holds no formula with
  `uncertainty: interval`, and satisfies the input rule; `variables` is present with `embeds` and only
  there, and every variable is read somewhere in the closure; a scalar input or target without a default
  in `defaults.yaml` that the closure binds through an embedder input but `variables` does not list is reported as an open
  warning (it may be swept or solved), never as an error — unless the embedder passes it straight through, under the same parameter name the embedded application binds it to;
- a quantity is produced by at most one application of a formula — counted on each application's effective outputs (explicit `produce` and inherited defaults) — unless its type is `per_control_surface`; `optional` names input parameters, and output parameters only of a world-free `KAT` read;
- every quantity has a `role` from the closed set and a `type` from the set above, and no `default:`
  in its front matter; `positive` is `true` (never `false`) and `at_most` a number, each only on `type: scalar` with role `input`
  or `target`, and its default in `defaults.yaml`, if any, is a number > 0 and, with `at_most`, not above it; `positive` together with an `at_most` <= 0 is an error (no admissible value);
- every `defaults.yaml` entry names an existing quantity with role `input` or `target`, carries
  non-empty `value`, `unit`, `source` and `regime`, repeats the quantity's unit, and no slug appears
  twice;
- no plain key or value is a YAML 1.1 boolean; an `# ESCALATED:` comment states its reason;
- every example above equals the front matter of the entry it names, so the examples cannot drift;
- every entry's `canon` slug equals its file name, and no two entries share a slug.

The vocabulary and the type set are read from the two tables above — this README is their only
definition.

## The paths

Chains are approved one at a time, in dependency order.

| # | path | why |
|---|---|---|
| 1 | **speeds** — `V_stall`, `V_md`, `V_min_sink`, `V_max`, `V_A`, `V_D`, the V-n envelope | the heart: every published speed, the flight envelope, the operating points and the mission KPIs hang off it |
| … | structure, mass, powertrain, stability | later — each depends on the speeds |

The spar chain is *downstream* of this one: its `M(y)` comes from an operating point
with a velocity, and its design moment is scaled by a load factor. Approving it first
would break the input-first rule.

## What this does not do

It does not decide whether the code is right. It states what right would be, so that
the question becomes answerable — by a test, by a measurement, or by flying the
aircraft and seeing whether it stalls where the canon says it does.
