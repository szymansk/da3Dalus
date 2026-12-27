# Competition and record classes: the rules as extracted (gh-1620)

Source material for the mission classes of da3Dalus. The maintainer decided on 2026-12-27 that the mission
classes keep the granularity of the original competitions and add the non-competition classes, so that an
aircraft can be designed for one class. These files record what the rule books say about the **model**, the
**task** and the **scoring** of each class, each rule with its paragraph and page.

They are working extracts, not the rules. For a contest, the FAI documents themselves apply.

## Files

| File | Source document | Edition | Classes |
|---|---|---|---|
| `f3_soaring_2025.md` | FAI Sporting Code Section 4, Volume F3 Radio Control Soaring | 2025 v2, effective 1 June 2025 | F3F, F3J, F3L (provisional), F3K, F3B, F3G; general characteristics from the CIAM General Rules 2025 |
| `f5_electric_2025.md` | Volume F5 Radio Control Electric Powered Model Aircraft | 2025 | F5J, F5B, F5K, F5L, F5A, F5E, F5F, F5G |
| `f3_pylon_2025.md` | Volume F3 Radio Control Pylon Racing | 2025 | F3D, F3E, F3R, F3T; with the values that changed against the 2023 edition |
| `f3_aerobatics_2025.md` | Volume F3 Radio Control Aerobatics | 2025 | F3A, F3P, F3M, F3S |
| `f4_scale_2025.md` | Volume F4 Flying Scale Model Aircraft | 2025 | the radio-controlled classes F4C, F4H, F4G, F4J |
| `f9_dronesport_2025.md` | Volume F9 Drone Sport | 2025, effective 1 May 2025 | F9U, F9A (multirotors; no F9 class admits a fixed-wing aircraft) |
| `ciam_records_2025.md` | Volume CIAM Records | 2025 | records for radio-controlled model aircraft (duration, distance, altitude gain, speed) |
| `sc12_uav_2024.md` | FAI Sporting Code Section 12, Unmanned Aerial Vehicles, Class U | 2024 | UAV records: types, propulsion groups, twelve weight classes, record categories |

## How they were made, and what they are not

- The maintainer supplied the PDFs on 2026-12-27. The text was extracted with `pdftotext`; tables and figures
  that the text did not carry were read from the page images (noted in each file).
- A value is in a file only if it was read in the document. "not stated" means the rule book does not say it.
  Nothing was filled in from memory or from other editions.
- Each file ends with the passages that are ambiguous, provisional or contradictory in the rule book itself,
  and with a section "what the class rewards aerodynamically": that section is the extractor's inference and
  is marked as such.
- Manoeuvre descriptions, judging guides and organisational annexes were not transcribed.
- Earlier editions read on mirror sites (F3 Soaring 2018, F5 Electric 2012) are superseded by these files.

## Where the data lives (gh-1620, step 2)

| What | Path |
|---|---|
| The one authority, written by hand from the extracts | `_reversa_sdd/calculations/evaluation/mission_classes.yaml` |
| Generated, shipped with the kernel | `aero_kernel/evaluation/mission_classes.json` |
| JSON schema of the table | `aero_kernel/evaluation/mission_classes.schema.json` |
| Importer (`--check` runs in CI) | `python -m aero_kernel.importer.mission_classes` |

The simulation project reads the JSON and the schema at a fixed da3Dalus commit; it never reads the
YAML. Each competition class lists `limits` (quantity, comparator, value, unit, paragraph, page,
quote; `stated: false` where the rule book is silent), `launch`, `task` and `scoring`. In this slice
only F3K is entered, beside one plain entry per mission family; the other classes follow.

## Use

- The mission classes of the kernel (`aero_kernel/reference_fleet.py::MissionClass`) and the class rules as
  data are built from these extracts (gh-1620, step 2).
- The simulation project (szymansk/da3Dalus_simulation) reads the task and scoring of a class from here to
  offer it as a scored scenario.

## Copyright of the source documents

The rule books are copyright of the Fédération Aéronautique Internationale (FAI), Maison du Sport
International, Avenue de Rhodanie 54, CH-1007 Lausanne, Switzerland. All rights reserved. The FAI authorises
persons acting on behalf of the FAI or one of its members to copy, print and distribute its documents for
information only, not for commercial purposes, and requires that any copy of a document or portion thereof
include its copyright notice. These files quote short passages for information and reference the documents
by paragraph; they do not reproduce them.
