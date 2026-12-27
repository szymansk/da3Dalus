# Das Geometrieformat — Rumpf und Flächen

*Wie ein Flugzeug in diesem System beschrieben wird, und wie die Parameter für eine
Konstruktion zu lesen sind.*

Begleitdatei: [`airplane-geometry.schema.json`](./airplane-geometry.schema.json) —
JSON Schema (Draft 2020-12), maschinell prüfbar.

**Format version 8** (gh-1587): an optional member `inertia_kg_m2` on every `structure_mass[]` item,
the inertia tensor of that assembly about its own `cg_m` (§10.7). With it `balance` also returns the
total inertia about the total centre of gravity (§10.8). Version 8 **only adds an optional member**:
every version 7 document is unchanged a valid version 8 document.

**Format version 7** (gh-1535, step 3): an optional top-level member `structure_mass`, the mass
and centre of gravity of each airframe assembly (a whole wing, a fuselage body, or one control
surface of a wing on its own), §10.7. With it the agent tool `balance` sums the placed
installations and the airframe into a centre of gravity and compares it with
`design_requirements.cg_target` (§10.8). Version 7 **only adds an optional member**: every version 6
document is unchanged a valid version 7 document.

**Format version 6** (gh-1544): `trailing_edge_device.rel_chord_root` / `rel_chord_tip` may be
**negative**: the section is all control surface and turns about an axis |value| chords **ahead of
its leading edge** (all-moving surface, pendulum rudder, stabilator), §6. The range is [-5, 1].
Version 6 **only widens two fields**: every version 5 document is unchanged a valid version 6
document. In an older document 0 cannot say whether the real axis lies at or ahead of the leading
edge; the calculation core then takes the leading edge and declares the hinge moment as a possible
underestimate (notice `hinge_axis_at_leading_edge_assumed`).

**Format version 5** (gh-1535, gh-1543): three optional top-level members, `installations`
(installed parts with selection, size, mass, data and, once placed, their pose), `materials` (the
strength of the spar materials) and `design_requirements` (limit loads and the CG target), §10.
Version 5 **only adds optional members**: every version 4 document is unchanged a valid version 5
document.

**Format version 4** (`x-format-version` in the schema, gh-1540): `airfoil` may be the contour
itself, `{"coordinates": [[x, y], ...]}`, instead of a reference (§4.4a), so a document can be
self-contained. Version 4 **only widens one field**: every version 3 document is unchanged a
valid version 4 document.

**Format version 3** (gh-1427): a spar may optionally carry
its cross-section (`section`) and the key of its material (`material`), §5.1. Version 3 **only
adds optional fields**: every version 2 document is unchanged a valid version 3 document (a spar
without `section` is valid and has no capacity). The document itself carries no version number
that would have to be raised, so there is nothing to upgrade.

**Formatversion 2** (gh-1187): jede Fläche trägt eine
ausdrückliche, **verpflichtende** Rolle `surface_type` (§4.0). Dokumente der Version 1
(ohne `surface_type`) werden vom Schema abgelehnt; die App schreibt das Feld bei jedem Export.

---

## 0. Was hier steht und was nicht

Dieses Dokument beschreibt **das Datenformat**: welche Felder es gibt, in welcher Einheit
sie stehen, und wie man daraus Geometrie erzeugt.

Die **Rahmenmathematik der Flächen** ist bereits an drei Stellen belegt, und ich wiederhole
sie hier nicht, sondern verweise:

| | |
|---|---|
| `docs/AerosandboxWingXSecFrame.adoc` | die Rahmentransformation je Rippe, vollständig hergeleitet |
| `docs/WingConfigRoundtripProof.adoc` | der formale Beweis, dass Hin- und Rückweg exakt sind |
| `docs/WingConfiguration.adoc` | die Segmentkette, Holme, Rudergeometrie im Detail |

Neu an diesem Dokument ist dreierlei: eine **maschinenlesbare** Fassung des Formats, die
Beschreibung des **Rumpfs** (die es bisher nirgends gab), und die **Einheitentabelle**, weil
die Einheiten nicht einheitlich sind und das die häufigste Fehlerquelle ist.

---

## 1. Koordinatensystem

Rechtshändig, der Konvention von AeroSandbox folgend:

| Achse | Richtung | wächst nach |
|---|---|---|
| $x$ | Längsachse | **hinten** (stromab) |
| $y$ | Querachse | **steuerbord** (rechte Flächenhälfte) |
| $z$ | Hochachse | **oben** |

Daraus folgt unmittelbar: Pfeilung ist ein positiver $x$-Zuwachs, V-Form ist eine Drehung
um $x$, Schränkung ist eine Drehung um $y$, und eine positive Schränkung hebt die Nase des
Profils.

Der Bezugspunkt `xyz_ref` ist der Momentenbezugspunkt, im Regelfall der Schwerpunkt.
**Er ist nicht dekorativ:** Der Neutralpunkt ist von ihm unabhängig, das Nickmoment
$C_{m\alpha}$ dagegen nicht — es wechselt das Vorzeichen genau bei
$\mathbf{x}_\mathrm{ref} = x_\mathrm{NP}$.

---

## 2. Einheiten — die Tabelle, die man gelesen haben muss

Die Grundregel lautet **Meter und Grad**. Sie hat echte Ausnahmen, und die sind nicht
willkürlich verteilt, sondern folgen der Herkunft des Feldes: Was aus der Aerodynamik
kommt, ist metrisch; was aus dem Bauteilkatalog kommt, ist in Millimetern.

| Feldgruppe | Einheit | Anmerkung |
|---|---|---|
| `xyz_le`, `chord`, `xyz`, `a`, `b`, `xyz_ref` | **m** | die eigentliche Geometrie |
| `contour` (fuselage section, gh-1349) | **m** | relative to the section's `xyz`, see 7.1b |
| `twist`, `dihedral`, alle `*_deflection_deg` | **Grad** | |
| `spare_*` (Maße, Länge, Start, Ursprung) | **m** in der API | in der **Datenbank mm**; `wing_service` rechnet beim Lesen und Schreiben um |
| `spare_vector` | — | Einheitsvektor, **dimensionslos**, wird nie skaliert |
| `spare_list[].section` (alle Maße) | **m** | cross-section of a spar (format version 3), metres in the document; see §5.1 |
| `hinge_spacing`, `side_spacing_root`, `side_spacing_tip` | **mm** | am Ruder, **nicht** umgerechnet |
| `turbulator.height_mm` | **mm** | trägt die Einheit im Namen |
| alle Felder von `servo` | **mm** | Katalogmaße eines Bauteils |
| `rel_chord_*`, `*_position_factor`, `position_root/tip`, `hinge_point` | — | dimensionslose Anteile |
| `n`, `n_lower` (Superellipsenexponenten) | — | dimensionslos |
| `installations[].position_m`, `size_m` | **m** | format version 5, §10 |
| `structure_mass[].cg_m` | **m** | format version 7, §10.7 |
| `structure_mass[].inertia_kg_m2` | **kg·m²** | format version 8, §10.7; about the item's `cg_m` |
| `installations[].rotation_deg` | **deg** | about the fixed aeroplane axes, §10.2 |
| `installations[].mass_kg` | **kg** | mass of one part |
| `installations[].specs` of a servo (`servo_length`, …) | **mm** | catalogue dimensions, as the wing servo |
| `materials[].bending_strength_pa` | **Pa** | |
| `design_requirements.cg_target.x_*_m` | **m** | `design_speed_m_s` in m/s |

Der `units`-Block am Flügel meldet `geometry_length: "m"`, `detail_length: "m"`,
`angle: "deg"`. **Er deckt die Geometrie und die Holme ab, nicht das Ruder** — die drei
Millimeterfelder oben fallen nicht darunter. Das ist keine Ungenauigkeit des Blocks: Seine
eigene Beschreibung nennt ausdrücklich nur die Holmfelder.

> **Die teuerste Verwechslung** ist der Faktor 1000 bei den Holmen. Ein Holm, dessen
> Stützmaß als `4.42` durch das System läuft, ist 4,42 **mm** in der Datenbank und
> 0,00442 **m** in der API-Antwort. Wer den Konverter umgeht und direkt am Modell liest,
> bekommt Millimeter und muss es wissen.

---

## 3. Das Flugzeugdokument

```
name            string
total_mass_kg   number | null
xyz_ref         [x, y, z]                Momentenbezugspunkt, m
wings           { "<Name>": Wing }       jede auftrieberzeugende Fläche, mit Rolle (surface_type)
fuselages       { "<Name>": Fuselage }   jeder Körper
installations   [ Installation ]         installed parts (format version 5, §10)
materials       { "<Name>": Material }   spar materials by name (format version 5, §10.4)
design_requirements  { loads, cg_target } requirements of the designer (format version 5, §10.5)
structure_mass  [ StructureMass ]        airframe masses by assembly (format version 7, §10.7)
```

Flächen und Rümpfe sind **Abbildungen über den Namen**, keine Listen — der Name ist der
Schlüssel, und die Einfügereihenfolge bleibt erhalten. Unter `wings` steht jede tragende
Fläche: Tragfläche, Höhen- und Seitenleitwerk, Canard. Unter `fuselages` steht nicht nur
der Rumpf, sondern jeder Drehkörper — Gondel, Radverkleidung, Haube.
What a body is is stated in its field `role`, the body it sits on in `attached_to` (§7.6, gh-1355).

---

## 4. Flächen

### 4.0 Die Rolle einer Fläche (`surface_type`)

Jede Fläche trägt ihre **Funktion** im Feld `surface_type`. Sie wird **nie** aus dem Namen
oder aus der Größe abgeleitet — Namen sind Nutzerdaten. Die Rolle folgt der Funktion, nicht
der Lage.

| Wert | Bedeutung |
|---|---|
| `main_wing` | genau eine je Flugzeug; liefert $S_\mathrm{ref}$, $b_\mathrm{ref}$, $c_\mathrm{MAC}$ |
| `horizontal_tail` | Höhenleitwerk |
| `vertical_tail` | Seitenleitwerk, einfach oder doppelt; auch Randscheiben und Mittelflossen, die ein Seitenruder tragen oder die Richtungsstabilität liefern |
| `v_tail` | zählt als Höhen- **und** Seitenleitwerk |
| `canard` | Nick- oder Auftriebsfläche vor dem Hauptflügel |
| `tandem_wing` | zweiter tragender Flügel; $S_\mathrm{ref}$ bleibt der des Hauptflügels |
| `winglet` | nur, wenn es als eigene Fläche modelliert ist |

**Regel „ein Hauptflügel“:** Ein Flugzeug mit Flächen hat **genau eine** Fläche mit
`surface_type = main_wing`. Doppeldecker liegen außerhalb des Formats (Version 2): ein zweiter
`main_wing` wird abgelehnt (HTTP 422). Wer einen zweiten tragenden Flügel braucht, nimmt
`tandem_wing`.

`surface_type` ist **nicht** die `role` einer Rudervorrichtung (`aileron`, `elevator`, …,
§6). Das sind zwei getrennte Vokabulare: die eine benennt eine Fläche, die andere ein Ruder
auf ihr.

Die App führt ein zusätzliches, **nicht zum Format gehörendes** Feld
`surface_type_inferred` an der gespeicherten Fläche: Es ist wahr, solange die Rolle nur von
der einmaligen Datenmigration (oder dem OpenVSP-Import) **vorgeschlagen** und noch nicht
bestätigt wurde. Es wird als Warnung ausgewiesen und im Flugzeugdokument (`GET /aeroplanes/{id}`) nicht enthalten.

### 4.1 Rippen und Segmente

Eine Fläche ist eine geordnete Kette von **Querschnitten** (`x_secs`, hier: Rippen), von
der Wurzel nach außen. $N$ Rippen bilden $N-1$ **Segmente**.

Die wichtigste Leseregel des ganzen Formats:

> **Eine Rippe trägt die Detailangaben des Segments, das an ihr beginnt und nach außen
> läuft** — nicht des Segments, das an ihr endet.

Also gehören `x_sec_type`, `tip_type`, `number_interpolation_points`, `spare_list`,
`trailing_edge_device` und `turbulator` jeweils zum **äußeren** Nachbarsegment. Die
**letzte** Rippe ist ein reiner Abschluss und darf keines dieser Felder tragen; das prüft
`AsbWingSchema.validate_last_xsec_has_no_segment_details` und weist es sonst ab.

### 4.2 Schränkung ist kumulativ, V-Form ist ein Zuwachs

Das ist die Asymmetrie, an der man sich schneidet, wenn man sie nicht kennt:

| Feld | Bedeutung an Rippe $k$ |
|---|---|
| `twist` | **absolute** Schränkung gegen die $x$-Achse |
| `dihedral` | **Zuwachs** der V-Form an genau dieser Rippe — außer an der Wurzelrippe, wo er der absolute Anfangswinkel ist |

Die kumulative V-Form ist also $\gamma_k = \sum_{i \le k} \texttt{dihedral}_i$, die
kumulative Schränkung dagegen steht direkt da.

Warum `dihedral` überhaupt gespeichert wird, obwohl man es aus den Positionen ausrechnen
könnte: Die **Drehung der Endrippe verschiebt keine weiter außen liegende Station** und
hinterlässt deshalb keine Spur in `xyz_le`. Ohne das Feld ginge sie beim Rundlauf verloren
(gh-951). Bei Altbeständen ist es `null`, dann gilt der aus der Geometrie abgeleitete Wert.

### 4.3 Von den Stationen zur Konstruktionskette

Konstruiert wird nicht aus absoluten Stationen, sondern aus einer **relativen Kette** je
Segment: Länge, Pfeilung, V-Form-Zuwachs, Einstellwinkel-Zuwachs. Die Umrechnung ist
geschlossen.

**Vorwärts** — aus der Kette die Positionen. Mit $\gamma$ als laufender V-Form und
$\theta$ als laufender Schränkung, beide an der Wurzel beginnend:

$$\mathbf{p}_{k+1} = \mathbf{p}_k + R_x(\gamma_k)\begin{pmatrix}\mathrm{sweep}_k\\[2pt] \mathrm{length}_k\\[2pt] 0\end{pmatrix}$$

$$\gamma_{k+1} = \gamma_k + \mathrm{dihedral}_{k}^{\mathrm{tip}}, \qquad
\theta_{k+1} = \theta_k + \mathrm{incidence}_{k}^{\mathrm{tip}}$$

und der Rahmen der Rippe $k$ ist

$$H_k = T(\mathbf{n})\; T(\mathbf{p}_k)\; R_x(\gamma_k)\; R_y(\theta_k)$$

mit $\mathbf{n}$ als Nasenpunkt der Fläche.

**Rückwärts** — aus den Positionen die Kette. Mit $\Delta_k = \mathbf{xyz\_le}_{k+1} - \mathbf{xyz\_le}_k$:

$$\mathrm{sweep}_k = \Delta_{k,x}, \qquad
\mathrm{length}_k = \sqrt{\Delta_{k,y}^2 + \Delta_{k,z}^2}, \qquad
\gamma_k = \operatorname{atan2}(\Delta_{k,z},\, \Delta_{k,y})$$

Der Zuwachs folgt durch Differenzbildung: $\mathrm{dihedral}_k = \gamma_k - \gamma_{k-1}$
und $\mathrm{incidence}_k = \mathrm{twist}_k - \mathrm{twist}_{k-1}$.

**Die Eigenschaft, die das alles trägt: Die Schränkung geht nicht in die Positionen ein.**
Die Positionskette benutzt ausschließlich $R_x(\gamma)$; $R_y(\theta)$ dreht nur das Profil
in seiner Ebene. Deshalb ist die V-Form aus den Positionen eindeutig rückgewinnbar, ohne
von der Schränkung verunreinigt zu sein — und deshalb ist die Umkehrung oben schlichte
Arithmetik statt einer Matrixzerlegung. Der Beweis steht in
`docs/WingConfigRoundtripProof.adoc`.

Die Pfeilung darf wahlweise als **Strecke** oder als **Winkel** angegeben werden; die
Kette rechnet dann $\mathrm{sweep} = \mathrm{length}\cdot\tan(\text{Winkel})$.

### 4.4 Das Profil

`airfoil` verweist auf eine Selig-`.dat`-Datei, als Pfad im Repository oder als URL. Die
Sehne kommt **nicht** aus der Datei, sondern aus `chord`; die Profildatei liefert die
normierte Kontur, die damit skaliert wird. `number_interpolation_points` steuert, wie viele
Zwischenprofile beim Loften eingesetzt werden — hochsetzen, wo ein Segment stark schränkt
oder zuspitzt. Das kostet Rechenzeit in der CAD-Erzeugung, nicht Genauigkeit in der
Analyse.

### 4.4a Inline airfoils (format version 4, gh-1540)

`airfoil` is either a reference string (a path to a Selig `.dat` file, an http(s) URL or a NACA
designation) or the contour itself:

```json
"airfoil": {"coordinates": [[1.0, 0.0], [0.5, 0.06], [0.0, 0.0], [0.5, -0.06], [1.0, 0.0]]}
```

- Points are `[x, y]` in **Selig order**: the upper surface from the trailing edge to the
  leading edge, then the lower surface back to the trailing edge; normalised to chord 1 (the
  chord comes from `chord`, as with a file). At least 3 points; the object has no other key.
- A reference names a file that exists only in the instance that has it. A document with
  inline contours carries everything it needs, which is why the agent interface
  (`/mcp-agent`) hands out documents with inline contours by default (`get_geometry`,
  `airfoils: "inline"`; `"reference"` keeps the stored references). The state hash
  (`geometry_sha256`) is always taken over the inline document, so a changed contour changes it.
- Written with `put_geometry`, an inline contour is stored as a `.dat` file named by its
  content: `airfoil-<first 12 hex digits of the SHA-256 of the compact JSON of the points as
  floats>.dat`. Equal contours share one file; an existing file is never overwritten. The
  stored aircraft refers to that file, and reads back with the same contour.
- **NACA designations in inline mode** (gh-1555). In `get_geometry` inline mode a NACA 4-digit
  designation (`naca` + four digits, case-insensitive, thickness above `00`; `naca0012`,
  `NACA2412`) is replaced by the contour the kernel itself flies for it, so the document needs no
  generator. The contour is AeroSandbox's NACA 4-digit generator (`asb.Airfoil(name="naca0012")`,
  AeroSandbox 4.2.9): **399 points**, Selig order (upper surface from the trailing edge to the
  leading edge, then the lower surface back), chord 1, an **open trailing edge** (for `naca0012`
  the first point is (1.0, +0.00126) and the last (1.0, -0.00126); for a cambered designation
  the two trailing-edge points differ slightly in x as well, e.g. `naca2412` starts at
  (1.00008, +0.00126)). A reader that keeps the name instead of the inline contour must
  reproduce exactly this generator and these conventions. `airfoils: "reference"` keeps the
  designation string; any string that is neither an airfoil the application resolves nor a
  designation the kernel accepts is an error naming the airfoil in both modes (the state hash is made over the inline
  document, and a document never carries a name where the coordinates belong).
- **Round trip.** `put_geometry` does not recognise a contour that equals a designation's: it
  stores it as a content-named airfoil (a closed row of the airfoil table) like any other inline contour. The copy therefore reads back
  the same inline document (and, renamed back, the same `geometry_sha256`), while its
  `airfoils: "reference"` document names the airfoil `airfoil-<12 hex>`
  where the original named `naca0012`; the designation is lost in the copy, the contour is not.

---

## 5. Holme

Ein Holm wird über seine **Achse** definiert: `spare_origin` als Startpunkt und
`spare_vector` als Einheitsrichtung. Beide werden im Regelfall **gelöst, nicht eingegeben**
— aus `spare_position_factor` (Lage in der Sehne) und dem Modus.

Der Ursprung liegt auf der **Skelettlinie** an der gewünschten Sehnenposition, nicht auf der
Profiloberfläche: Er entsteht aus dem Ebenenursprung plus Sehnenanteil in $x$-Richtung plus
der dortigen Wölbungshöhe in $z$-Richtung.

Die Modi unterscheiden sich darin, **was an einem Knick geschieht** — und das entscheidet,
ob der Holm ein einziges gekauftes Rohr sein kann:

| Modus | Achse | |
|---|---|---|
| `standard` | Wurzel zu Spitze **dieses** Segments | jedes Segment hat seinen eigenen Holm |
| `standard_backward` | Wurzel des **ersten** zugehörigen Segments zur Spitze dieses Segments | **ein durchgehender gerader Holm** über mehrere Segmente |
| `orthogonal_backward` | wie oben, aber die Achse wird in der Wurzelebene rechtwinklig gestellt | Holm steht senkrecht in der Wurzelrippe — wichtig für einen steckbaren Übergang |
| `follow` | übernimmt die Achse des Holms **gleichen Index** aus dem Nachbarsegment | die Fortsetzung eines `*_backward`-Holms |
| `normal` | entlang der Segment-$y$-Achse, oder explizit vorgegeben | der einzige Modus, in dem `spare_vector` eine **Eingabe** ist |

Zwei Dinge, die man daraus wissen muss. Erstens: **Der Listenindex trägt Bedeutung.** Ein
`follow`- oder `*_backward`-Holm bezieht sich auf den Holm mit **demselben Index** im
Nachbarsegment — die Reihenfolge in `spare_list` ist also Teil der Konstruktion, nicht bloß
Darstellung. Zweitens: Bei `normal` ist `spare_origin` ein **Versatz** gegenüber dem
Segmentursprung, in allen anderen Modi ein absoluter Punkt.

Fehlt `spare_position_factor`, setzt die Kette beim Lösen 0,25 ein.

### 5.1 Section and material of a spar (format version 3, gh-1427)

*(This subsection is in English, as all new in-tree documentation is, ADR 0029.)*

A spar may carry two optional fields next to the pocket fields. They describe **the spar
itself**; the pocket fields describe the cut-out in the ribs and stay unchanged and independent
of them.

```json
{
  "spare_support_dimension_width": 0.006, "spare_support_dimension_height": 0.016,
  "spare_position_factor": 0.25, "spare_mode": "standard",
  "section": {"shape": "tube", "outer_diameter": 0.016, "wall_thickness": 0.001},
  "material": "carbon_tube"
}
```

`section` is a union tagged by `shape`. **Every dimension is metres.**

| `shape` | fields | section modulus `W` about the chordwise axis |
|---|---|---|
| `rod` | `diameter` | `π d³ / 32` |
| `tube` | `outer_diameter` `D`, `wall_thickness` `t` (inner `d = D − 2t`) | `π (D⁴ − d⁴) / (32 D)` |
| `rectangular` | `width` `b`, `height` `h` | `b h² / 6` |
| `capped` | `width` `b`, `height` `H`, `flange_thickness` `t` (gap `h = H − 2t`) | `b (H³ − h³) / (6 H)` |

* **Bending axis.** The spar bends about the **chordwise** axis. `height` is measured in the
  **airfoil thickness direction**, `width` across the chord. `height` is the dimension that
  enters `W` squared (rectangular) or cubed (capped).
* **`capped` is two flanges.** An upper and a lower flange, each `width` wide and
  `flange_thickness` thick, flush with the outer `height`. **Only the flanges carry bending;
  the web between them does not count** (the same definition as the app's capped formula, which
  is conservative against a real web). `rod` uses the exact `π d³ / 32`, not the `d³ / 10`
  rule of thumb.
* **A spar without `section` is valid and has no capacity.** The kernel never infers a section
  from the pocket.
* **One section per segment: the smallest.** The `section` of a spar entry is the **smallest**
  section the spar has within that segment; the producer of the document is responsible for
  that. The kernel holds it constant over the whole segment and never interpolates (the last
  rib carries no spars). A tapering spar is therefore written per segment with its smallest
  (outboard) dimensions, which is conservative.
* **`material`** is a plain key into the **components'** `materials` table (components contract
  `schema_version` 3), not a storage id. The strength is catalogue data, pushed with the
  components; it is not part of this document. The kernel reads the **published breaking
  strength in bending** and applies **no safety, resistance or knock-down factor**.
* **Validity.** All dimensions > 0; `wall_thickness` < `outer_diameter / 2`;
  `flange_thickness` < `height / 2` (error `invalid_spar_section`; JSON Schema cannot compare two
  fields, so the kernel enforces these two). `spare_start` ≥ 0, `spare_length` > 0 where given,
  `spare_position_factor` in [0, 1], a given `spare_vector` not zero (`invalid_spar_extent`).
* **Segment ownership.** A spar entry is consulted only at stations of its own segment
  (`y_i ≤ y < y_(i+1)` of the ribs' leading edge; the last segment also owns the outer rib), so a
  spar that continues through several segments (`*_backward`, `follow`) is counted once, by the
  entry of the segment that contains the station.
* **Spanwise extent, as the creator builds it.** `VaseModeWingCreator._create_spare_shape`
  (`VaseModeWingCreator.py:807-819`) places a plane at `spare_origin` with the normal
  `spare_vector`, moves it by `spare_start` along the normal, extrudes `spare_length` (`null`:
  far beyond the segment) — **in both directions when `spare_start` is 0** — and intersects the
  result with the segment. So the spar exists over the axis coordinates
  `[spare_start, spare_start + spare_length]` (`[−length, +length]` when `spare_start` is 0, open
  ended when `spare_length` is `null`), inside its segment; `spare_start` 0 with no length is the
  whole segment and needs no axis. The axis is read as the construction reads it
  (`WingConfiguration.py`): a given `spare_vector` is the direction, normalised (`:339`,
  `:367-368`); `standard` without a vector runs between the chord position `spare_position_factor`
  of the root rib and of the tip rib (`:157-177`; the kernel takes it from the ribs' leading-edge
  points and chords, ignoring twist and camber, second order); `normal` without a vector follows
  the segment plane's y axis (`:334-335`, the leading-edge line projected on the yz plane). The
  origin is an offset from the segment root for `normal` (`:345`) and an absolute point for
  `standard` (`:369-372`). The chained modes `follow`, `standard_backward` and
  `orthogonal_backward` (`:303-327`, `:348-352`) cannot be placed from the document when
  `spare_start` or `spare_length` is given: that is a declared failure
  (`spar_extent_not_determinable`) naming the mode; their full-segment extent is fine.
* **Which spar bends the wing.** The **front spar alone carries the bending** (spec BR-W16: the
  rear spar carries the torsion); capacities are not added. At a station the front spar is the
  spar with the smallest `spare_position_factor` among those **present at that station** (a spar
  that has ended by `spare_start` / `spare_length` is not present; the remaining one is then the
  front spar). If the front spar present has no `section`, the capacity there is **unknown**; the
  rear spar never stands in for a present front spar. With several spars present, every one needs a
  distinct, finite position, otherwise the station fails (`front_spar_not_determinable`).
* **Ignored.** The spar's angle to the y axis (sweep, dihedral, the vectors of the modes) does not
  enter the capacity `W · strength`; it only places the extent. Compared with the bending moment
  about the y direction, a spar inclined by `a` carries `cos a` times it, so the omission is
  conservative by that factor.
* **Not covered:** buckling, stiffness, the modulus of elasticity, attachments (BR-W18).

---

## 6. Ruder, Turbulator, Servo

### Ruder

Zwei Darstellungen desselben Gegenstands, und sie haben verschiedene Aufgaben:

- `trailing_edge_device` — die **Konstruktion**: Scharnierlage, Spalte, Anschläge,
  Scharniertyp, Servoeinbau.
- `control_surface` — die **Aerodynamik**: nur `hinge_point`, `symmetric`, `deflection`,
  `name`. Es ist eine **Projektion** des ersten und wird daraus abgeleitet. Nicht
  unabhängig setzen.

Die Scharnierlinie darf wandern: `rel_chord_root` und `rel_chord_tip` dürfen sich
unterscheiden, dann ist sie gegenüber der Sehnenlinie gepfeilt. Fehlt der Spitzenwert, gilt
der Wurzelwert.

**One hinge position per shared rib (gh-1582).** Where two segments of one control surface meet
at a rib, the tip value of the inner segment and the root value of the outer segment must give
the **same** hinge position there (canon rule `hinge-line-continuity`: equal within 1e-8 m, i.e.
the same number, not a reading tolerance). An exporter that reads the hinge per segment writes
one of the two values on both sides. A document with a jump is refused for the roll rate and the
hinge moments (`hinge_line_discontinuous`; the error states the jump and its position), because
the calculation core does not pick one of two values silently.

**Hinge ahead of the leading edge (format version 6, gh-1544).** `rel_chord_*` is
(x_hinge − x_le) / chord at the rib and may be negative: the whole section is control surface and
turns about an axis |value| chords ahead of its leading edge (a rudder above the fin, a
stabilator, a pendulum rudder; real axes lie up to about 0.75 chord ahead). 0 is the axis at the
leading edge. Values below −5 are refused (`implausible_hinge_position`): such ratios come only
from tip sections of almost no chord, which belong outside the control surface. The values of all
ribs of one device must describe **one straight axis** (a device with a negative value whose axis
points do not lie on one line is refused for the hinge moment, `hinge_axis_kinked`); a device that
is hinged inside the chord on the fin and all-moving above it is one device on one axis. Every
other calculation (roll, flap, lateral) treats a negative value as 0: the whole section deflects.

Bei den Ausschlägen zwei Sorten auseinanderhalten: `positive_deflection_deg` und
`negative_deflection_deg` sind **Anschläge**, `deflection_deg` ist der **Zustand**, in dem
gerade gerechnet wird.

Vorzeichen von `deflection_deg`, wie die Berechnung es liest: bei Höhenruder und Klappe ist
**Hinterkante nach unten positiv**, ein Höhenruder-Ausschlag nach oben ist also negativ. Beim
Querruder ist ein positiver Befehl ein Rollen nach rechts: die rechte Hinterkante geht nach
oben, die linke nach unten. Beim Seitenruder ist positiv ein Gieren nach rechts (Hinterkante
zum +y-Rand am Seitenleitwerk; beim V-Leitwerk rechte Hälfte unten, linke oben). Eine
Wölbklappe (`flaperon`) trägt beides: der Klappenausschlag ist die symmetrische Vorspannung
(Hinterkante unten positiv), der Rollbefehl liegt darauf.

`trailing_edge_offset_factor` skaliert die **Freimachung der Rippe** hinter der
Scharnierlinie:

$$\text{Freimachung} = \max\bigl(c_\mathrm{root}(1-\mathrm{rel\_chord\_root}),\;
(c_\mathrm{tip}+\mathrm{sweep})(1-\mathrm{rel\_chord\_tip})\bigr)\cdot f$$

$f = 1{,}0$ ist genau die Rudertiefe, $f = 1{,}2$ hält ein Fünftel mehr Luft. **Es ist kein
Anteil zwischen 0 und 1** — die Bestandsdaten laufen von 1,0 bis 1,2.

Die drei Mischfelder betreffen nur Doppelrollen. `mix_gain_primary` und
`mix_gain_secondary` sind AVL-Verstärkungen auf der symmetrischen bzw. antisymmetrischen
Achse und nur bei `elevon`, `flaperon` und `ruddervator` sinnvoll. `differential_ratio` ist
**reine Darstellung**: Es verändert die Trimm- und Aerodynamiklösung nicht.

### Turbulator

Ein Zackenband, Punkte oder ein Faden auf der **Oberseite**, einer je Segment. Die
Positionen sind $x/c$, also dimensionslos; nur `height_mm` ist eine Länge und trägt die
Einheit im Namen. `enabled: false` behält die Definition, baut sie aber nicht.

### Servo

Alle Maße in **Millimetern**. Das Objekt beschreibt die Hüllform eines Katalogbauteils —
Körper, Befestigungslasche, Kabelaustritt, Schraubloch — und daraus wird die Tasche
gefräst. `component_id` verweist zurück in die Bauteilbibliothek. Null ist als Maß erlaubt,
wenn es noch nicht bekannt ist.

---

## 7. Rumpf

### 7.1 Die Superellipse

Ein Rumpf ist eine Kette von Querschnitten, die entlang $x$ gelotet werden. Jeder
Querschnitt ist eine **Superellipse** (Lamé-Kurve):

$$\left|\frac{y}{a}\right|^{n} + \left|\frac{z}{b}\right|^{n} = 1$$

| | |
|---|---|
| $a$ | **Halb**achse in $y$ — halbe Breite, nicht Breite |
| $b$ | **Halb**achse in $z$ — halbe Höhe, nicht Höhe |
| $n$ | Exponent |

Der Exponent ist der Formregler: $n = 2$ ist die gewöhnliche Ellipse, $n < 2$ zieht die
Kontur zur Raute ein, $n > 2$ füllt sie zum gerundeten Rechteck auf. Für $n > 2$ spricht man
auch von einer **Hyperellipse**. Im Bestand reicht die Spanne von 1,04 bis 50,0 — der obere
Wert ist ein importierter Kastenquerschnitt.

Aus OpenVSP kommend gilt $a = \texttt{Ellipse\_Width}/2$ und
$b = \texttt{Ellipse\_Height}/2$. Die Achszuordnung ist über den ganzen Stapel festgelegt
(gh-706): $a \to$ AeroSandbox `width`, $b \to$ `height`, $n \to$ `shape`.

### 7.1a Oben und unten verschieden (`n_lower`, gh-1157)

Ein Querschnitt darf unterhalb der Mittellinie einen **eigenen Exponenten** tragen:

$$z \ge 0:\ \left|\frac{y}{a}\right|^{n} + \left|\frac{z}{b}\right|^{n} = 1, \qquad
z < 0:\ \left|\frac{y}{a}\right|^{n_\mathrm{lower}} + \left|\frac{z}{b}\right|^{n_\mathrm{lower}} = 1$$

| | |
|---|---|
| `n_lower` | Exponent der **unteren** Hälfte; `null` oder fehlend heißt: wie `n` |

Beide Hälften teilen sich $a$ und $b$ und treffen sich in $(\pm a, 0)$; die Kontur bleibt
geschlossen. So beschreibt man einen Rumpf, der **unten eckig** (Kastenboden, großes
$n_\mathrm{lower}$) und **oben gerundet** ($n = 2$) ist. In OpenVSP entspricht das der
Super-Ellipse mit ausgeschaltetem `Super_TopBotSym`; der Import übernimmt dann
$n_\mathrm{lower} = (\texttt{Super\_M\_bot} + \texttt{Super\_N\_bot})/2$.

Die Fläche ist die halbe Summe der beiden vollen Superellipsen:

$$A = 2ab\left[\frac{\Gamma(1+\tfrac{1}{n})^{2}}{\Gamma(1+\tfrac{2}{n})}
+ \frac{\Gamma(1+\tfrac{1}{n_\mathrm{lower}})^{2}}{\Gamma(1+\tfrac{2}{n_\mathrm{lower}})}\right]$$

AeroSandbox kennt nur einen Exponenten je Schnitt. Der Konverter baut deshalb eine eigene
Schnittklasse (`app/converters/split_superellipse.py`), die Kontur und Umfang je Hälfte
rechnet; ihr `shape` ist der **flächengleiche** Exponent. Wer nur `shape` liest — die
Zwischenschnitte von AeroSandbox oder die Serialisierung des CAD-Rumpfs — behält damit die
Querschnittsfläche, verliert aber die Form der Unterseite.

### 7.1b Measured outline (`contour`, gh-1349)

A super-ellipse cannot describe a real former: a low widest point, straight tapered sides, a
narrow back, a flat bottom with a turtle deck, a wing-saddle notch, an offset canopy (Bf 109,
Fw 190, kit fuselages). A section may therefore carry its **measured outline** as points:

```json
{"xyz": [0.42, 0, 0.01], "a": 0.028, "b": 0.048, "n": 2.4, "n_lower": 6.0,
 "contour": [[0.0, -0.048], [0.0102, -0.0479], ..., [-0.0102, -0.0479]]}
```

| | |
|---|---|
| `contour` | list of `[y, z]` pairs in **metres**, **relative to `xyz`**; `null` or absent: the section is the super-ellipse |

**Format** (maintainer, 2026-11-04).
- The contour is the **full outline as a closed loop** around the section. Nothing is mirrored and
  no symmetry is assumed: an asymmetric or concave former is stored as it is.
- The segment from the last point back to the first is **implicit**. Do **not** repeat the first
  point at the end.
- The start point is the writer's choice. Starting at the bottom is recommended. Point `i` of one
  section is lofted to point `i` of the next, as with airfoil coordinates, so the writer starts
  every section at the corresponding place. It resamples by arc length and keeps sharp corners
  as points of their own.

**Rules.** A violation is refused (HTTP 422 in the app, `invalid_input` in the aero kernel), both
with the path of the offending point or contour:

1. at least **3 points** (canon rule `fuselage-contour.min_contour_points`, the geometric minimum
   of a polygon);
2. a **simple polygon**: no repeated consecutive point (the last and the first count as
   consecutive), and no two segments that cross or touch other than at their shared vertex, the
   implicit closing segment included;
3. **counter-clockwise** in the y-z plane (`y` to the right, `z` up, as seen from behind the
   aircraft): the signed (shoelace) area is positive. Every section therefore runs the same way;
4. **all or none per fuselage:** if one section of a fuselage has a contour, every section has
   one, and all have the **same number of points**;
5. **degenerate ends:** only the **first or the last** section may close the body with a
   degenerate contour of that same point count: a **point** (all points identical) or a **line**
   (all points exactly collinear, e.g. a vertical trailing edge: write the same `y` for every
   point). Rules 2 and 3 do not apply to it. A degenerate contour at any other section is refused,
   because it would pinch the body.

No tolerance is applied and nothing is repaired: an invalid contour is refused, never resampled
or clamped (ADR 0020).

**`a`, `b`, `n`, `n_lower` stay as the fit.** The solvers (AeroSandbox `FuselageXSec`, the AVL
body, the drag estimate) keep using them; nothing derives area, perimeter or wetted area from
the contour (ADR 0022). The contour wins for **display** (outline, 3D view, import preview) and
for the **CAD loft** (slice 2 of gh-1349). `a` and `b` are whatever the writer sends; they are not
checked against the contour.

**No fit check.** The fit is not compared with the contour: the contour exists because the fit
deviates from the real shape, so a deviation is expected and is no warning (maintainer,
2026-11-04).

**Mirrored bodies.** A fuselage with `symmetric: true` is mirrored about `y = 0`. Its mirror image
negates `y` of every contour point and reverses their order, so it stays counter-clockwise.

### 7.2 Die Kontur erzeugen

Für die Konstruktion braucht man die Punktfolge, nicht die implizite Gleichung:

$$y(t) = a\,\operatorname{sgn}(\cos t)\,\lvert\cos t\rvert^{2/n}, \qquad
z(t) = b\,\operatorname{sgn}(\sin t)\,\lvert\sin t\rvert^{2/n}, \qquad t \in [0, 2\pi)$$

Mit `n_lower` gilt für $\sin t < 0$ dieselbe Formel mit $n_\mathrm{lower}$ statt $n$.

Die Signum-Faktoren sind nötig, weil der Betrag in der impliziten Form die Vorzeichen
verwirft; ohne sie bekommt man nur den ersten Quadranten.

**Hinweis zur Stützstellenwahl:** Bei großem $n$ liegen gleichverteilte $t$ in den Ecken zu
dünn. Bei $n = 50$ und 400 000 Punkten lag eine numerische Flächenberechnung noch 3 % unter
dem exakten Wert. Wer solche Querschnitte lotet, verteilt die Stützstellen nach Bogenlänge
statt nach $t$.

Die eingeschlossene Fläche ist geschlossen angebbar und nützlich für Volumen und
Querschnittsverlauf:

$$A = 4ab\,\frac{\Gamma\!\left(1+\tfrac{1}{n}\right)^{2}}{\Gamma\!\left(1+\tfrac{2}{n}\right)}$$

Für $n = 2$ ergibt das $\pi ab$, für $n \to \infty$ geht es gegen $4ab$, das umschriebene
Rechteck. Beides numerisch nachgerechnet.

### 7.3 Was das Format nicht kann

**Ein Querschnitt steht immer senkrecht zur $x$-Achse.** Es gibt kein Feld für eine
Schnittnormale, und beide Konverter setzen sie fest auf $[1, 0, 0]$. Ein geneigter Schnitt
— etwa an einem stark abfallenden Heck — lässt sich nicht ausdrücken; man nähert ihn über
dichtere Stationen an.

Was man ausdrücken kann, ist ein **versetzter** Schnitt: `xyz` ist der Mittelpunkt, und
seine $y$- und $z$-Anteile verschieben ihn. So entstehen ein hängender Bug oder ein
hochgezogenes Heck.

`a` oder `b` dürfen **null** sein. Das ist ein entarteter Schnitt, der den Körper zu einer
Linie oder einem Punkt schließt — im Bestand 18 bzw. 16 Zeilen. Wird ein **ganzer** Körper
dadurch volumenlos, fängt ihn der Entartungsschutz ab und nimmt ihn mit einer Warnung aus
dem Aeromodell heraus (gh-790), statt die Analyse scheitern zu lassen.

### 7.4 Zwei Darstellungen nebeneinander

| | wozu |
|---|---|
| `x_secs` | das **vereinfachte** Modell für Widerstand, Auftriebsverteilung und Einbauplanung |
| `step_path` | die **genaue** Fläche aus dem Import, pro Körper exportiert (gh-729) |
| `solid_step_path` | dieselbe Geometrie **vernäht und geheilt** zum geschlossenen Volumen (gh-731) |

Keine der drei ist aus einer anderen abgeleitet, und keine ersetzt die andere. Boolesche
Konstruktionsarbeit — Akkuschacht, Servoaufnahme, Rohrdurchführung — braucht den
geschlossenen Volumenkörper; die Superellipsen genügen dafür nicht. Umgekehrt ist der
STEP-Körper für eine schnelle Widerstandsabschätzung zu schwer. `null` heißt jeweils, dass
der Körper nicht aus einem `.vsp3`-Import stammt oder das Vernähen nicht gelang.

### 7.5 Spiegelung

`symmetric` bedeutet beim Rumpf etwas anderes als bei der Fläche. Es ist **standardmäßig
falsch**, weil der Hauptrumpf selbst auf der Symmetrieebene liegt und nicht gespiegelt
werden darf. Gesetzt wird es für **paarweise** Nebenkörper, von denen nur eine Seite
gespeichert ist: Fahrwerksbeine, Radverkleidungen, Motorhauben (gh-715).

### 7.6 Role and attachment of a body (`role`, `attached_to`, gh-1355)

Every body under `fuselages` is the same kind of object: a chain of sections. What a body **is**
— the main fuselage, its canopy, an engine nacelle, a wheel fairing — is stated explicitly, never
guessed from its name (ADR 0020; maintainer, 2026-11-05):

```json
"fuselages": {
  "fuselage": {"name": "fuselage", "role": "fuselage", "x_secs": [...]},
  "canopy":   {"name": "canopy",   "role": "canopy", "attached_to": "fuselage", "x_secs": [...]}
}
```

| | |
|---|---|
| `role` | `fuselage` · `canopy` · `nacelle` · `fairing` · `pod` · `spinner` · `other`; absent: `fuselage` |
| `attached_to` | the **name** (the key under `fuselages`) of the body this one sits on; `null` or absent: none |

`fuselage` is a main body; `canopy` the canopy or cabin hood on another body; `nacelle` an engine
nacelle or cowling; `fairing` a wheel or strut fairing or a fillet; `pod` an external pod;
`spinner` the propeller spinner on the motor of another body (§7.7, gh-1375); `other` anything
else. A document without these fields is unchanged: every body is a
`fuselage` that sits on nothing.

**Rules.** A violation is refused (HTTP 422 in the app, `invalid_input` in the aero kernel, canon
rule `body-attachment`), both with the path of the offending field:

1. `attached_to`, when set, names **another existing body** of the same aircraft — not itself —
   and the chain of `attached_to` has **no cycle** (kernel code `invalid_body_attachment`, path
   `….attached_to`);
2. a body of role **`canopy` has `attached_to`** (same code and path); so does a `spinner`
   (§7.7); for every other role it is optional;
3. a canopy's **x range** — from the smallest to the largest `xyz[0]` of its sections — lies
   **inside its parent's**, ends included, without tolerance (kernel code
   `canopy_outside_parent`, path `….x_secs[i].xyz[0]` of the section outside). The ranges are
   compared only when both bodies have at least `minimum-sections.min_sections` sections with
   finite positions; a body with fewer is refused by `too_few_sections` anyway.

Nothing else is checked: neither whether several bodies on the symmetry plane lack `symmetric`,
nor whether a body called "canopy" lacks the role, nor whether a canopy's contour describes only
its visible part.

**Canopy convention** (as the plan importer writes it). `a` and the **top edge** are the real
canopy; the centre `xyz[2]` lies at the **joint height** on the parent; `n_lower = 1`, so the
lower half is a wedge that lies **inside** the parent and is never built. Only the part outside
the parent is real geometry. With a `contour` (§7.1b, a full closed loop) the writer may
describe just the visible part instead.

A canopy's parent is **not itself a canopy** (rule 2, same code and path): the solvers fold every
canopy into one parent.

**In the solvers: only the visible part of a canopy counts** (gh-1355 slice 2, canon rule
`canopy-merge`, maintainer decision 2026-11-05 — no textbook method: Scholz and Sadraey have none
for canopies, Sadraey's drag build-up takes one fuselage wetted area). For the solvers only, the
aero kernel merges every body of role `canopy` into the body it is `attached_to`; the stored
document stays as written and `contour` is not read. Nacelles, fairings, pods and other bodies stay
bodies of their own. Per parent:

1. the stations are the parent's sections plus the canopy stations inside its x range (an exact
   duplicate x collapses into the parent's section); where no canopy shows — outside every canopy,
   a canopy section with `a` or `b` = 0, or a canopy hidden inside the parent — the parent's
   section is used **verbatim**;
2. every body's section at a station is linear in x between its neighbours (`xyz`, `a`, `b`, `n`,
   `n_lower`; `n_lower` defaults to `n`);
3. the outline is the **envelope**: at every height z the larger half-width of parent and canopies,
   measured about the parent's y (an off-centre canopy counts with its offset). A gap of zero width
   between them (a canopy floating just above the parent) is closed with the smaller of the widest
   half-width below and above it; a waist of positive width is kept;
4. the envelope is refitted to one section with two exponents (§7.1a): centre the middle of its
   height, `b` half the height, `a` the largest half-width, and `n` / `n_lower` such that each
   half keeps the envelope's area;
5. several canopies on one parent fold into the same envelope.

AeroBuildup then takes the equivalent symmetric section of each refitted section (§7.1a) and AVL
the round body of its area. Every merged canopy is declared by the notice
`canopy_merged_into_fuselage` (canopy, parent, number of merged stations, the canopy's own wetted
area, the visible wetted area added, the largest area and perimeter deviation of the refit); a
clamped refit exponent is the warning `canopy_merge_exponent_clamped`, a canopy whose `xyz[1]`
differs from its parent's the warning `canopy_off_centre`. Write a canopy as a whole body (the
canopy convention above); its hidden part is cut away by the merge.

**Straight axis for AeroBuildup (#1358).** AeroBuildup takes the axis of each body segment from
two consecutive section centres, so a step of the centre between two close sections would count as
a steeply inclined segment with crossflow drag at α = 0. For AeroBuildup only, after the canopy
merge, the `z` of every section centre is placed on the least-squares line `z(x)` through all
centres of that body; `x`, `y`, `a`, `b`, `n` and `n_lower` stay, AVL and the stored document keep
the true centres. Every changed body is declared by the notice `fuselage_axis_straightened` (body,
number of sections, largest vertical shift and the section where it occurs). Write the centres as
they are; the straightening is the solver's concern, not the writer's.

**In the app.** Bodies are written one at a time, so a parent is created **before** the bodies
attached to it. A body that others are attached to cannot be deleted (HTTP 409 naming them):
delete them or attach them to another body first. Renaming is not possible through the API —
an update keeps the name of its path — so no reference can dangle. A section edit of either body
is checked against rule 3 as well. A `symmetric` body attached to a `symmetric` parent sits on the
parent's mirror image in its mirrored copy (`attached_to` becomes `"<parent> (mirror)"`).

### 7.7 Spinner (`role: spinner`, gh-1375)

A propeller spinner is a purchased part on the motor, not part of the fuselage structure, so a
plan import writes it as a body of its own (bauplan-digitalisierung 2.6.2): a construction tool
must not build it, and puts the motor bulkhead at the spinner's back plate instead. It is
recognised by its **role**, not by its name (maintainer decision 2026-11-06, ADR 0020).

```json
"fuselages": {
  "fuselage": {"name": "fuselage", "role": "fuselage", "x_secs": [{"xyz": [0.0, 0, 0], ...}, ...]},
  "spinner":  {"name": "spinner",  "role": "spinner", "attached_to": "fuselage",
               "x_secs": [{"xyz": [-0.06, 0, 0], "a": 0, "b": 0, ...}, {"xyz": [0.0, 0, 0], ...}]}
}
```

**Rules** (canon rule `body-attachment`, refused like §7.6 with the path of the offending field):

4. a spinner **has `attached_to`**, naming the body that carries the motor — a fuselage or a
   nacelle — and that body is **neither a canopy nor a spinner** (kernel code
   `invalid_body_attachment`, path `….attached_to`);
5. a spinner **adjoins one end** of its parent: a **tractor** spinner's largest `xyz[0]` equals its
   parent's smallest, a **pusher** spinner's smallest equals its parent's largest — exactly,
   without tolerance, as rule 3 (kernel code `spinner_not_adjoining_parent`, path
   `….x_secs[i].xyz[0]` of the spinner section that should lie at the joint: its rearmost for a
   spinner nearer the parent's front, its foremost otherwise). Compared only when both bodies
   have at least `minimum-sections.min_sections` sections with finite positions.

**In the solvers the spinner is part of its parent** (canon rule `spinner-merge`, draft). After
the canopy merge (§7.6), the aero kernel merges every spinner, for the solvers only, into the body
it is `attached_to` (as merged with its canopies); the stored document stays as written. The
merged body is the spinner's sections strictly beyond the parent's end, in x order, followed
(tractor) or preceded (pusher) by the parent's sections in their loft order. At the joint station
the parent's end section becomes the envelope of it and the spinner's section there, refitted as
in steps 3 and 4 of the canopy merge with the same settings; where the spinner does not show
beyond the parent, the parent's section is kept verbatim. AVL and AeroBuildup both receive the
merged body, so the body starts at the spinner tip and its wetted area includes the spinner;
AeroBuildup then straightens its axis as for every body. A spinner on a nacelle merges into the
nacelle. Every merged spinner is declared by the notice `spinner_merged_into_body` (spinner,
parent, end `front` or `rear`, number of merged stations, the spinner's wetted area); a clamped
refit exponent at the joint is the warning `spinner_merge_exponent_clamped`.

---

## 8. Prüfen

```bash
poetry run python - <<'PY'
import json, jsonschema
schema = json.load(open("docs/geometry-format/airplane-geometry.schema.json"))
doc    = json.load(open("mein_flugzeug.json"))
for e in jsonschema.Draft202012Validator(schema).iter_errors(doc):
    print("/".join(str(p) for p in e.path), "->", e.message)
PY
```

Geprüft gegen drei echte Ausgaben aus der Datenbank — ein importiertes Verkehrsflugzeug,
ein Modell mit Holmen und Rudern, und eines mit Rumpfquerschnitten. Alle drei validieren
fehlerfrei.

**Das Schema ist an drei Stellen strenger als die Laufzeit**, und zwar mit Absicht: Es
verbietet unbekannte Felder (FastAPI überliest sie), und es begrenzt `*_position_factor` und
`hinge_point` auf $[0,1]$ und `rel_chord_*` auf $[-5,1]$ (Version 6), obwohl nur der Turbulator
die Grenze $[0,1]$ wirklich erzwingt. Der Zweck einer Formatbeschreibung ist, Tippfehler laut scheitern zu
lassen. Wo es dagegen **weiter** ist als eine Typannotation im Code, steht der Grund dabei.

**Eine Stelle ist maschinell nicht prüfbar:** dass die letzte Rippe keine Segmentangaben
trägt. JSON Schema kann keine positionsabhängige Regel über ein Array ausdrücken; die
Prüfung sitzt in `AsbWingSchema.validate_last_xsec_has_no_segment_details`.

---

## 9. Zwei Widersprüche im Bestand

Beim Abgleich des Schemas gegen echte Daten sind zwei Stellen aufgefallen, an denen sich
Code und Daten uneinig sind. Sie stehen hier, damit sie nicht jedes Mal neu gefunden werden.

**`trailing_edge_offset_factor` ist als Anteil deklariert und wird als Freigangfaktor
benutzt.** Die Topologieklasse annotiert ihn als `Factor` (0 bis 1), das API-Schema lässt
jede Zahl zu, und drei Bestandszeilen tragen 1,2. Da die Annotation in einer gewöhnlichen
`__init__` steht, wird sie nicht erzwungen — der Widerspruch fällt nirgends auf. Die
Benutzung in `VaseModeWingCreator` zeigt, dass der Faktor um 1 herum gehört; die Annotation
ist das Falsche.

**Der `units`-Block verspricht weniger, als sein Name nahelegt.** Er beschreibt die
Geometrie und die Holmfelder. Die Millimeterfelder am Ruder — `hinge_spacing`,
`side_spacing_root`, `side_spacing_tip` — fallen nicht darunter und werden auch nicht
umgerechnet. Wer `detail_length: "m"` liest und daraus schließt, dass *alle* Detailfelder
in Metern stehen, liegt um den Faktor 1000 daneben.

---

## 10. Installations, materials, design requirements, airframe masses (format versions 5 and 7, gh-1535, gh-1543)

*(English, as all new in-tree documentation, ADR 0029.)*

Version 5 carries in the document what the calculation core and the construction tools need beyond
the geometry: which parts are installed and where, how strong the spar materials are, and what the
designer requires. All three members are optional; an absent member or field is **not set**, and
no reader invents a value for it (ADR 0020).

### 10.1 Installations

```json
"installations": [
  {"name": "battery", "kind": "battery", "part": "LiPo 3S 2200", "quantity": 1,
   "mass_kg": 0.185, "size_m": [0.105, 0.034, 0.024], "source": "da3dalus",
   "specs": {"capacity_mah": 2200, "cells": 3, "c_rate": 30, "chemistry": "lipo", "lead_exit": "rear"}},
  {"name": "motor", "kind": "motor", "part": "Example Motor 2826", "mass_kg": 0.052,
   "position_m": [0.020, 0.0, 0.0], "rotation_deg": [0, -2.0, -1.5],
   "placement": {"status": "fixed", "source": "plan"}, "source": "plan", "attached_to": "fuselage",
   "specs": {"kv_rpm_per_volt": 1500, "max_power_w": 180, "io_no_load_a": 0.9, "rm_ohm": 0.12}},
  {"name": "propeller", "kind": "propeller", "part": "APC 8x6E", "source": "plan",
   "specs": {"diameter_in": 8.0, "pitch_in": 6.0, "blades": 2,
             "table": {"blocks": [{"rpm": 8000, "j": [0.0, 0.2], "ct": [0.11, 0.09], "cp": [0.05, 0.05]}]}}},
  {"name": "rudder_servo", "kind": "servo", "part": "AN-12", "mass_kg": 0.012,
   "position_m": [0.300, -0.012, 0.010], "placement": {"status": "fixed", "source": "plan"},
   "source": "plan", "attached_to": "fuselage", "drives": {"wing": "vertical_tail", "role": "rudder"}}
]
```

The parts and values in this example are invented for illustration; they are not data of a real product.

| field | meaning |
|---|---|
| `name` | required; unique within the list (`duplicate_name`) |
| `kind` | required: `battery`, `motor`, `propeller`, `esc`, `receiver`, `flight_controller`, `servo`, `landing_gear`, `ballast`, `other` |
| `source` | required: who **chose or sized** the part — `user`, `plan`, `da3dalus`, `balsa-konstruktion`, `bauplan-digitalisierung` |
| `part` | plain product name, not a storage id |
| `quantity` | default 1: how many of this part sit at this position |
| `mass_kg` | mass of one part |
| `size_m` | bounding box `[length, width, height]` in the part's own frame, metres |
| `position_m` | centre of the part's bounding box in the aeroplane frame, metres; absent: the part is chosen but **not placed** |
| `rotation_deg` | default `[0, 0, 0]`; §10.2 |
| `placement` | `{status, source}`, required **exactly when** `position_m` is given and forbidden otherwise. `status`: `fixed` (user or plan, never moved by a tool), `proposed` (a tool's suggestion, may be moved), `measured` (from a built model); `source`: who **placed** it |
| `attached_to` | key of a wing or fuselage of the same document (`unknown_attachment`) |
| `drives` | servo only: `{wing, role}` — the wing key and the role of the trailing-edge device it moves; the wing must exist (`unknown_wing`) |
| `specs` | the part's data, shaped by `kind` (below); the other kinds carry none |

The selection and the placement have separate sources: a battery sized by da3Dalus
(`source: da3dalus`) and placed by the construction tool keeps `source: da3dalus` and gets
`placement.source: balsa-konstruktion`. Rule for writers: a tool changes only entries whose
placement is `proposed`.

`specs` by kind, with the field names of the application's component types:

| kind | fields |
|---|---|
| `motor` | `kv_rpm_per_volt`, `max_power_w`, `io_no_load_a`, `rm_ohm`, `efficiency_pct` |
| `battery` | `capacity_mah`, `cells`, `c_rate`, `cell_voltage_v`, `chemistry` (`lipo`/`lihv`/`life`/`li_ion`/`nimh`), `lead_exit` (`front`/`rear`, optional) |
| `propeller` | `diameter_in`, `pitch_in`, `blades`, optional `table.blocks[]` of `{rpm, j[], ct[], cp[]}` with `j`, `ct`, `cp` of equal length (`table_length_mismatch`) |
| `esc` | the fields of the ESC component type: `continuous_current_a`, `max_current_a`, `cells_lipo_min/max`, `cells_nixx_min/max`, `cells_liion_min/max`, `bec_voltage_5v` … `bec_voltage_12v` (booleans), `bec_current_a`, `protocol`, `art_no` |
| `servo` | the fields of the servo component type: `torque_kg_cm`, `speed_s_per_60deg`, `voltage_v`, `connector`, and the catalogue dimensions `servo_length`, `servo_width`, `servo_height`, `leading_length`, `latch_*`, `cable_z`, `screw_hole_lx`, `screw_hole_d` in **millimetres** |
| `receiver`, `flight_controller`, `landing_gear`, `ballast`, `other` | no `specs` |

Every spec field is optional. Today the calculation core's powertrain quantities need all five
motor fields and the battery's `cell_voltage_v` (with `capacity_mah`, `cells`, `c_rate`,
`chemistry`); without one it answers `missing_input` naming the first absent field (§10.6).

### 10.2 Frame and rotation

The frame is the **aeroplane frame of the document** (§1): x aft, y right, z up, the same frame as
`xyz_le` and `xyz_ref`. A position is the **centre of the part's bounding box**.

`rotation_deg = [rot_x, rot_y, rot_z]` are right-handed rotations about the **fixed aeroplane
axes**, applied in the order X, then Y, then Z:

    R = Rz·Ry·Rx

At zero rotation the part's length `size_m[0]` lies along x, and the thrust of a motor or
propeller points to −x (forward). A vector `v` of the part's own frame is `R·v` in the aeroplane
frame. From this, written out:

- **rot_y = −downthrust** (downthrust tilts the thrust down, towards −z),
- **rot_z = −right thrust** (right thrust tilts the thrust right, towards +y).

Worked example: 2° downthrust and 1.5° right thrust is `rotation_deg = [0, -2.0, -1.5]`, and the
thrust direction is R·(−1, 0, 0) = (−0.99905, +0.02616, −0.03490): forward, right, down.
(`[0, 2.0, 1.5]` would point it up and left: (−0.99905, −0.02616, +0.03490).) The helper
`app/services/installation_frame.py` computes `R` and the thrust direction.

### 10.3 Storage in da3Dalus

The **component tree is the single store of positions** (ADR 0022). Each installation is one
`cots` node of the aeroplane's tree: its name is the node name, `position_m`/`rotation_deg` are
`pos_*` in mm and `rot_*` in degrees, **from now on defined as the aeroplane frame above, absolute
and not relative to the parent**; `attached_to` is the parent node, the synced group of that wing
or fuselage. The node carries the selection `source`, the placement `status`/`source` and `drives`;
it is placed exactly when it has a placement status, so a part placed at (0, 0, 0) and an unplaced
part stay distinct.

`kind`, `part`, `mass_kg`, `size_m` and `specs` are a component of the instance's library (type,
name, mass in g, bounding box in mm, specs). An existing component with the **same type, name,
mass, bounding box and specs** is reused; otherwise a new one is created, and an existing component
of the same name is never changed. Without `part` the component is named after the installation,
and `get_geometry` then reports that name as `part`. Lengths and masses are shifted between units
on their decimal form, so they read back exactly.

Tree nodes that are not installations are not part of the document: structure groups, CAD shapes,
nodes added in the UI, and the servo nodes synced from a trailing-edge device (that servo is in the
device's `servo` already).

### 10.4 Materials

```json
"materials": {"Kiefer": {"bending_strength_pa": 8.0e7, "source": "DIN 68364"}}
```

The key is the name a spar gives in `material` (§5.1); every key must be named by a spar of the
document (`material_unused`). `bending_strength_pa` is the **published breaking strength in
bending**, with no safety, resistance or knock-down factor; `source` cites it. With it a spar
capacity can be computed in an instance whose catalogue does not know the material.

da3Dalus stores a material as a library component of type `material` (`bending_strength_mpa`,
`bending_strength_source`; Pa ↔ MPa shifted exactly). If the instance has a material of that name,
it must read back equal, else the document is refused (`material_conflict`); the instance's
material is never changed. `get_geometry` lists the materials the spars name that the instance
knows with a published strength; when the source states a basis (mean, minimum), `source` reads
`"<source> [<basis>]"`.

### 10.5 Design requirements

```json
"design_requirements": {
  "loads": {"load_factor_positive": 6.0, "load_factor_negative": -3.0,
            "design_speed_m_s": 30.0, "source": "user"},
  "cg_target": {"x_forward_m": 0.3557, "x_aft_m": 0.3842, "source": "da3dalus"}
}
```

- `loads`: the **limit loads** the structure carries without permanent damage;
  `load_factor_negative ≤ 0 ≤ load_factor_positive`; `design_speed_m_s` is the equivalent airspeed
  for air loads (hinge moments, torsion). The safety factor stays with the structural method. These
  are **requirements**; the canon's `limit-load-factor`, `break-load-factor-*`, `max-level-speed`
  and `dive-speed` are computed results, other quantities. Comparing the two is evaluation.
- `cg_target`: the **one** CG target of the aircraft, an x range in the aeroplane frame with
  `x_forward_m ≤ x_aft_m` (`cg_target_order`). A plan's range (`source: plan`) takes precedence; a
  point mark is written as `x_forward_m = x_aft_m`. `xyz_ref` stays the moment reference point.

da3Dalus stores the object per aeroplane as given (`aeroplanes.design_requirements`). It is not the
design assumption `g_limit` or a design speed assumption, which are other quantities.

### 10.6 What the calculation core reads (step 2)

`compute` gives the calculation core the aeroplane's fitted **motor**, **battery** and **propeller**
from its installations, and the spar **materials** from the instance's library (where §10.4 put
them), as the core's components contract (`aero_kernel/components.py`, `schema_version` 3).

- **Field for field, by name.** `motor`: `kv_rpm_per_volt`, `max_power_w`, `io_no_load_a`,
  `rm_ohm`, `efficiency_pct`. `battery`: `capacity_mah`, `cells`, `c_rate`, `cell_voltage_v`,
  `chemistry`, and `mass_g` from the installation's `mass_kg`. `propeller`: `diameter_in` and
  `table`. `pitch_in`, `blades`, `lead_exit` and the ESC data are not read. Nothing absent is
  filled in: the core's powertrain chain needs every motor and battery field above
  (`cell_voltage_v` included) and answers `missing_input` naming the absent one.
- **One of each.** The core holds one motor, one battery and one propeller. Two installations of
  one of these kinds, or one with `quantity` > 1, are not given to it; the `compute` answer carries
  the warning `warning:powertrain_part_not_expressible` naming them, and the quantities that need
  the part answer `missing_input`. A part the contract refuses (e.g. a motor without
  `kv_rpm_per_volt`) is left out the same way (`warning:powertrain_part_incomplete`).
- **Propeller table.** `specs.table` when given. Otherwise the instance's measured polars are
  searched by an exact key: the library component's link to its polar (`model_ref`), or a `part`
  name **equal** to the name of exactly one polar of the library (e.g. `APC 10x5`). A polar whose
  diameter differs from `diameter_in` is not used. A table taken from the library is declared
  (`notice:propeller_table_from_library`); with none, the propeller goes without a table
  (`warning:propeller_table_not_found`) and the quantities that read it answer `missing_input`
  naming `components.propeller.table`.
- **Materials.** A spar material the instance does not know is not substituted; the spar capacity
  answers `spar_material_unknown` naming the material and the spar.
- **Design requirements are not inputs yet.** `loads` is not given to the core as a default: the
  canon inputs it would feed (`load-factor`, `flight-speed`) are also read by level-flight and
  cruise quantities, where the design value would be wrong. Pass `load-factor` / `flight-speed` in
  `values`. `load_factor_negative` and `cg_target` have no reader yet. A load quantity (the
  outputs of the canon formulas `spanwise-loads` and `control-surface-hinge-moments`) computed at
  a `load-factor` or `flight-speed` other than the requirement gets one
  `notice:design_load_case_not_used` with the `values` of the design case, and its
  `missing_input` for `flight-speed` names them in the hint.

### 10.7 Airframe masses (format version 7)

```json
"structure_mass": [
  {"attached_to": "main_wing", "mass_kg": 0.312, "cg_m": [0.402, 0.0, 0.031],
   "status": "proposed", "source": "balsa-konstruktion"},
  {"attached_to": "horizontal_tail", "device": "elevator", "mass_kg": 0.018,
   "cg_m": [1.012, 0.0, 0.010], "status": "proposed", "source": "balsa-konstruktion"},
  {"attached_to": "fuselage", "mass_kg": 0.240, "cg_m": [0.455, 0.0, 0.005],
   "status": "measured", "source": "user"}
]
```

The airframe (ribs, spars, skin, covering, glue, fuselage, tail) is not an installed part: it has no
rotation, size or specs, so it is its own list beside `installations`.

| field | meaning |
|---|---|
| `attached_to` | required; key of a wing or fuselage of the document (`unknown_attachment`, `ambiguous_attachment`). A wing counts as a whole, both halves |
| `device` | optional; role of a trailing-edge device of that wing when the entry is that control surface alone (it moves with its deflection). The wing itself is then its own entry without the device. Only on a wing (`device_on_fuselage`), and the wing must have a device of that role (`unknown_device`) |
| `mass_kg` | required, > 0 |
| `cg_m` | required; centre of gravity of the assembly in the aeroplane frame, metres |
| `status` | required: `proposed` (computed) or `measured` (weighed) |
| `source` | required; the same list as for installations |
| `inertia_kg_m2` | optional (format version 8); the inertia tensor of the assembly, see below |

At most one entry per (`attached_to`, `device`) (`duplicate_structure_mass`). A weighed total mass
without a split has no entry here: it is `total_mass_kg`, and `balance` compares the sum with it,
so each number has one place.

**Inertia (format version 8).** `inertia_kg_m2` is the inertia tensor of the assembly about its own
`cg_m` (not about the aeroplane's centre of gravity or the origin), with axes **parallel to the
aeroplane frame** (x aft, y right, z up; no rotation), in kg·m². Installations stay point masses.

```json
{"attached_to": "main_wing", "mass_kg": 0.4, "cg_m": [0.30, 0.0, 0.02],
 "status": "proposed", "source": "balsa-konstruktion",
 "inertia_kg_m2": {"ixx": 0.010, "iyy": 0.004, "izz": 0.012,
                   "ixy": 0.0, "ixz": 0.0005, "iyz": 0.0}}
```

Sign convention: the diagonal values are the moments of inertia, I_xx = ∫(y²+z²) dm,
I_yy = ∫(x²+z²) dm, I_zz = ∫(x²+y²) dm. The products of inertia are **the tensor entries**, with
their sign: I_xy = −∫ x·y dm, I_xz = −∫ x·z dm, I_yz = −∫ y·z dm (what OCC
`GProp_GProps.MatrixOfInertia` returns). So a mass at positive x and positive y has a *negative*
I_xy. The tensor is symmetric; the six values are the independent entries.

Rules (`put_geometry` refuses a violation, naming the item by index and `attached_to` / `device`
and the rule; nothing is repaired or clamped):

| rule | code |
|---|---|
| all six values (`ixx`, `iyy`, `izz`, `ixy`, `ixz`, `iyz`) or the member absent | `inertia_incomplete` |
| `ixx`, `iyy`, `izz` ≥ 0 | `inertia_negative_diagonal` |
| triangle inequalities `ixx + iyy ≥ izz`, `iyy + izz ≥ ixx`, `ixx + izz ≥ iyy` | `inertia_triangle_inequality` |
| positive semidefinite (every principal moment ≥ 0) | `inertia_not_positive_semidefinite` |
| only together with `mass_kg` and `cg_m` | (both are required of every entry; the schema refuses a missing one) |

The triangle inequalities and the semidefiniteness hold within a **relative tolerance of 1·10⁻⁶ of
the largest diagonal value** (`INERTIA_REL_TOLERANCE` in `structure_mass_document_service`): an
exporter writes about six significant digits, which perturbs a sum or an eigenvalue of such values
by about that much, and a tensor that holds exactly (a point mass or a thin rod has a principal
moment 0) must not be refused for it. A larger miss is refused.

An entry without `inertia_kg_m2` is a point mass in the total inertia of `balance` (§10.8).

da3Dalus stores the list per aeroplane as given (`aeroplanes.structure_mass`), as it stores
`design_requirements`; cloning an aeroplane carries it.

### 10.8 The balance query of the agent interface

`balance(aircraft_id, battery_stroke_m=None, ballast_x_m=None)` reads the stored document and
answers, in metres and kilograms:

- **Sum and centre of gravity** of every installation with a position and a mass (mass ×
  `quantity`, all of them at the one position) and every `structure_mass` entry, `[x, y, z]`.
- **Completeness.** Installations without a position or without a mass (by name) and wings or
  fuselage bodies without their own `structure_mass` entry (by key; an entry with a `device` is the
  control surface only, not the wing). While anything is missing the answer says `complete: false`
  and states that the centre of gravity is not the aircraft's.
- **Mass comparison** of the sum with `total_mass_kg` (difference in kg and %), or that none is set.
- **Target.** Against `design_requirements.cg_target`: inside, or the shift of the centre of
  gravity to the nearest bound in mm and in % of the main wing's mean aerodynamic chord (the canon
  quantity `mean-aerodynamic-chord`; when the core cannot compute it, mm only, with a notice). Only
  x is judged; y and z are reported. Without `cg_target`, the centre of gravity only.
- **Battery shift.** Outside the target, and only when there is exactly one battery and its
  placement is `proposed`: the shift of the battery along x that brings the centre of gravity to
  the nearest bound, Δx = (x_target − x_cg) · m_total / m_battery, **positive aft** (x points aft).
  With `battery_stroke_m` = [forward, aft] (metres from the battery's present position, both ≥ 0):
  whether the stroke suffices; if not, the centre of gravity with the battery at the stop and, with
  `ballast_x_m`, the ballast mass at that x that brings it to the bound (or why ballast there cannot:
  on the wrong side of the target, or at the bound itself). No battery, several, or one placed
  `fixed` or `measured`: no shift, and the answer says why.

- **Inertia (format version 8).** The total inertia tensor about the total centre of gravity
  (`inertia`, kg·m², axes parallel to the aeroplane frame, the tensor sign convention of §10.7).
  For every mass of the sum (an installation, or the centre of gravity of a `structure_mass`
  entry) with r = position − total CG = (dx, dy, dz): Ixx += m(dy² + dz²), Iyy += m(dx² + dz²),
  Izz += m(dx² + dy²), Ixy −= m·dx·dy, Ixz −= m·dx·dz, Iyz −= m·dy·dz; an entry that carries
  `inertia_kg_m2` adds its own six values on top (same axes, no rotation). The answer gives the six
  values, `reference_cg_m` (the CG the tensor is about, equal to `cg_m`), `complete` (the answer's
  completeness flag: while anything is missing the tensor is that of the listed masses only),
  `point_mass_only` (the installations and the entries without `inertia_kg_m2`, which enter as
  point masses) and `own_tensor_mass_fraction` (the share of the mass with an own tensor). It is
  null when there is no mass. It is computed, never stored in the document. With a battery stroke
  the positions are still the present ones, the same as for `cg_m`.

`balance` writes nothing.

### 10.9 The evaluate query of the agent interface (gh-1565, static margin / CG)

`evaluate(aircraft_id, mission=None, static_margin_target=None, values=None, battery_stroke_m=None,
ballast_x_m=None)` sets the aircraft's static margin (a fraction of the main wing's MAC,
0.10 = 10 %) beside what is known for its mission. It writes nothing. **No judgement of the design is made; the limits of a competition class are
compared as published.**

- **A mission is required for a position.** Evaluation is per mission: an aerobatic model may be
  neutrally stable, a trainer should not be. Without `mission` the answer gives the values and says
  that no position can be stated. The missions are those of the selection graph (with `slow_flyer`
  for the former `park`) plus `racer`, `launch_glider` and `fpv`; an unknown one is refused with the list.
  `mission` also takes a **competition class id** (case-insensitive; today `F3K`): the class runs as
  its family (`F3K` as `throw_glider`: start value, sources, fleet examples) and the answer adds
  `mission_class_id` and `class_rules`. An unknown mission is refused with both lists, the class
  ids and the families.
  A fleet example's `class_basis` is `plan`, `published` or `assessed` (a reasoned assessment: `wording` is the
  reasoning, `where` names the sources).
- **Values.** The neutral point per neutral-point world (`compute`'s `neutral-point`), the
  conservative world (the most forward neutral point; first-flight statements use it, nothing is
  added on top) and the static margin at the current CG per world (`static-margin-measured`). The
  current CG is `values["centre-of-gravity-measured"]`, else the CG of a **complete** `balance`,
  else `design_requirements.cg_target` (a target, declared as such; a range gives both bounds), else
  none, and the answer says which.
- **Mission.** The start value of the mission's preset (the one author of mission default values),
  or `static_margin_target` when given; the published values that name the mission, each with its
  source and split into first flight / trimmed / general, and the general sources; where sources
  disagree, all are shown, and a mission that no source names says so. The flown plan models of
  that mission with the designer's CG marks and each mark's margin per world are **examples**, not
  a range.
- **Class rules (gh-1620).** With a competition class as `mission`, `class_rules` gives the
  class (`class_id`, `name`, `kind`, `status` `official` or `provisional`, `document` with title,
  edition and effective date) and one entry per published limit: `rule_id`, a self-contained `text`,
  `value` and `limit` in the rule book's unit (the comparison is made in canon units), `status`
  `met | not_met | partly` (an interval over method worlds that straddles the limit) `|
  not_checkable` (with `reason`) `| information` (the geometry cannot show it, or the rule book
  states no limit), and `source` (document, edition, paragraph, page). `value_origin` says where
  each compared value came from (the `aircraft-mass` of `values`, else the stored mass). The block
  is null for a family alone. The limits are data (`aero_kernel/evaluation/mission_classes.json`,
  see `docs/mission-classes/README.md`). Example, F3K, a design of 1.0 m span and 0.7 kg:

  ```json
  "mission": "throw_glider", "mission_class_id": "F3K",
  "class_rules": {
    "class_id": "F3K", "name": "Hand Launch Gliders", "status": "official",
    "document": {"title": "FAI Sporting Code Section 4, Volume F3 Radio Control Soaring",
                 "edition": "2025 Edition, Version 2", "effective": "2025-06-01"},
    "rules": [
      {"rule_id": "wingspan", "status": "met", "value": 1000.0, "limit": 1500.0, "unit": "mm",
       "source": {"paragraph": "F3K.2.1", "page": "42", "edition": "2025 Edition, Version 2", "...": "..."}},
      {"rule_id": "mass", "status": "not_met", "value": 700.0, "limit": 600.0, "unit": "g", "...": "..."},
      {"rule_id": "nose-radius", "status": "information", "...": "..."}
    ],
    "value_origin": {"aircraft-mass": "the value passed in this request's `values` (aircraft-mass)",
                     "wing-span": "computed from the stored geometry by the calculation core"}
  }
  ```

- **Measures.** For the target and for each first-flight value: the CG per world and in the
  conservative world, in m and in mm behind the main wing's root leading edge (first section,
  y = 0), the shift from the current CG (positive aft) and, when the current CG is the complete
  balance, what the battery and ballast can deliver (as in §10.8, aimed at that CG).
- **Notices** pass on what the neutral-point worlds do not contain (the kernel's
  `fuselage_not_modelled`; the propeller's effect). The final CG is found in flight; the answer
  carries one sentence with its source.

- **Dynamic figures (gh-1589).** The optional argument `dynamic_figures` carries flight-quality
  figures computed by the caller (eigenmotions, flown scenarios) as `{geometry_sha256, aircraft?,
  figures: [{name, value, unit, scenario, conditions, method, estimated_inputs, sensitivity?,
  confidence, core_version}]}`. `geometry_sha256` is the opaque `state.geometry_sha256` of
  `get_geometry` / `put_geometry`; a different or missing one is refused with both hashes named.
  The figures come back unchanged in `dynamic` (with and without a mission), each with a `label`:
  `value only`, `based on estimated inputs: ...` and/or `not confirmed`. da3Dalus neither computes
  nor classifies them; nothing is stored.

- **Damping positions (gh-1594).** Three figures, `phugoid_damping_ratio`,
  `short_period_damping_ratio` and `dutch_roll_damping_ratio`, carry an extra `position`:
  the Level 1 bound (MIL-F-8785C as reproduced in Sadraey, *Aircraft Design* (2013), Tables
  12.10 / 12.11 / 12.16; Class I for the dutch roll) as `bounds` per flight-phase category, its
  `source`, the `assumed_category`, the `category_basis` and a `statement`. With a `mission` the
  category is an assumption of da3Dalus (no source maps RC missions to categories): `aerobatic`
  is Category A, `trainer` is Category B, and the statement reads `within`, `above` or `below`
  `the Level 1 band for manned aircraft (MIL-F-8785C)`; where the bound is only a minimum
  (phugoid, dutch roll) it reads `meets` or `below` `the Level 1 minimum for manned aircraft
  (MIL-F-8785C)`. A figure that is `not_confirmed`, a mission
  without an assumed category and a call without a mission give `no position: ...` with the
  reason; the bounds of all categories are then shown. Every other figure has `position: null`.
  The statement is a placement, not a verdict. Dimensional bounds (roll time constant, spiral,
  time to bank) are not used: no read source scales them to model size (ADR 0028).

- **Short-period frequency position (gh-1610).** `short_period_frequency` carries an extra
  `frequency_position`: `omega^2 / (n/alpha)` against the **lower** bounds of MIL-F-8785C
  3.2.2.1.1 / Figure 2 (Category B), 0.085 (Level 1) and 0.038 (Level 2), scaled with
  `N = 60 m / b` of the design after Foster (2004), *Dynamic Stability and Handling Qualities of
  Small Unmanned-Aerial-Vehicles* (BYU), ch. 5.4-5.5. Foster used a fixed N = 80; N per design is
  da3Dalus's generalisation. `n/alpha` is not computed by da3Dalus (gh-1613): it is the value of the
  figure `static_load_factor_per_alpha` (unit `g/rad`) of the **same figure set** as the frequency,
  the simulation's static `n/alpha` at the frequency's speed (the name may still change). Its
  `conditions.speed_m_s` and `conditions.mass_kg` must equal the frequency's within a relative
  tolerance of 1e-6; otherwise there is no position. The response carries `value`,
  `n_per_alpha_g_per_rad`, `scale_n`, `bounds` with `unscaled_lower` and `lower`, and the `inputs`
  (`speed_m_s`, `mass_kg`, `span_m` and `n_per_alpha_figure`, the name of the figure n/alpha was
  taken from). b is the kernel's `wing-span`; N = 60 m / b. The kernel is asked for no lift-curve
  slope (the earlier use of `lift-curve-slope-best-glide`, the slope at the zero-lift angle, was
  the wrong operating point). The statement reads `meets the span-scaled Level 1
  minimum`, `below the span-scaled Level 1 minimum` or `below the span-scaled Level 2 minimum
  (Foster 2004, phase B, N = 60 m / b)`. Only the mission that maps to Category B (`trainer`, the
  assumption of gh-1594) gets a position; `aerobatic` (Category A), other missions and calls
  without a mission give `no position: ...` with the reason (Foster examined Category B only), as
  do a figure without `speed_m_s` or `mass_kg`, a `not_confirmed` one, a unit other than `rad/s`,
  a set without `static_load_factor_per_alpha` (`the figure set carries no static n/alpha`), one
  that is `not_confirmed`, has another unit or another state, and a failed `wing-span` (never a
  substitute). No upper bound is used: it depends strongly on the
  reference span. The `assumptions` are the span as the scale, a similar mass distribution (Froude
  similarity), two aircraft in Foster's flight test, mostly estimated inertia on the simulation
  side, and the n/alpha source above. The `caveat` says that the position replaces neither the
  static margin nor trimmability. A placement, not a verdict.

- **Fleet comparison (gh-1597).** Fifteen figures carry a `fleet` list (a `fleet_reason` instead
  when the figure could not be compared; both empty or null for every other figure): the
  design's value after a normalisation (`T / sqrt(b/g)` for `dutch_roll_period`, `T / (V/g)` for
  `phugoid_period`, `tau / (V/g)` for `roll_time_constant`, `omega * sqrt(MAC/g)` for
  `short_period_frequency`, `dh / (V^2/g)` for `dive_recovery_height_loss`; the damping ratios and
  `flare_elevator_reserve` as supplied, likewise `trim_elevator_share` (elevator for level flight
  as a share of full travel; only as good as the travel when `control_travel` is among the
  figure's estimated inputs); `time_to_60_deg_bank` and `gust_yaw_rate_scatter` raw;
  `steady_roll_rate` raw and as `p*b/(2V)`), the median, minimum, maximum and count of the
  flown plan models in `app/data/dynamic_fleet_reference.json` (Simulations-Agent, pinned commit),
  and the three nearest models with their mission class where one is on record. V is the figure's
  `conditions.speed_m_s`; the design's b, MAC and S come from the kernel (`wing-span`,
  `mean-aerodynamic-chord`, `wing-reference-area`), never a substitute. A `not_confirmed` figure
  of the design gets no comparison; one of a fleet model stays out of the statistics. A design
  figure at a C_L more than 5 % from the fleet's 0.49 (rho 1.225) carries the note `not directly
  comparable`. `dynamic.fleet_source` states once the repository, commit, core version and the
  two caveats (the normalisation was chosen empirically on these records; nearly all inertias come
  from one estimating rule) and the speed rule (every record at 1.5 V_S with V_S set from
  C_L,max = 1.1). In the pinned records four figures have no confirmed fleet value at all
  (`dutch_roll_damping_ratio`, `gust_yaw_rate_scatter`, `steady_roll_rate`,
  `time_to_60_deg_bank`). They are compared on the unconfirmed records (gh-1599), the design's
  own figure may be `not_confirmed`, and every such entry carries the note `unconfirmed against
  unconfirmed, same method: shows a tendency within the fleet, not an absolute value`; a core
  version differing from the fleet's is named. The first two name no nearest models; the two
  roll figures name them only among models within a factor of 1.5 of the design's V * MAC (a
  setting, not sourced) and say that their error probably depends on the Reynolds number. The
  `position` of an unconfirmed dutch-roll damping stays `no position: not confirmed`.
  The two full-travel pitch accelerations of simulation scenario S2 (`full_pull_pitch_acceleration`,
  pull positive, and `full_push_pitch_acceleration`, push negative; `rad/s2`) join the same way:
  shown raw and as `a * MAC / g` (the design's mean aerodynamic chord from the kernel, g =
  9.80665 m/s^2), compared unconfirmed against unconfirmed, with no nearest models because the
  value follows the pitch inertia and the control travel, not the Reynolds number. Their notes say
  that the figure depends on the pitch inertia (mostly estimated) and on the control travel in the
  optional `conditions.elevator_deflection_deg` (trailing edge down positive; the design's value
  is shown in the notes when given, the fleet is not normalised by it), and that a high value
  together with a small static margin is a hint, not a verdict: neither number separates alone.
  No bound, no verdict.

- **Directional stability (gh-1605).** The block `directional` shows the kernel's
  `weathercock-stability-md` (C_n_beta per rad at the minimum-drag speed, in stability axes: `axes`) per neutral-point world
  (`neutral-point=<world>`, the key the kernel uses) next to the same quantity of the flown plan
  models: median, minimum, maximum and count per world, and the three nearest models with their
  mission class where one is on record (only for a world in which the design has a value). The
  plan models' values are the kernel's golden values of the plan documents as delivered
  (`aero_kernel/tests/test_plan_batch_fleet.py`, read by `scripts/build_evaluation_reference.py`
  into `app/data/evaluation_reference.json`): regression values, not measurements; a model without
  a value in a world is not counted there. When the kernel does not compute the quantity the block
  gives its `status` and `message`, no value and no nearest models; the statistics stay. The block
  is the same with and without a mission and carries no bound and no verdict: flown models with a
  value near zero exist (`minimum_model` names the smallest per world) and no sourced threshold
  for model size exists.

---

## Herkunft

| Aussage über | steht in |
|---|---|
| Feldnamen, Typen, Vorgabewerte, Wertebereiche | `app/schemas/aeroplaneschema.py`, `app/schemas/Servo.py` |
| Speicherung und Einheiten | `app/models/aeroplanemodel.py`, `app/services/wing_service.py` |
| Kette vorwärts | `WingConfiguration._get_relative_segment_coordinate_system` |
| Kette rückwärts | `WingConfiguration.from_asb` |
| Holmachsen und Modi | `WingConfiguration._get_standard_spare_origin_and_vector` und die Modus-Zweige |
| Freimachung der Rippe | `VaseModeWingCreator._create_ribs_shape` |
| Rumpf zu AeroSandbox | `app/converters/model_schema_converters.py` |
| Entartungsschutz | `app/tests/test_asb_fuselage_degenerate_guard.py` |
