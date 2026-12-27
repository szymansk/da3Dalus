# Reference fleet copies

Geometry documents of the MVP aircraft, used by the kernel tests as real input. Each copy equals
its source except for the **additions** listed here; `test_reference_fleet.py` strips the
additions and compares the result with the recorded SHA-256 of the source, so "unchanged
otherwise" is checked, not claimed. The sources are never touched.

The kernel rejects airfoil file paths (ARCHITECTURE 8.11), so the copies keep the sources' paths
verbatim and the `.dat` files lie next to the JSON; `reference_fleet.py` resolves each path by its
file name into inline coordinates when it loads a document.

| | BRYAN | JAGUAR |
|---|---|---|
| copy | `bryan/bryan.airplane.json` | `jaguar/flugzeug.json` |
| source | `scripts/canon_checks/reference_fleet/bryan/bryan.airplane.json` | `~/Downloads/da3dalus-import/modelle/jaguar/flugzeug.json` |
| SHA-256 of the source file | `1e66f95731c52413a57ce92bbc145a4d8d0e96249a3b3b912fb7fc2f1b1994ed` | `763d7299d27e8cd43fc91a264b2c34d3b1f1780cf3a1fa63b97aa7391982dfad` |
| SHA-256 of the source as canonical JSON (sorted keys, compact) | `09952f107c1204abdd160fb59e668c0bc13131b2a4112a270d77470c9c15d4e1` | `92e8ad7c5b29df99175b1c2306b5a4b5509bf753736e853b12114660c2f1bed6` |
| mass | 0.151 kg (`total_mass_kg` in the source) | 0.160 kg, approx., maintainer 2026-10-14 (`total_mass_kg` is `null` in the source, so tests pass the mass as a value) |

| | CHEKKER | BELEMNITOS |
|---|---|---|
| copy | `chekker/flugzeug.json` | `belemnitos/flugzeug.json` |
| source | `~/Downloads/da3dalus-import/modelle/chekker/flugzeug.json` | `~/Downloads/da3dalus-import/belemnitos/flugzeug.json` |
| SHA-256 of the source file | `7be944658e150e02c389650dbb8a1e2103e096052547213640bb11f2b154cd6f` | `ef8c818d4a38cf5a30087530a4dfcaef544d975b9fac98535433cd9bccfa9023` |
| SHA-256 of the source as canonical JSON | `01779a0cc90e44b98ea4a49ab8fd949472f0305f1701f60b39b0e8aaf755e3c4` | `747c570e5527ccfc604a7e466ed2049d96b04b29b05550d07940230241a5754e` |
| mass | 0.439 kg (`total_mass_kg` in the source; it is also the DB's value) | 0.280 kg, estimated total mass, maintainer 2026-10-26, exact value after the build (equal to the source's `total_mass_kg`, which stays in the copy; tests pass the mass as a value) |
| reference point | `xyz_ref` (0.17893, 0, -0.0264) m | `xyz_ref` (0.0564, 0, 0) m |

| | WIESEL | RV-7 |
|---|---|---|
| copy | `wiesel/wiesel.airplane.json` | `rv7/rv7.airplane.json` |
| source | the app's own export, see below | the app's own export, see below |
| SHA-256 of the raw export | `d69886bd93a817c9bdb1d0d82176dcac3e24c2215ac0762e94434e00eedf5ac5` | `34e9f6fb1bb961d4d8a3843912c321e0fd0906c793a696bbce16375aaafea2af` |
| SHA-256 of the source (export without its `null` fields) as canonical JSON | `f8528c5a688219caa834ac73eb190f1d7aa3cd04045d6abfaaed48b77f423e06` | `72e8f9e0c5307a001b89b841d6f486eb23624c2ce71f54503dad56350abd06b2` |
| mass | 0.625 kg (`aeroplanes.total_mass_kg` of the DB; the export carries `null`, so tests pass it as a value) | 0.500 kg, approx., maintainer 2026-10-25 (the DB has no mass; its `mass` design assumption of 1.5 kg is the default and is ignored) |
| reference point | `xyz_ref` (0, 0, 0) m: the DB has none | `xyz_ref` (0, 0, 0) m: the DB has none |

WIESEL and RV-7 exist only in the app DB. They were exported through the app's own endpoint
`GET /aeroplanes/{id}` (`aeroplane_service.get_aeroplane_schema`, the `AeroplaneSchema` the geometry
format is the documented form of) in-process (FastAPI `TestClient`) against a **copy** of `db/test.db`
made with `sqlite3 .backup` on 2026-10-25; `db/test.db` itself was not written. The schema's
unset fields are `null` in the export; the source is the export with every `null` field removed
(the format says an absent field and a `null` are the same, and JAGUAR's source is written that way).

### The plan batch (#1372)

The 28 plan models of the maintainer's plugin batch 2026-11-05 (DB ids 99 to 126, reconstructed from
real building plans). **Source of the 28 documents (gh-1448, since 2026-12-24):** the digitising team's
current exports, `data/plan-models/import/modelle/<model>/flugzeug.json` with `components/airfoils/*.dat`,
of the private repository `szymansk/da3Dalus-plugins`, branch `claude/plan-models-1798124011`, commit
`5effb44bdab38dc60fe5e1470ebb626d8ea3248b`, produced by **bauplan-digitalisierung 2.6.2** (9./10.11.2026); the
team confirmed in szymansk/da3Dalus-plugins#15 (comment of 2026-12-24) that they are the valid state. The
fleet recorded the app's own export of the DB (2026-11-08) until then; that is the older state, from before
the team's decisions: the spinner a body of its own (`role: spinner`), the canopy a plastic part only,
fairings with `role` and `attached_to`, VOODOO's wing devices `elevon`, and the fuselages cut accordingly in
10 models (A6M2_ZERO, BF109_E, D520_DEWOITINE, ESTRELA, F3A_COMPETICION, FW190_A8, MILES_MAGISTER,
P36_HAWK, SONAS_40, SPRITE; MILES_MAGISTER has 52 instead of 59 sections). Wing planforms and airfoil
coordinates are identical in the old and the new documents of all 28.

**Second source line (2026-12-24, gh-1448): the hinge positions unclipped.** The documents are the exports of
commit `dc83662adfa6cd7582926912f39ca7b26e32a59d` of the same branch (fetched read-only, verified blob by blob
against the commit's tree), produced by **bauplan-digitalisierung 2.8.1** (the file
`data/plan-models/REEXPORT_2026-12-24.md` of that commit states it). Against the exports of `5effb44` only the
hinge values of trailing-edge devices differ: `rel_chord_root` / `rel_chord_tip` are written unclipped (also
below 0, also 0 < w <= 0.05; before: 0), 4 decimals, with the mirror `control_surface.hinge_point` following
where the value is positive; edge segments whose section has under 1 mm chord or w < -5 are taken out of the
device (extra_300_ep 1, f3a_competicion 1, force_four 1, gee_bee_r3 1, p39 2, windfreak 3, wristocrat 3
segments); P-39's fin has its straight hinge line evaluated on the old sections (79 positive values moved by at
most 0.0029); the document of STING_RAY no longer has the stub section. 13 documents changed
(BF109_E, ESTRELA, EXTRA_300_EP, F3A_COMPETICION, FORCE_5, FORCE_FOUR, GEE_BEE_R3, MINI_FUNTANA, P39, SNOOPY,
ULTRA_MINI_STICK, WINDFREAK, WRISTOCRAT); STING_RAY's file did not change but its hash did (the export is the
copy now). Airfoil `.dat` files are equal. **Re-recorded on 2026-12-24**: every
golden of the fleet that moved with the documents (old/new tables in the PR of gh-1448).

**Third source line (2026-12-25, gh-1448): the plugin's re-exports and the profile side.** Three further commits of
the same branch, fetched read-only and verified blob by blob against the commits' trees (`git/blobs/<sha>`, the
blob hash of every copied file equals the commit's). `37ce7fd` (bauplan-digitalisierung **2.8.3**, szymansk/da3Dalus-plugins#56; the
method is in `data/plan-models/REEXPORT_2026-12-24.md`, section "profile side corrected") mirrors six airfoil files
back to their drawn side (z to -z, exact mirrors, deviation < 1e-6 c, thickness unchanged): the main wing of
SONAS_40, F3A_COMPETICION, EXTRA_300_EP, GEE_BEE_R3 and MINI_FUNTANA, and the fin of LITTLE_PLANK_III. `9d80058`
(on top of `37ce7fd`) delivers `flugzeug.json` and `components/airfoils/` of SPECTRE and LITTLE_PLANK_III (re-export
of szymansk/da3Dalus-plugins#53 with **bpd 2.6.4**: elevons, SPECTRE's tip fins, SPECTRE's flap device removed) and the
new model RCM_FLYING_WING (plugins#15). `d84b84f` (on top of `9d80058`) adds the new model ME_163B (Me 163B 1A,
plugins#15), three files. The whole tree `data/plan-models` was diffed between `dc83662` and `d84b84f`:
besides the files named here only the note `REEXPORT_2026-12-24.md` and the folder objects changed; no other
model changed. **STING_RAY's re-export of `9d80058` (camber sign of the horizontal tail and the wing) was not taken over at this point:** its document had the stub section at y = 0.063 mm (x 0.318419 m, chord 0.31005 m) back in front of the root rib
that `dc83662` had removed on request (plugins#23), which put the first section 2.2 mm from the root rib the plan's
100.2 mm is measured from; STING_RAY was taken over later (sixth source line). The airfoil `.dat` files of the six models are taken from `37ce7fd`/`9d80058` (they are equal in both),
`spectre_main_wing_kulfan.dat` changed with the re-export, `spectre_tip_fin_kulfan.dat` is new. The copies are named as
before (`<model>/<model>.airplane.json`, the folder of the plugin's `rcm_flying_wing_1259` is `rcm_flying_wing`, of
`geebee_r3` is `gee_bee_r3`, of `extra_300` is `extra_300_ep`).

**Fourth source line (2026-12-25, gh-1448): MAGNUM_60.** Commit `9040e51` of the same branch (one commit on top of
`d84b84f`, "MAGNUM_60 and CLOUD_NINER quick export without mass", szymansk/da3Dalus-plugins#15), fetched read-only and
verified blob by blob (`git hash-object` of every copied file equals the blob sha of the commit's tree). The whole tree
`data/plan-models` was diffed between `d84b84f` and `9040e51`: eight files were added, nothing else changed (no note, no
other model): `import/modelle/magnum_60/flugzeug.json` with its three airfoil files and `import/modelle/cloud_niner/`
with `flugzeug.json` and its three airfoil files. **Only MAGNUM_60 is taken over at this point.** CLOUD_NINER (RCM 10/91) was not: the kernel rejected its document as
a whole (`invalid_input`, `flaperon_with_flap_or_aileron`: the main wing had a flaperon device `ail` and, one section
before it, a split `flap` device that the plan marks as optional; the kernel does not allow the two together). STING_RAY's
corrected export was still pending and was not taken at this point.

**Fifth source line (2026-12-25, gh-1448): CLOUD_NINER without the optional split flap.** Commit `a9e24e0` of the same
branch (szymansk/da3Dalus-plugins#15, "CLOUD_NINER without the optional split flap as control surface"), the document
`import/modelle/cloud_niner/flugzeug.json` (blob `bdd8e2311eeb3414966e7e488a7cabc4a0705f66`), fetched read-only and
verified (`git hash-object` of the file equals the blob sha; the three airfoil files are those of `9040e51`, their blob
shas equal in both commits). The team's statement was checked against the document of `9040e51` (blob `a6e1b1c`) by a
structural diff: exactly two keys are gone, `trailing_edge_device` and `control_surface` (both named `flap`, role `flap`,
hinge 0.6964 / 0.696, deflection 0 with a positive stop of 60 deg) at `main_wing` `x_secs[1]` (y = 49.6 mm); the flaperon
`ail` at `x_secs[2]` is unchanged, and so is every other value, including the section at the flap's outer edge
(`x_secs[2]`, y = 203.9 mm, which stays as geometry). The commit also adds four lines to `data/plan-models/README.md`
(the plan's sheet 2 says "AREA FOR OPTIONAL SPLIT FLAP ON BOTTOM"; the flap is not exported because da3Dalus does not
allow flaperons plus flaps on one wing). The tree `data/plan-models` was diffed between `d65931a` (the commit before
`d657dba`) and `a9e24e0`: three files changed, the note above, CLOUD_NINER's `flugzeug.json` (+1 -17 lines) and STING_RAY's
`flugzeug.json` (`d657dba`: root section x_le 0.317024 -> 0.317008 m, chord 0.31284 -> 0.313055 m, no stub section;
taken over later, sixth source line). No other model and no airfoil file changed. Because the plan's
split flap is not a device in the document, **the kernel's rule "flaperons XOR ailerons + flaps" is not met by the plan
model as the plan draws it; the document carries the flaperon only.** Taken over: CLOUD_NINER only.

**Sixth source line (2026-12-25, gh-1448): STING_RAY, the final corrected export.** Commit `d657dba` of the same branch
(szymansk/da3Dalus-plugins, "data: STING_RAY root from the final PR 60 rule", parent `d65931a`), the document
`import/modelle/sting_ray_rcm_363/flugzeug.json` (blob `4511dffb3d7b30038b2b8b307144a4eb72fa511e`) with its three airfoil
files, fetched read-only and verified blob by blob (`git hash-object` of every file equals the blob sha of the commit's
tree; the commit changes only `flugzeug.json`). The exporter is bauplan-digitalisierung **2.8.5**
(szymansk/da3Dalus-plugins#60, "no stub section at a broken root corner of a symmetric surface"; the commit message of
`d657dba` itself does not name the version). What changed against the copy of `dc83662`: the **camber sign** of the main
wing and the horizontal tail (the airfoil files of plugins#56, `37ce7fd`/`9d80058`; the vertical tail's file is unchanged,
the copy's main-wing and horizontal-tail `.dat` files changed); the **root section** of the main wing, now at the centre
line (y 0.002262 -> 0.000063 m, x_le 0.317024 -> 0.317008 m, chord 0.31274 -> 0.313055 m, z_le -0.079142 -> -0.079231 m;
30 sections as before, the second section at y = 52.321 mm; the `dc83662` copy's root rib sat at y = 2.262 mm); the
`z_le` of the horizontal tail's 19 sections by up to 0.182 mm (a consequence of the camber sign), and 1 micrometre at the
main wing's third section. Nothing else differs (a structural diff of the two documents: 24 values). History: `9d80058`
delivered the camber-sign correction but with the stub section back (y = 0.063 mm, 31 sections, 2.2 mm in front of the
root rib) and was not taken over; `d65931a` removed the stub (root chord 0.31284 m) but its best-glide computation did not
converge, a kernel defect fixed in gh-1570 (`test_minimum_drag_speed_start.py`, documents in
`tests/fixtures/sting_ray_gh1570/`); `d657dba` replaces `d65931a` with the final root of the plugin's rule (root chord
0.313055 m instead of 0.31284 m). The tree of the commit was not diffed beyond STING_RAY's folder. The frozen
`asb_reference` of STING_RAY moved to (0.4912120, 1.7228351, 0.2942789) (S, b, MAC; `d65931a` gave 0.4912007, 1.7228351,
0.2942714 in a previous run), the CG mark (`xyz_ref` x 0.417204 m, 100.2 mm behind the root nose: 100.196 mm now) did not
move. The golden row was re-recorded whole (old/new table in the PR of gh-1448).

**Seventh source line (2026-12-26, gh-1448): SPECTRE, BARRACUDA and ALBATROS_4 re-exported.** Commit `3bd7bcc`
(`3bd7bcc51a68aba1ca8822704d4413af0d61aa44`) of the same branch (szymansk/da3Dalus-plugins), the documents
`import/modelle/{spectre,barracuda,albatros_4}/flugzeug.json` and their `components/airfoils/` files, fetched read-only
and verified (`git hash-object` of every file equals the blob sha of the commit's tree). Only the three documents and one
airfoil file differ from the copies of the earlier source lines (SHA-256 of the airfoil files compared; no other file of
these models changed): **SPECTRE**: the 13 outer sections `x_secs[7..19]` of the main wing use the new
reflex profile `spectre_reflex_CC.dat` (new file, copied as is) and their twist is -5.57 deg instead of -0.213 deg
(`x_secs[0..6]` keep `spectre_main_wing_kulfan.dat` and -0.213 deg); **BARRACUDA** and **ALBATROS_4**: the V-tail
devices (5 in BARRACUDA, 17 in ALBATROS_4) changed role `elevator` -> `ruddervator` and name `elev` -> `rdvt`; nothing else differs
(a line diff of each document against its former copy shows exactly these values). The copies keep the fleet's names.
STING_RAY and every other member are untouched.

**VOODOO, a plan fact recorded with this source line (document unchanged).** The elevon stops 0 / 53 deg come from
rib W10 ("Max. down / Neutral / Max. up", no angle printed): 0 deg is the elevon flush with the lower surface, which
is full **down**. The neutral position is about 19 deg up, measured on the plan by the digitising team (their reviewer:
14 to 17 deg); the article says "'neutral,' depending on trim, will actually be about 30 deg of 'up'"
(szymansk/da3Dalus-plugins#15, 2026-12-26). The kernel takes deflections as parameters and refuses a stored
deflection on a device that is not a flap, so the document keeps `deflection_deg` 0: **VOODOO's goldens are those of
the elevons flush with the lower surface, not of the trimmed aircraft as flown.** Its small fin (0.179 m from the
fuselage datum, about 134 mm above the fuselage back) and with it the small weathercock stability are as drawn.

Each copy **is** its export, byte for byte (`xyz_ref` is the designer's CG mark, `total_mass_kg` the mass
below; the airfoil `.dat` files are the export's, so nine of them differ from the former copies in their name
line and number format only, not in a coordinate). The copies carry **no** addition. The export serves the
spar dimensions in millimetres (as WIESEL's and RV-7's did); the copies keep the spar fields verbatim (no
solver reads them). The export's `total_mass_kg` equals the fleet's mass in all 28 (checked, none differs);
the tests still pass the mass as a value. The masses were settled with the maintainer on 2026-11-07 and equal
the DB's `aeroplanes.total_mass_kg`. The **raw** hash is that of the export's file, the canonical one of its
JSON.

| model | DB id | copy | SHA-256 of the export file | SHA-256 of the export as canonical JSON | mass | source of the mass |
|---|---|---|---|---|---|---|
| A6M2_ZERO | 99 | `a6m2_zero/a6m2_zero.airplane.json` | `c6380c96857de22995d547d34bb1f1f8da0b6fa7474bc1c1b3aaf447d96a3aac` | `5307a2eed949bd19f801b8425b7564e95ad54454f86cd7ac1b56e7e980d0c095` | 0.36 kg | plan states "Full Weight 360 g" (A6m_Plans.pdf, sheet 1, table); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| AERONCA_CHAMP | 100 | `aeronca_champ/aeronca_champ.airplane.json` | `5d2faac2cd455f27fa93137411e3388dde632bcb8664c9c438690d57c5dd4cd9` | `c263938fa11478c8a3de68662bb3928cb533ed150afbbd57a939e7493186a24c` | 0.39 kg | RC parkflyer: median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| ALBATROS_4 | 101 | `albatros_4/albatros_4.airplane.json` | `070c6e4ace48a35b6b3ecb635029bd685d96dba5fe58daedcad455eb3e9cfd5e` | `e9950117f8aedcaa76faf79976511ec52ee19cdeef7c47d9b675ed7bfebc49c6` | 5.0 kg | plan: "Peso 5000 g" (albatros_4.pdf, page 1) |
| BARRACUDA | 102 | `barracuda/barracuda.airplane.json` | `51c203ce2edc4ac9da08962d35909b82dc441fa6d80da2f4538749e7f2a061f0` | `642c5d6c90b5281f7b9ef6d625d02bfd3f70b79ae34910dffb21da0f44f7f193` | 1.54 kg | slope glider: median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| BF109_E | 103 | `bf109_e/bf109_e.airplane.json` | `eec109275e1b52c75614673211020079d17cc091856dffa0cbde9025f6b10306` | `b90155780dbc72d201eaf667728879459649478e50247345d0ebadc964a0fe73` | 0.36 kg | plan states "Full Weight 360 g" (BF109_Plans.pdf, sheet 1); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| D520_DEWOITINE | 104 | `d520_dewoitine/d520_dewoitine.airplane.json` | `42d4b578b21e99f4b875f31e363a87666e7528864614e96f32fc3440f823cf0c` | `0906a75b32a9a01d9671e7e02eaf36d4b9277622a53dbcf81262614c3747f744` | 0.36 kg | plan states "Full Weight 360 g" (D520_Plans.pdf, sheet 1 (the table is headed "Dewoitine 551")); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| DARDO | 105 | `dardo/dardo.airplane.json` | `ab6e450d7685e75c5a447fa44c3bc28841e8595ca37d5eac70df92f4cf2c26f9` | `01e240faf76a09dc8db76a08ee612c18fd58a2fa4e1c66373dff54d96ee464cf` | 1.35 kg | plan: "PESO (en orden de vuelo): 1350 g" (Plano-Dardo-Modelhob.pdf, title block) |
| ESTRELA | 106 | `estrela/estrela.airplane.json` | `5a73e608c60ccbbc45076ec0b22a4ab9ad02f0703da2884085bd0304ddbc2ead` | `81d1f720deb70b98b1bf119f3811efdfdf9cc57d7f31150bf4aa97d95f9e978d` | 1.7 kg | plan: "POIDS : 1600 – 1800 GR" (ESTRELA.pdf, page 1, title block); the fleet takes 1.7 kg, ~74 g/dm2, confirmed by the maintainer |
| EXTRA_300_EP | 107 | `extra_300_ep/extra_300_ep.airplane.json` | `2f1476183e43411e714c7e31399e98507c322093ee39148773f278c7e661a8d2` | `d24aea542dea4462eb11d7c0d9a52dcdad61560deb214388914a681019a803a4` | 0.75 kg | plan: "Flying weight 26.5oz / 750g" (extra_300.pdf, title) |
| F3A_COMPETICION | 108 | `f3a_competicion/f3a_competicion.airplane.json` | `899f619f911aa17a7faa3fef8483ecac66b2f99e2eb88624fdfa93ef038c86ec` | `88680a36e8c939eb0001f60946bd251ad31b44dd321307a76734f05f73083553` | 4.7 kg | DB, unverified (from the plugin, not confirmed); the plan states no weight; its ~70 g/dm2 was raised as a question and is not answered |
| FORCE_5 | 109 | `force_5/force_5.airplane.json` | `e9606282a9af213aa342714a3d079bee8f6ec3e01300a52523939617526a341b` | `954fb0fbdd14e4e19871615130af73d350c0cf2b7754a3d16c9521b42f337a0e` | 1.22 kg | plan: "WEIGHT: 42-44 OZ." (force_5_100in_oz8943_4.pdf) |
| FORCE_FOUR | 110 | `force_four/force_four.airplane.json` | `d2c127480884a18496b78ab87f9ca8ed9546aabdac65fbc9acd5035aa1f7f03d` | `e21adad63c28729b7e11ff325b1f23800a0917f49f538de96e7521063de4fa5a` | 0.68 kg | plan: "total weight 24.0 ozs (prototype)" (force_four.pdf) |
| FW190_A8 | 111 | `fw190_a8/fw190_a8.airplane.json` | `fd9aea8b1c70e9c7f963cd3b89a1c8ffed1c2d1c5db630e2ecbe4b3ba4e97310` | `454dc2cc0991a21f2d5fd607cb0c147bfc153b4bf96931b96661c750d540eaf4` | 0.35 kg | plan states "Full Weight 350 g" (Fw190_A8_Plan-A0.pdf, sheet 1); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| GEE_BEE_R3 | 112 | `gee_bee_r3/gee_bee_r3.airplane.json` | `4a2355d6948cb9670e914efafb7cd0d5aba261d6b21670d1ed70db16014b653b` | `c5525a30f769ae02c9a72081c4e67af6afe89fef05ed5a57e136849209c8ae3f` | 12.0 kg | plan: "Estimated weight dry: 26 - 28 pounds" (geebee-r3_redbull_2640mm.pdf, page 1, title block); plan: estimated dry weight 26-28 lb, the fleet's 12.0 kg lies inside it; fuel not added |
| KASTAWAY | 113 | `kastaway/kastaway.airplane.json` | `5e73c15b0e2112514a96a1776fdd7a2fa6315d827d5b9924e582acde16825739` | `2b5a1cb3207b727d3ce1d775f27aacd67c56ce71378c3e1d05a3e7d284b7b577` | 0.65 kg | RE glider: median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| MILES_MAGISTER | 114 | `miles_magister/miles_magister.airplane.json` | `c2e6ebf35b846bc0630ca119110645e8ffe15e862760060934ddb5368b68ff9b` | `3ed935e29b831615b19ce79bb06fa1678270a47e641b2f0db2f105f374f94611` | 0.36 kg | plan states "Full Weight 360 g" (Miles_Magister_Plans.pdf, sheet 1); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| MINI_FUNTANA | 115 | `mini_funtana/mini_funtana.airplane.json` | `060a764fdffd54a06712463672a87768d45d1ad0bb30d91df6243926bb00a97f` | `084997ef299514e88cd442399a0ac17ea120654ae16f05aa7b0a74000f348d93` | 0.539 kg | plan: "19 oz. Weight" (Mini_Funtana_Plans_R3.pdf, title block) |
| P36_HAWK | 116 | `p36_hawk/p36_hawk.airplane.json` | `bb3c9777abfe06af7072e130d7c43914d75c3abba62c0d3311a73d7f479bd6a7` | `bc8bac1ce1a1787cbcc1ae0aa406bcd59e69e1873cbaeddb636eb6a8e96ebf49` | 0.36 kg | plan states "Full Weight 360 g" (P36_Plans.pdf, sheet 1); DB value, the six 0.75 m warbirds share dimensions, equal mass accepted as consistent (maintainer); the plan series gives the same figure on every sheet, the digitising team assesses it as series template stock (szymansk/da3Dalus-plugins#51), not a design weight of this model |
| P39 | 117 | `p39/p39.airplane.json` | `2e05cedbb16e64830bb708f3245ab87308cdb1e1a1e5fa601ba645ecc6d20f21` | `63c37801f5324757a636418f83a4c374ef4d0520aeb23618566a166e3641f723` | 9.5 kg | median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| SNOOPY | 118 | `snoopy/snoopy.airplane.json` | `e31fb1d39556768c708558c199e4c713772b4c8b21b6280a304828f91880399b` | `b5638d300cff3c7948ea576eb22fff10f89224f2b722e2a0864460536c2409f9` | 1.474 kg | plan: "FLYING WEIGHT : 52.0 OZ." (snoopy_125in_rcm-498.pdf, sheet 1) |
| SONAS_40 | 119 | `sonas_40/sonas_40.airplane.json` | `85d688da73d37d72de584b1e3064490974ca1cba7815487841a4bd9c8e746ccf` | `13dac07247fa02f7eb1862d17c23cb0c43f7aaf59839553398cc551fc1e06b7a` | 2.1 kg | median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| SPIRIT_100 | 120 | `spirit_100/spirit_100.airplane.json` | `09c944b62175ccbbd527a55815248f407fdb5756547befcfbb90a530d4fc05fc` | `8441e2b8ee5b903a3c7d3bef0a0c95e43710eb9093e6c448f671bfe03e1b2d3a` | 1.26 kg | median wing loading of comparable models of the RC-Network table x S (accepted by the maintainer) |
| SPRITE | 121 | `sprite/sprite.airplane.json` | `193cbad81f3e3350bca97006c0ac4fb43e31e5135e0633c0dba1d70584902712` | `288755acc125f46b0415520d8fdcc4c75919ad4c6376751b6bee10d10fcb106e` | 1.0 kg | basic RC aerobatic, 1.5 cc diesel (maintainer); median 53 g/dm2 of the 1.5 cc models of about 1 m of the RC-Network table (Bronco, Race Rat, Amateur II, Auster Aiglet, Amateur) x 19.0 dm2 |
| SUPER_TRIDENT | 122 | `super_trident/super_trident.airplane.json` | `4ffa6612c01404d32ce73fc9ec9a9dc6a8d0da08f90c2416d73e0de3b877f4ff` | `1146f925d76b0dfcb6b1130b67750f5994d7e396410a6edeeeb9f0ce24b69168` | 1.05 kg | plan: "WEIGHT (WITHOUT R/C EQUIPMENT) 0·85 Kg" (super_trident.pdf, sheet 1); the plan's 0.85 kg is no flying weight; the fleet's 1.05 kg is a DB figure, 0.20 kg above it for the R/C equipment (an assumption, the plan gives no figure for it) |
| ULTRA_MINI_STICK | 123 | `ultra_mini_stick/ultra_mini_stick.airplane.json` | `f18354d5c4abaf277dfae5365ac040279266d11f9cd0dc1a3749a4d24cc52810` | `4fc51b234e816e79c150e9392a701511655a86d3f3abb7b719300f6379840684` | 0.35 kg | DB, unverified (from the plugin, not confirmed); the plan states no weight |
| VOODOO | 124 | `voodoo/voodoo.airplane.json` | `408ee1ed683e2a76acaa0da2dbf68f41c2e472805c5e776b38f203fab37bc53e` | `1ed02692e5e336390136145373a772774bb22dce4f59b012ab330a324670500a` | 1.16 kg | no weight in plan or article (A. Searl, Radio Modeller 7/1971, 69.5 in tailless slope glider, no motor); median 21.5 g/dm2 of the unpowered flying wings of the RC-Network comparison table (Slowing, Little Big Wing, Hot Shot, Chinook, Geier, Solo) x 54.1 dm2 |
| WINDFREAK | 125 | `windfreak/windfreak.airplane.json` | `bddfe00c24461e4c7afda01c724a81ad83fd9395b2ab46b45de45bf21324abc4` | `f1ba1e1efd4908b090cc2fb7650b53147a2f3c472f38a04a6f3a4f96134dd542` | 2.6 kg | no weight on the plan; median 28.8 g/dm2 of the plank flying wings of the RC-Network table x 90.7 dm2 |
| WRISTOCRAT | 126 | `wristocrat/wristocrat.airplane.json` | `cc783acd552f59ab909715b48e000fcde030743e5ecc4cccef72b01988fb842d` | `6dd652dbb272ae9e79e5bbe92cab9650c5104b2be44536405e9c075e53e401cc` | 0.34 kg | plan: "WEIGHT 11 TO 13 OZ." (Wristocrat.pdf) |

The surface types are the DB's: a horizontal and a vertical tail, except ALBATROS_4 and BARRACUDA
(`v_tail`, 37.5 and 45 deg from the horizontal, root to tip leading edge), the flying wings VOODOO and WINDFREAK (a main
wing and a fin, no pitch surface) and WINDFREAK's `tip_plate` (`winglet`, the canted plate at the
tip). The export gives the bodies their roles: the bodies named `canopy` (A6M2_ZERO, BF109_E,
D520_DEWOITINE, EXTRA_300_EP, F3A_COMPETICION, FW190_A8, P36_HAWK) are `canopy` on `fuselage`, a `spinner` is
a body of its own on `fuselage` (A6M2_ZERO, BF109_E, D520_DEWOITINE, ESTRELA, F3A_COMPETICION, FW190_A8,
SONAS_40, SPRITE), and AERONCA_CHAMP's `equipment_box`, D520_DEWOITINE's `radiator` and `deck_fairing` and
P36_HAWK's `deck_fairing` are `fairing` on `fuselage`; the solvers merge each into the fuselage body
(`canopy_merged_into_fuselage`, `spinner_merged_into_body`). Several vertical tails start with a zero
chord at the root rib; that is the DB's geometry too.

The DB's CHEKKER is not used: its fin has 48 ribs against the source's 12 and its wings and airfoil
files carry other names; the source file is the better document.

### The plan CG marks and the comparison models (gh-1448)

The plugin that digitised the plans (`szymansk/da3Dalus-plugins`, branch `claude/plan-models-1798124011`,
commit `5effb44`, `data/plan-models/import/modelle/<model>/flugzeug.json`; discussion in
szymansk/da3Dalus-plugins#15) delivers, per plan model, a geometry document whose `xyz_ref` is the
**centre-of-gravity mark the designer drew on the plan**. `PLAN_CG_MARKS` in `aero_kernel/reference_fleet.py`
is the table of those marks: `x_m` is that `xyz_ref` x in the frame of the document (m), the distance the
plan states behind the main wing's root nose (`behind_root_nose_mm`), the stated range where the plan has
one (`x_forward_m`, `x_aft_m`) and the `source` text or symbol. The fleet's documents carry the mark as
their own `xyz_ref`; `test_plan_cg_marks.py` checks that `x_m` is the `xyz_ref` x of the document, and that
`x_m`, the stated distance and the root leading edge of the document (the nose of the first section of the
main wing) agree within 0.2 mm.

A mark is the designer's choice for a model that flies, **not an optimum**: the comparison with the
kernel's neutral point asks only whether the kernel calls a flying model unstable
(`test_plan_batch_golden_relations.py` for the recorded goldens, `test_plan_comparison_fleet.py` with the
real solvers). A mark far ahead of the neutral point is a stable model, not a failure.

Since 2026-12-24 the 28 documents of the plan batch **are** the plugin's current exports, so the table and
the documents come from one source (see the plan batch above for what the export changed against the
fleet's former copies).

Marks (`PLAN_CG_MARKS`, 31 entries: 24 of the plan batch and the seven comparison models):

| model | x_m (document frame) | behind root nose [mm] | range stated by the plan | source |
|---|---|---|---|---|
| AERONCA_CHAMP | 0.147152 | 47.6 | - | plan text "Balance 1-7/8 in", symbol in the side view |
| BARRACUDA | 0.310203 | 51.1 | - | symbol "C.G." |
| DARDO | 0.430515 | 143.2 | - | symbols MIN. and MAX. in the side view, 130.8 / 143.8 mm behind the ROOT-RIB nose (the digitising team's 400 dpi re-measurement; the 143.2 mm is the mid point measured from the wing nose extended to the centre line: 137.5 + 5.70 mm sweep); the stated range (36.5 / 41.6 % MAC, about x 0.427 / 0.437 m) is not turned into document x with certainty (see the README) |
| ESTRELA | 0.362840 | 75.8 | - | symbol in the side view |
| FORCE_5 | 0.374787 | 85.7 | 85.7 to 98.4 mm | plan, "C.G. Range" |
| FORCE_FOUR | 0.227627 | 37.4 | - | plan; a second mark at 36 % chord applies with 5 deg elevator trim at 5 to 10 mph |
| GEE_BEE_R3 | 0.820800 | 158.6 | - | CG symbol in the side view |
| KASTAWAY | 0.257641 | 62.4 | - | symbol in the side view |
| MINI_FUNTANA | 0.243710 | 82.5 (79.2 at the fuselage side) | - | plan text "Balance Point for Precision 3.12 in" = 79.2 mm behind the nose **at the fuselage side**; 82.5 mm behind the nose of the first section at y = 0, because the leading edge is swept 3.3 mm back to the fuselage side (half-width 44.147 mm) |
| SNOOPY | 0.395737 | 87.5 | - | CG symbol |
| SONAS_40 | 0.344741 | 72.4 | 68.6 to 76.2 mm | plan text "CG 2.7 in to 3 in" |
| SPIRIT_100 | 0.452121 | 92.5 | 85 to 100.1 mm | plan, "Balance Range" |
| SPRITE | 0.260858 | 82.5 | - | symbol "Balance point" in the plan view |
| SUPER_TRIDENT | 0.329061 | 55.5 | - | arrow "BALANCE POINT" |
| VOODOO | 0.319281 | 133 | 115.4 to 173.7 mm | filled C.G. symbol; "Dead safe" to "Max aft" |
| WINDFREAK | 0.331214 | 81.2 | - | symbol "C.G." |
| WRISTOCRAT | 0.228318 | 53.8 | - | symbol "CG" in the side view |
| ALBATROS_4 | 0.551862 | 128.2 | - | sheet 2, one mark (ellipse with a cross, no limits, no numbers); 126.8 mm behind the plan's root nose (the team's re-measurement), 128.2 in the export because its wing nose lies 1.4 mm further forward (423.7 instead of 425.1 mm) |
| MILES_MAGISTER | 0.156548 | 40.5 | - | mark "CG" on the wing plan view |
| A6M2_ZERO | 0.145580 | 30 | - | mark "CG" on the wing plan view (about 10.6 % MAC, far forward as on the plan); a second mark in the section view of sheet 2 lies 3.6 to 5.5 mm further aft |
| BF109_E | 0.173181 | 30 | - | mark "CG" on the wing plan view (about 10 % MAC) |
| D520_DEWOITINE | 0.207558 | 30 | - | as BF109_E (same plan series) |
| FW190_A8 | 0.171321 | 30 | - | as BF109_E (same plan series) |
| P36_HAWK | 0.094103 | 30 | - | as BF109_E (same plan series) |
| LITTLE_PLANK_III | 0.331174 | 76.2 | - | plan text "start with the C.G. 3 in from the wing leading edge": a starting position, no range (the Italian leaflet says 75 mm) |
| SPECTRE | 0.582787 | 320.8 | - | symbol "C.G." on the root section; no number and no range in the plan |
| STING_RAY | 0.417204 | 100.2 | - | CG symbol (32 % of the root chord); no range in the plan |
| RCM_FLYING_WING | 0.280271 | 57.15 | - | plan text "2-1/4 in IMPORTANT!" from the wing leading edge (57.15 mm); no range in the plan |
| ME_163B | 0.388651 | 215.4 | 207.6 to 223.3 mm | plan, "C.G. RANGE" (two symbols); the document's mark is the mid point |
| MAGNUM_60 | 0.461010 | 94.2 | - | C.G. symbol (31.3 % of the root chord of 301.4 mm, the team's measurement); no number printed, no range in the plan |
| CLOUD_NINER | 0.385546 | 104.4 | 104.4 to 115.1 mm | plan, fuselage side view: "OPTIMUM BALANCE POINT" (first flight, the exported mark) and "REAR BALANCE LIMIT" (aft limit, not in the document); the plan states no forward limit, so the range is optimum to rear limit; the team's 31.4 % and 34.6 % of the root chord are not 104.4 / 334.5 = 31.2 % and 115.1 / 334.5 = 34.4 %: **open question to the team** |

Left out on purpose:

- EXTRA_300_EP, F3A_COMPETICION, ULTRA_MINI_STICK and P39: the plan has no mark and the plugin
  *assumed* one (28 %, 30 %, 28 % and 25 % of the mean chord). An assumption is not a designer's choice.
- DARDO's range: the plan symbols MIN. and MAX. are stated as 36.5 and 41.6 % MAC (about x 0.427 and
  0.437 m), but the document's mark is 38.5 % of the kernel's MAC, not the stated 38 %, so the percentages
  do not turn into document x within 0.2 mm with certainty; only the mark is taken.
- ALBATROS_4: the plan draws one mark under the heading "Balance range" (no limits, no numbers); the
  width of its ellipse (115.8 to 137.8 mm) is not stored as a range, at the team's explicit request.
  FORCE_FOUR and A6M2_ZERO have a second mark (the source column) that is not a range.

MINI_FUNTANA's two numbers describe one point with two noses (the plugin, 2026-12-24): the plan's 79.2 mm
is behind the nose at the fuselage side (the fuselage is 44.147 mm wide per side at the wing, section
x 0.1863 m), the leading edge is swept 3.3 mm back there, so the point is 82.5 mm behind the nose of the first
section at y = 0, `xyz_ref` x 0.24371 m. `PlanCgMark` records both (`behind_root_nose_mm` 82.5,
`stated_behind_nose_at_fuselage_side_mm` 79.2 with `fuselage_side_y_m`), and the test checks each against the
leading edge of the document at its own y within 0.2 mm; the check is not loosened for the others.

STING_RAY: the exports of `5effb44` and `9d80058` began the main wing with a stub section at y = 0.063 mm, an
artefact of tracing the chamfered root corner at the centre line. The copy is the export `d657dba`
(sixth source line): no stub, 30 sections, the first section at y = 0.063 mm **is** the root rib the plan's
100.2 mm is measured from, and the second section is 52.26 mm further out.

The seven comparison models are copied as delivered (the copy is the source; SHA-256 below, of the export). They are
not in `PLAN_BATCH` (the 28 of #1372); `PLAN_COMPARISON` is their own group, the one with a CG-mark comparison.
Since 2026-12-25 (maintainer decision, gh-1448) they are also computed through the MVP chain and have golden
rows in `test_plan_batch_fleet.py` (`PLAN_GOLDEN` = `PLAN_BATCH` + `PLAN_COMPARISON`).

| model | copy | SHA-256 of the source as canonical JSON | mass | source of the mass |
|---|---|---|---|---|
| LITTLE_PLANK_III | `little_plank_iii/little_plank_iii.airplane.json` | `50081d94dc22a75982e044580a8dd58d9fe709478d0ab878fc0f64bb26c6ca9c` | 0.92 kg | plan: "Peso in o.d.v.: 920 g" (Little_Plank_III_Plan.pdf, page 1) |
| SPECTRE | `spectre/spectre.airplane.json` | `130056064e8d0b04fb83b06627d459bf410969ce81c9ea52ecd4e9f2086e277b` | 1.42 kg | **estimate, not from the plan** (`total_mass_kg` is `null`): 21.5 g/dm2, the median of the unpowered flying wings of the RC-Network table (as VOODOO), times S = 65.8 dm2 (the document of 3bd7bcc; 65.5 dm2 and 1.41 kg with 9d80058, 65.2 dm2 and 1.40 kg before that); to be confirmed by the maintainer |
| STING_RAY | `sting_ray/sting_ray.airplane.json` | `c3517e2cc7c4e02832567bdabbe533bae84fbc6760b018bbc0e3d7d24129bb6e` | 2.948 kg | plan: "WEIGHT 6-1/2 LBS." (sting_ray_rcm-363.pdf, sheet 1) |
| ME_163B | `me_163b/me_163b.airplane.json` | `0d27a579cc800b5a6df515dec4e46e15d62876c11aed98eed9a1f00e5a14ec4a` | 3.18 kg | published, not on the plan: "7 lbs dry less take-off dolly" (Outerzone plan page ID=7303, Me 163B, Model Airplane News, Nov 1976, "For .40 - .60 power", https://outerzone.co.uk/plan_details.asp?ID=7303), 7 lb = 3.175 kg, rounded to 3.18 kg; dry (no fuel), without the take-off dolly; quoted by Outerzone from the article; page read through a summarising fetch tool, wording not checked against a scan; the plan itself gives no weight (sheet 2, fuselage side view: "ENGINE, .40 TO .60", "2 1/4 SPINNER", "TANK BAY (10 OZ. KAVAN SQ.)"); the document's `total_mass_kg` stays `null`. History of the fleet figure: 1.03 kg until 2026-12-25 (21.5 g/dm2 x S, the rule for unpowered flying wings, made before the plan's engine was read), then 2.90 kg the same day (the flying weight of STING_RAY, same engine class), 3.18 kg since the article's figure was found |
| RCM_FLYING_WING | `rcm_flying_wing/rcm_flying_wing.airplane.json` | `d48a26499eb4e9f9dc400daf097f676cfcad930793fc5bac0e88e4386e9d5814` | 1.20 kg | estimate, not from the plan: equipment named on the plan (Graupner Speed 600, 7-cell 1400/1700 mAh flight pack, 270 mAh receiver pack, speed controller, 7x5 propeller; szymansk/da3Dalus-plugins#15) about 0.8 kg by typical component masses plus about 0.4 kg airframe for 30.1 dm2; component masses are not plan values. Supporting evidence, not the basis: Outerzone plan page ID=10583 (https://outerzone.co.uk/plan_details.asp?ID=10583, Dennis Tapsfield, 44 in, 540 buggy motor) gives a wing loading of about 13 oz per sq ft = 39.7 g/dm2, x 30.1 dm2 = 1.19 kg; page read through a summarising fetch tool, wording not checked against a scan. Open question: the page gives the plan as RCMplans ref 1258, this export says 1259 |
| MAGNUM_60 | `magnum_60/magnum_60.airplane.json` | `6401090d8a7682093a7bc5712f63844ca565f588a178f0cb79ceccb311a82ed5` | 2.95 kg | estimate, not from the plan: no engine named on the plan; the '60' of the name read as the .60 engine class (an inference); taken as the flying weight of STING_RAY (engine class .49-.61, plan 6-1/2 lb = 2.948 kg), rounded; szymansk/da3Dalus-plugins#15; the document's `total_mass_kg` is `null` |
| CLOUD_NINER | `cloud_niner/cloud_niner.airplane.json` | `66592e35b0ca11811dc4382b969c394aa74f8f54afda8fde61a853fb64b114c5` | 2.95 kg | estimate, not from the plan: the plan names a K&B .65 Sportster; taken as the flying weight of STING_RAY (engine class .49-.61, plan 6-1/2 lb = 2.948 kg), rounded; szymansk/da3Dalus-plugins#15; the document's `total_mass_kg` is `null` |

- LITTLE_PLANK_III: a plank (Brett, 1524 mm) with a fin, no pitch surface; since `9d80058` the elevons are
  `elevon` devices, not symmetric (`elevator` before), and the fin's profile is on its drawn side;
  airfoil EH 1.5/9.0; mark 3 in behind the wing's leading edge, a *starting* position.
- SPECTRE: a swept flying wing, 2333 mm. The export of `dc83662` lacked the reflex at the tip, the wing-tip
  rudders and a small control surface behind the trailing edge, and the dihedral is ambiguous in the plan, so its
  zero-moment and trim values were not meaningful. The re-export of `9d80058` (bpd 2.6.4, plugins#53) carries elevons
  on the wing and tip fins (`tip_fin`, a vertical tail), and the three `flap` devices are gone; the dihedral
  ambiguity was not restated by the team and is not re-checked here. A golden row records what the kernel computes
  for the export as delivered, not for the aircraft. It has no mass in the plan.
- STING_RAY: a low wing, 1.76 m, horizontal and vertical tail; the plan gives no control deflections
  (marked missing, not guessed); the span is drawn 67.8 in against 69-1/4 in in the text, exported as drawn.
- RCM_FLYING_WING (RCM plan 1259, plugins#15; `9d80058`): a rectangular flying wing, span 1108 mm, chord 284.3 mm,
  30.1 dm2 (measured on the plan's scale bar; the plan gives neither span nor area), no dihedral, no washout, a pod
  fuselage, `main_wing` with an `elevon` (155 to 469 mm per side, stops 6.9 deg down / 17.4 deg up), a `twin_fin` of
  two plates at y = +-126.8 mm with rudders and a `ventral_fin`. The plan gives no weight, so `total_mass_kg` is `null`
  and the fleet's 1.20 kg is an estimate (mass cell above). **Neutral reflex:** the plan text "set elevons with 1/8 in
  up at neutral" means a reflex of -3.4 deg in the kernel's sign convention (trailing edge down positive); the export
  keeps `deflection_deg` 0 and the reflex is a caller parameter (source: plan text, szymansk/da3Dalus-plugins#15),
  **not applied in the goldens** of this member. The mark is the plan's "2-1/4 in IMPORTANT!" = 57.15 mm behind the
  leading edge, `xyz_ref` x 0.280271 m.
- ME_163B (Me 163B 1A, MAN, John Moss; plugins#15, `d84b84f`): a swept flying wing (leading edge about 27.5 deg), span
  1550.7 mm, root chord 439.4 mm, 47.8 dm2, with one fin (`fin`, a vertical tail with a rudder), `elevon` devices
  (473.4 to 740.8 mm of the half span), a fuselage with spinner and canopy as bodies of their own. The mark is a **range**
  (plan text "C.G. RANGE", two symbols): 207.6 to 223.3 mm behind the root leading edge; the document's `xyz_ref`
  x 0.388651 m is its mid point (215.4 mm). The export's own statements of its limits: one airfoil per surface (the
  cambered tip rib R11, about 3.4 % camber, is not in the export); washout -4.0 deg at rib R11 (s 738.5 mm), read from
  the building jig and assumed linear from the root, constant outboard (the document's twist is -2.75 deg outboard of
  R11, because the root incidence is +1.25 deg); incidence +1.25 deg at the root, read from the root airfoil drawn in the
  side view; control deflections and weight are not in the plan; the two sheets disagree by about 1.5 % in bulkhead
  spacing. The export notes that the elevon mixer control name may exceed AVL's 15 characters; the kernel computes the
  AVL world without error for it (see the recorded results).

- MAGNUM_60 (plan 990, plugins#15; `9040e51`): a conventional model, span 1784.6 mm, rectangular wing of 301.4 mm
  chord, horizontal and vertical tail, a spinner body and a fuselage. The mark is the plan's C.G. symbol, 94.2 mm
  behind the root leading edge (31.3 % of 301.4 mm), `xyz_ref` x 0.46101 m; the plan prints no number. The export's
  own statements: **dihedral 0, an assumption** (the centre brace W-1 is flat); incidence 0.0 deg; the plan gives its
  control throws in inches ("AILERONS 3/8 in UP & DOWN, ELEVATOR 1/2 in UP & DOWN, RUDDER 1 in LEFT & RIGHT"), which the
  export converted with atan(throw / largest control chord) because the plan does not say where the throw is
  measured (an assumption): aileron +-14.3 deg, elevator +-11.6 deg, rudder +-15.7 deg; 3 deg right thrust and 0 deg
  down thrust ("3 deg" at the spinner in the top view), a 2-1/2 in spinner, no engine named; the wing's Kulfan fit has
  an rms of 0.39 mm (sharp taper behind the maximum thickness at 34 % of the chord). The plan gives no weight, so the
  fleet's 2.95 kg is an estimate (mass cell above).

- CLOUD_NINER (RCM plan 10/91, plugins#15; `a9e24e0`, fifth source line): a conventional model, span 1798.3 mm, main wing of
  334.5 mm root chord (58.3 dm2), a flaperon device `ail` (the 15-character AVL name limit), elevator, rudder, a spinner and a
  canopy as bodies of their own. The mark is a **range**: "OPTIMUM BALANCE POINT" (first flight) 104.4 mm and "REAR BALANCE
  LIMIT" (aft limit) 115.1 mm behind the root leading edge; the document's `xyz_ref` x 0.385546 m is the first, the second is
  not in the document. The plan's **optional split flap** ("AREA FOR OPTIONAL SPLIT FLAP ON BOTTOM", sheet 2; "60 deg
  action") is **not exported as a device**: the kernel allows flaperons XOR ailerons + flaps, so the document carries the
  flaperon only and the section at the flap's outer edge stays as geometry. The export's own statements (plugins#15,
  2026-12-25): deflections from the plan text, flaperon "PROVIDE 15 deg UP AILERON (MIN) 15 deg DOWN AILERON 15 deg AILERON
  DROOP" exported as +30 deg down / -15 deg up (15 deg droop plus 15 deg aileron; 15 deg up is a minimum), elevator 20 deg
  up/down, rudder 30 deg each way; **washout -0.6 deg at rib G and -1.5 deg at the tip is an assumption** (read from the
  rib drawings against the jig blocks; the plan says only "CONSIDERABLE TWIST OR WASHOUT IN THE TIP"), +-0.3 deg;
  dihedral 2.19 deg per side outboard of rib C (the plan prints "1 inch", = 2.14 deg); incidence 0.83 deg (side-view
  chord); engine on the plan K&B .65 Sportster, Master Airscrew 12-6, 2-1/4 in spinner, 1 deg right and 2 deg down
  thrust. The plan gives no weight, so the fleet's 2.95 kg is an estimate (mass cell above). **Open question to the
  team:** the percentages they give (31.4 % and 34.6 % of the root chord) do not equal the distances over the root
  chord (31.2 % and 34.4 %).

The kernel validates all seven documents without an error (`validate_aircraft`); the notice is
`fuselage_axis_straightened` (all; `spinner_merged_into_body` for STING_RAY).

### What the plans themselves state (gh-1565)

The digitising team read, for every plan model, what its plan says about the flying weight, the
centre-of-gravity mark and the mission (szymansk/da3Dalus-plugins#51, comments of 2026-12-25, and #15 for
ME_163B and RCM_FLYING_WING). The facts are typed data in `aero_kernel/reference_fleet.py`, checked by
`test_plan_facts.py`; quotes are verbatim in the plan's language, the file and place are the team's
reading and have not been re-read from the plans here. They are the data basis of the evaluation per
mission (#1565); no mass and no golden changed.

- **`PLAN_MASS_SOURCES`** (35 rows, the plan batch and the seven comparison models) is the one table of
  mass sources of the plan models; `ESTIMATED_MASS_SOURCE` is derived from it. Kinds: `plan` (a flying
  weight is stated: ALBATROS_4, DARDO, ESTRELA, EXTRA_300_EP, FORCE_5, FORCE_FOUR, MINI_FUNTANA, SNOOPY,
  WRISTOCRAT, LITTLE_PLANK_III, STING_RAY), `plan_dry_estimate` (GEE_BEE_R3: "Estimated weight dry: 26 - 28
  pounds"), `plan_without_rc` (SUPER_TRIDENT: 0.85 kg without R/C equipment, no flying weight, so the fleet's
  1.05 kg is an assumption), `series_template` (the five warbirds and MILES_MAGISTER state 360 g, FW190_A8
  350 g; the team assesses it as stock text of the plan series, their assessment, not a fact of the plans),
  `estimate` (no weight in the plan, a stated estimating rule), `published_dry` (no weight in the plan, but the
  article it belongs to states the dry weight, quoted with its URL: ME_163B, "7 lbs dry less take-off dolly"; not an
  estimate and not a plan weight) and `unverified_db` (no weight in the plan and
  no rule on record: F3A_COMPETICION, ULTRA_MINI_STICK). The fleet's `mass_kg` lies inside every stated
  weight (0.5 % rounding tolerance); the mass column above quotes the plan where it states one.
- **`PLAN_MISSIONS`** (35 rows): the plan's words about its type or mission with their place, the team's
  assessment where the plan says nothing, and a `mission_class` where the words of one of two tiers give it
  unambiguously or (gh-1620) where a reasoned assessment after research does. `MissionClass` takes the missions of
  the selection graph's bands (`_reversa_sdd/calculations/auswahl/BAENDER.md`) and, without a band, `RACER`,
  `LAUNCH_GLIDER` and `FPV`. `PARK` is now `SLOW_FLYER` (value `slow_flyer`; maintainer 2026-12-27: "Park ist slow
  flyer"; no alias for the old value). `FLYING_WING` stays in the enum for the selection bands but is assigned to no
  plan model: a flying wing is a layout, not a mission (decided 2026-12-27; removing it from the mission classes is
  step 2 of gh-1620).
  **Two tiers of wording, kept apart (2026-12-25):** the plan's own words (`plan_text`, `location`) and **published
  wording** from outside the plan (`published_text`, `published_source` with URL, publication and the reading note:
  the magazine article, the kit maker, the designer's page, a plan archive's description). `class_basis` says which
  tier a class rests on: `plan`, or `published` (only where the plan is silent). The validator is strict: a class
  needs wording of one tier and names it. The third basis is `assessed` (gh-1620): the maintainer's rule of
  2026-12-27 is "Ihr dürft Einschätzungen zu Missionen von Plan Modellen machen. Diese aber begründen und eine
  Recherche vorher durchführen". A class on this basis needs a non-empty `reasoning` (English, one to three
  sentences from the evidence to the class) and at least one `sources` entry (URL or plan file, and what was read
  there); `nearest_competition_class` is a free-text hint (step 2 types it and adds the competition classes with
  their rules). The team's own `assessment` field is not that basis. Evidence read on 2026-12-27 by fetching the
  original pages (DAeC class pages for F3J, F3F and F3A; Outerzone pages 7972 and 5725). All published entries come from
  two web-research reports of 2026-12-25 (Outerzone plan pages, one maker's manual); every page was **read through a
  summarising fetch tool, the wording not checked against a scan**. Classes on published wording: CLOUD_NINER (SPORT,
  ".60 - .65 powered sport flier with old-timer appeal"), ME_163B (SCALE, "Scale IC R/C Military Fighter"),
  LITTLE_PLANK_III (SLOPE, "Radio control slope soarer, for electric power"; the page's span 60 in = 1524 mm is the
  document's, its 812 sq in = 52.4 dm2 against the document's 51.7 dm2, 1.3 % less) and WRISTOCRAT (GLIDER_TRAINER, the
  maker's manual "recommends the Wristocrat as a first R/C aircraft"). Published wording **without** a class, with the
  reason in the row's note: STING_RAY ("sport aerobatic": two missions, no combined band), EXTRA_300_EP
  ("scale aerobatic": the same; the research rated an aerobatic class low-medium, so none was entered), SPECTRE (a
  glow-powered glider: BAENDER's Elektrosegler is electric), SPIRIT_100 (names no mission; the research's thermal
  proposal rested on two manual quotes that the manual page does not contain, and the review on the Outerzone page
  says "slope soaring, and thermal soaring"). KASTAWAY and FORCE_FOUR carry published wording that confirms the plan's
  (basis stays `plan`). Open question: RCM_FLYING_WING's published page gives the plan as RCMplans 1258, the export
  says 1259 (its wing loading of about 13 oz per sq ft supports the mass estimate, mass cell above).
  **Assessed classes (gh-1620, `class_basis` `assessed`):**

  | model | class | hint | what was read |
  |---|---|---|---|
  | SNOOPY | THERMAL | F3J | Outerzone 7972: "designed for duration and precision events", "work marginal lift", "competitive in contests"; DAeC F3J page (10-minute window, point landing, winch or hand tow) |
  | WINDFREAK | THERMAL | F3J | Outerzone 5725: duration goal, tow launch to an Olympic II's altitude, glide ratio; no support for the recorded "slope plank" |
  | DARDO | SLOPE | F3F | plan "F3F-ACROBATICO"; DAeC F3F page ("10 x 100 m", slope) |
  | F3A_COMPETICION | AEROBATIC | F3A | file name; DAeC F3A page (jury programme, 2 m, 5.5 kg) |
  | MILES_MAGISTER, P39, GEE_BEE_R3 | SCALE | - | the plan itself: a real aircraft, no other use evidenced (maintainer: use before prototype) |
  | A6M2_ZERO, BF109_E, D520_DEWOITINE, FW190_A8, P36_HAWK | SCALE | - | the plan series itself (A6m_Plans.pdf and the like) |

  Researched and not entered (note in the row): FORCE_5, SUPER_TRIDENT, MINI_FUNTANA, STING_RAY (below medium),
  BARRACUDA, ALBATROS_4, MAGNUM_60, ULTRA_MINI_STICK (low, no web source), SPECTRE (no class fits), SPIRIT_100 and
  EXTRA_300_EP (see above). Evaluation examples and the per-mission fleet statistics now include the assessed models.
  Not entered: the Outerzone hits "Sprite" and "Voodoo" (different aircraft of the same name) and every model
  for which nothing was found.
- **`PlanCgMark`** gained: `model_specific` (false for A6M2_ZERO, BF109_E, D520_DEWOITINE, FW190_A8 and
  P36_HAWK: the identical 30.0 mm symbol at the identical sheet position on all five plans, the team's
  measurement, their assessment: template stock) with `second_sheet_behind_root_nose_mm` (the marks of
  the second sheets), `range_labels` (VOODOO's "Dead safe C.G." / "Max aft C.G. position"), `named_marks`
  (DARDO's "MIN." 130.8 mm and "MAX." 143.8 mm behind the root-rib nose, with the reference and its offset
  of 5.70 mm behind the document's root nose stated in the fields `measured_from` and `reference_offset_mm`;
  FORCE_FOUR's 36 % mark for 5 to 10 mph with 5 deg elevator down, in per cent only; MINI_FUNTANA's
  "3.44 Balance Point for 3D", 87.4 mm, flagged `applies_to_exported_geometry=False`, never converted:
  see below). No `x_m` and no range changed. The field `disputed_alternative_behind_root_nose_mm` is gone
  (ALBATROS_4's 110.4 mm was an earlier mis-reading, withdrawn by the team).
- **Answers of the team of 2026-12-25 10:54 UTC (szymansk/da3Dalus-plugins#51).** DARDO: MIN./MAX. are
  130.8 / 143.8 mm behind the nose of the root rib (re-measured at 400 dpi; the earlier evaluation said
  131.0 / 144.1); the exported 143.22 mm is the same mid point measured from the wing nose extended to the
  fuselage centre line (root rib at s = 35.4 mm, nose swept 5.70 mm there: 137.52 + 5.70 = 143.22); `xyz_ref`
  is right, only the team's assumption text had not named the reference. The test (`test_plan_facts.py`)
  shows mid(130.8, 143.8) + 5.70 = 143.0 mm against the mark's 143.2 within 0.3 mm, the accuracy of a plan
  reading (the team's two readings differ by 0.2 and 0.3 mm). Two residuals are recorded as questions to
  the team, not resolved: the arithmetic mid point of 130.8 and 143.8 is 137.3 mm, not 137.5 (0.2 mm), and
  the document's own leading edge is swept 5.43 mm to its second section (y = 35.4 mm), not 5.70 mm
  (0.27 mm). ALBATROS_4: one mark; re-measured 126.8 mm behind the root nose (35.4 % of 358.2 mm); the
  export's 128.2 mm is 1.4 mm more because its wing nose sits at 423.7 instead of 425.1 mm; `xyz_ref`
  (551.86 mm) is right and `x_m` is unchanged. MINI_FUNTANA: the "for 3D" mark applies to the "Extreme 3D
  Wing & Tube Location", another wing position, and is not valid for the exported one (the lever arm to
  the tail, and with it the neutral point, change; reasoning of the team, not of the plan); it is
  recorded only so that nobody evaluates it.

### The validation aircraft (#1388, #1392)

AVISTAR_ELITE is the Great Planes Avistar Elite of the UAVDB project, one of the two aircraft of the
fleet with published measurements (see `avistar_elite/MEASUREMENTS.md`). It exists neither in the app DB
nor as a plan: its source is the generator
`scripts/canon_checks/reference_fleet/avistar_elite/build_document.py`, which names the origin of
every number, and `test_a_validation_copy_is_what_its_generator_builds` checks that the copy is what
the generator builds.

| | AVISTAR_ELITE |
|---|---|
| copy | `avistar_elite/avistar_elite.airplane.json` |
| SHA-256 of the copy as canonical JSON | `14bbbf2fef893b850f31fc67041ea76df3b5a898c34f6acf8fc014b5ad118593` |
| mass | 3.70 kg, gross weight of [P] Table 1 (3.07 kg empty + 0.63 kg battery) |
| reference point | `xyz_ref` (0.4644, 0, 0) m: the manual's balance point, see the assumptions |

Sources: **[P]** Dantsker, Caccamo, Vahora, Mancuso, "Flight & Ground Testing Data Set for an
Unmanned Aircraft: Great Planes Avistar Elite", AIAA 2020-0780
(https://cs-people.bu.edu/rmancuso/files/papers/UAVDB_Avistar_AIAAScitech20.pdf); **[M]** Great
Planes, Avistar Elite instruction manual GPMA1005
(http://manuals.hobbico.com/gpm/gpma1005-manual.pdf).

Published and taken as is:

- Wing, horizontal and vertical stabiliser: leading-edge position, span station, chord, offset and
  dihedral of [P] Table 4, measured on a 3D scan (x towards the tail, y towards the right wing, z
  up, the same axes as the format); the incidence of the wing and of the horizontal stabiliser. The
  fin's "y span pos" is the height above its root.
- Wing airfoil AVISTAR ([P]: verified against the UIUC Airfoil Database; the file is that
  database's `avistar.dat`).
- Control-surface chords from [M] p. 29: each throw is given as a length at the trailing edge,
  measured at the widest part of the surface, and an angle, so chord = throw / sin(angle): aileron
  50 mm, elevator 41 mm, rudder 58 mm. The stops are the manual's high rates (17, 16 and 22 deg).

Assumptions, because no source publishes the value:

| value | assumed | why it matters |
|---|---|---|
| aileron span | from 400 mm to 770 mm of the 793.75 mm half span | the roll rate |
| control-surface chord along the span | the chord at the widest part ([M]) over the whole span | roll rate, control power |
| fin incidence | 0 deg; [P] Table 4 prints 2.36 deg in the fin's row, the stabiliser's value, taken as a copying slip | side force at zero sideslip |
| flaps | not modelled: every published test flew with 0 deg ([P] section V); span and throw are unpublished | none for the published tests |
| tail airfoils | NACA 0006 for both stabilisers ([P] Figure 8 only plots the thin symmetric sections, which vary from root to tip) | tail lift slope and drag, weakly |
| fuselage | twelve sections read off [P] Figures 4 and 5 (about +-5 mm), superellipse exponent 4 | drag, the body's share of the neutral point |
| centre of gravity | the manual's balance point, 84 mm behind the leading edge ([M]), at z = 0 of the scan; [P] does not publish the tested aircraft's and no source gives a height | the measured static margin |
| landing gear, propeller, spinner | not modelled | drag |

The wing area of the document is 37.6 dm2 (2 x 793.75 mm x 237.1 mm, the scan). [P] Table 1 gives
an aspect ratio of 6.62, which with its 1.59 m span means 38.2 dm2, close to the scan (6.70); the
43.3 dm2 that [P] Table 1 and [M] state fit neither. The scan is used.

ULTRA_STICK_120 is the Hangar 9 Ultra Stick 120, the kit NASA Langley flew as FASER and tested in a
wind tunnel "with the same aircraft used for flight testing" ([F]), and the University of Minnesota
flies as a research aircraft (see
`ultra_stick_120/MEASUREMENTS.md`). Its source is the generator
`scripts/canon_checks/reference_fleet/ultra_stick_120/build_document.py`.

| | ULTRA_STICK_120 |
|---|---|
| copy | `ultra_stick_120/ultra_stick_120.airplane.json` |
| SHA-256 of the copy as canonical JSON | `e4847237485baaddcabd9303040c3630243db5bab893513dddde68d11656afe4` |
| mass | 8.95 kg (19.72 lbf, [F] Table 2) |
| reference point | `xyz_ref` (0.3020, 0, 0.0714) m: [F] Table 2, a quarter of the 1.42 ft chord behind the leading edge, 0.165 of it above the bottom of the fuselage |
| origin | x from the kit firewall aft, z from the flat bottom of the fuselage up |

Sources: **[A]** Jim Feldmann, "Ultra Stick LW - A Modified Hangar 9 Ultra Stick", RCM February
2002, pp. 100-114 (the table of dimensions on p. 101; the conversion to a low wing leaves wing,
stabiliser and elevator "just as they come"); **[L]** RCM plan no. 1307 of that article (Outerzone
oz13447, https://outerzone.co.uk/plan_details.asp?ID=13447), a side view at full size, measured on
the bitmap at 72 points per inch and checked on the plan's own scale bar; **[F]** Owens, Cox,
Morelli, "Development of a Low-Cost Sub-Scale Aircraft for Flight Research: The FASER Project", NASA
NTRS 20060022541 (2006), Tables 1 and 2. Plan and article are not copied into the repository.

Published, or measured on the plan:

- [A]: wing span 76 in, wing area 1214 in2, symmetrical section; stabiliser span 28-3/4 in, chord with elevator 11-1/4 in, area 302 in2, flat section.
- [L]: the outline of the kit fuselage (flat bottom, sloping top, 52.0 in from the firewall to the fin
  post; [F] gives 4.31 ft), the positions of wing and stabiliser, the outline of fin and rudder with
  the hinge line, the place where the aileron starts (14.2 in behind the leading edge) and the
  outline of the wing section: its half thickness was read every 0.2 in and a Kulfan airfoil with
  eight weights per side fitted to it (`fit_wing_section.py`; the fit lies within 0.03 in of the
  readings, 0.006 in root mean square; 15.95 % thick at 22 % of the chord). All incidences are zero ("0-0" on the plan, 0 deg in [F]).
- [F]: mass, centre of gravity, the greatest width of the fuselage (0.3958 ft), dihedral 0.7 deg.

An independent check: the University of Minnesota (Jaeger et al., AIAA 2026-4164, Table 2) gives for
its Ultra Stick 120 the leading edges of wing, stabiliser and fin 0.666 ft, 3.708 ft and 3.375 ft
behind the firewall and tail areas of 2.06 ft2 and 0.718 ft2. The plan gives 0.636 ft, 3.677 ft and
3.364 ft (the fin where its leading edge meets the top of the fuselage), and [A] 2.10 ft2 for the
stabiliser. The whole outline of fin and rudder on the plan measures 0.70 ft2; the part above the
top of the fuselage, which is what the document models, 0.56 ft2.

Assumptions:

| value | assumed | why it matters |
|---|---|---|
| wing planform | constant chord = area / span = 15.97 in. [A] says "slight taper" and an average chord of 16-3/4 in, which with 76 in is 1273 in2, not its own 1214 in2; [F] gives taper ratio 1, 8.28 ft2 and 6.29 ft (a mean of 15.8 in) and a mean geometric chord of 1.42 ft | area, aspect ratio, every coefficient |
| dihedral | 0.7 deg from [F]; [A] gives 1 in at each tip, which is 1.5 deg | dihedral effect |
| wing section behind the hinge line | the plan draws the section from the leading edge to the hinge line (14.2 in); the aileron is taken as a slab tapering in a straight line to a sharp trailing edge at the chord | camber and thickness of the last 11 % of the chord |
| aileron | from 19 in to 37 in of the 38 in half span; the kit has an inboard flap and an outboard aileron of unpublished spans | roll rate |
| flaps | not modelled | none at 0 deg |
| stabiliser planform | straight taper with an unswept trailing edge, tip chord 9.76 in from span, root chord and area | tail lift slope, weakly |
| elevator | a third of the root chord, constant | control power |
| tail sections | NACA 0006 for the flat plates (0.5 in thick on [L]) | tail lift slope and drag, weakly |
| fin | [L] shows the converted aircraft, whose fin was cut to stand on the stabiliser. On the kit it stands on the sloping top of the fuselage: the dashed "Original shape of fin" has a lower edge with the slope of that top. The document places the outline accordingly (1.31 in higher than drawn) and models it from the top of the fuselage up; the part of the rudder below, behind the end of the body, is not modelled | side force, weathercock stability |
| fuselage width | the greatest width of [F] from the firewall to the wing's hinge line, narrowing in a straight line to 1 in at the fin post; superellipse exponent 4 | drag, the body's share of the neutral point |
| deflection stops | none: [A] gives throws as lengths only | none |
| engine, landing gear, propeller | not modelled | drag |
| same kit | that NASA's and Minnesota's aircraft are the kit of [A] and [L]; the positions above agree within 0.4 in | everything |

With exponent 10 for the box-shaped body and its open front face the kernel's best-glide optimisation
returned NaN; exponent 4 is used and the cause is not investigated here.

Regime (ADR 0028), chord Reynolds number 3e4 to 1e6 at ISA sea level, Mach <= 0.3. The numbers
are AeroSandbox's `include_centerline_distance` values of the main wing (`FleetMember.asb_reference`):

| | span | S | MAC | wing loading | Re at 10 m/s (MAC) |
|---|---|---|---|---|---|
| BRYAN | 0.547 m | 7.0 dm2 | 0.133 m | 21 N/m2 | 0.9e5 |
| JAGUAR | 0.624 m | 6.5 dm2 | 0.105 m | 24 N/m2 | 0.7e5 |
| CHEKKER | 0.864 m | 13.6 dm2 | 0.161 m | 32 N/m2 | 1.1e5 |
| BELEMNITOS | 1.499 m | 20.0 dm2 | 0.140 m | 27 N/m2 | 1.0e5 |
| WIESEL | 0.915 m | 14.0 dm2 | 0.163 m | 44 N/m2 | 1.1e5 |
| RV-7 | 0.820 m | 15.0 dm2 | 0.183 m | 33 N/m2 | 1.3e5 |
| A6M2_ZERO | 0.747 m | 9.5 dm2 | 0.134 m | 37 N/m2 | 0.9e5 |
| AERONCA_CHAMP | 0.906 m | 12.9 dm2 | 0.146 m | 30 N/m2 | 1.0e5 |
| ALBATROS_4 | 4.065 m | 113.1 dm2 | 0.294 m | 43 N/m2 | 2.0e5 |
| BARRACUDA | 2.457 m | 40.2 dm2 | 0.164 m | 38 N/m2 | 1.1e5 |
| BF109_E | 0.749 m | 9.6 dm2 | 0.134 m | 37 N/m2 | 0.9e5 |
| D520_DEWOITINE | 0.747 m | 9.5 dm2 | 0.134 m | 37 N/m2 | 0.9e5 |
| DARDO | 1.928 m | 36.9 dm2 | 0.196 m | 36 N/m2 | 1.3e5 |
| ESTRELA | 1.018 m | 23.2 dm2 | 0.227 m | 72 N/m2 | 1.6e5 |
| EXTRA_300_EP | 1.041 m | 19.2 dm2 | 0.190 m | 38 N/m2 | 1.3e5 |
| F3A_COMPETICION | 1.949 m | 67.6 dm2 | 0.373 m | 68 N/m2 | 2.6e5 |
| FORCE_5 | 2.528 m | 57.2 dm2 | 0.230 m | 21 N/m2 | 1.6e5 |
| FORCE_FOUR | 1.553 m | 18.0 dm2 | 0.118 m | 37 N/m2 | 0.8e5 |
| FW190_A8 | 0.750 m | 9.6 dm2 | 0.134 m | 36 N/m2 | 0.9e5 |
| GEE_BEE_R3 | 2.640 m | 128.7 dm2 | 0.517 m | 91 N/m2 | 3.5e5 |
| KASTAWAY | 1.500 m | 24.4 dm2 | 0.167 m | 26 N/m2 | 1.1e5 |
| MILES_MAGISTER | 0.749 m | 8.2 dm2 | 0.112 m | 43 N/m2 | 0.8e5 |
| MINI_FUNTANA | 0.940 m | 21.0 dm2 | 0.228 m | 25 N/m2 | 1.6e5 |
| P36_HAWK | 0.764 m | 9.5 dm2 | 0.133 m | 37 N/m2 | 0.9e5 |
| P39 | 2.335 m | 100.6 dm2 | 0.459 m | 93 N/m2 | 3.1e5 |
| SNOOPY | 3.202 m | 59.7 dm2 | 0.191 m | 24 N/m2 | 1.3e5 |
| SONAS_40 | 1.417 m | 36.4 dm2 | 0.259 m | 57 N/m2 | 1.8e5 |
| SPIRIT_100 | 2.554 m | 61.5 dm2 | 0.245 m | 20 N/m2 | 1.7e5 |
| SPRITE | 0.991 m | 19.0 dm2 | 0.193 m | 52 N/m2 | 1.3e5 |
| SUPER_TRIDENT | 2.533 m | 42.2 dm2 | 0.168 m | 24 N/m2 | 1.1e5 |
| ULTRA_MINI_STICK | 0.831 m | 15.0 dm2 | 0.186 m | 23 N/m2 | 1.3e5 |
| VOODOO | 1.764 m | 54.1 dm2 | 0.321 m | 21 N/m2 | 2.2e5 |
| WINDFREAK | 2.493 m | 90.7 dm2 | 0.365 m | 28 N/m2 | 2.5e5 |
| WRISTOCRAT | 1.456 m | 21.3 dm2 | 0.148 m | 16 N/m2 | 1.0e5 |
| LITTLE_PLANK_III | 1.524 m | 51.7 dm2 | 0.339 m | 17 N/m2 | 2.3e5 |
| SPECTRE | 2.347 m | 65.8 dm2 | 0.289 m | 21 N/m2 | 2.0e5 |
| STING_RAY | 1.723 m | 49.1 dm2 | 0.294 m | 59 N/m2 | 2.0e5 |
| RCM_FLYING_WING | 1.109 m | 30.0 dm2 | 0.276 m | 39 N/m2 | 1.9e5 |
| ME_163B | 1.551 m | 47.9 dm2 | 0.328 m | 59 N/m2 | 2.2e5 |
| MAGNUM_60 | 1.785 m | 52.8 dm2 | 0.299 m | 55 N/m2 | 2.0e5 |
| CLOUD_NINER | 1.798 m | 58.3 dm2 | 0.326 m | 50 N/m2 | 2.2e5 |
| AVISTAR_ELITE | 1.588 m | 37.6 dm2 | 0.237 m | 96 N/m2 | 1.6e5 |
| ULTRA_STICK_120 | 1.931 m | 78.3 dm2 | 0.406 m | 112 N/m2 | 2.8e5 |

The first six are in the regime: a 0.5 to 1.5 m RC model at 5 to 20 m/s has a chord Reynolds number of
0.5e5 to 2.5e5 and a Mach number below 0.06. The RV-7 is an RC scale model (0.82 m span, MAC
0.183 m), not the 7.0 m aeroplane the name suggests. Its tail chords (rudder tip 0.080 m,
elevator tip 0.076 m) fall below the 7e4 bubble-sensitive line at 10 m/s, as BRYAN's do; the
kernel says so in its warnings.

The plan batch spans 0.75 to 4.1 m and 16 to 93 N/m2; its MAC Reynolds numbers at 10 m/s lie between
0.8e5 and 3.5e5 (GEE_BEE_R3, MAC 0.517 m), and stay below 1e6 up to about 28 m/s for the largest MAC.
At the C_L 1.4 stall estimate the horizontal tails of BF109_E, D520_DEWOITINE, FW190_A8 and
WRISTOCRAT fall below 3e4 (`test_regime_fleet.py`).

## Additions to the JSON (the only differences from the source)

`surface_type` (ARCHITECTURE 8.5, D9) on every wing, inserted after `name`. The role follows the
function, never the name, and is assigned by hand from the geometry; it is not computed. The
app-side migration is #1187.

| aircraft | wing (as named in the copy) -> `surface_type` | remarks |
|---|---|---|
| BRYAN, JAGUAR | `Tragflaeche` -> `main_wing`, `Hoehenleitwerk` -> `horizontal_tail`, `Seitenleitwerk` -> `vertical_tail` | conventional layout; the assignment is the team-lead's (2026-10-22) |
| CHEKKER | the same three names, the same types | conventional; one fin (`symmetric` false, 12 ribs up to z = 0.115 m) |
| BELEMNITOS | `Tragflaeche` -> `main_wing`, `V-Leitwerk` -> `v_tail` | **V-tail**: one mirrored surface, 37.6 deg from the horizontal; there is no horizontal or vertical tail |
| WIESEL | `main_wing` -> `main_wing`, `horizontal_tail` -> `horizontal_tail`, `vertical_tail` -> `vertical_tail` | conventional; the main wing's tip curls up 11 mm over its last 25 mm of span, which is a rounded tip, not a winglet |
| RV-7 | `main_wing` -> `main_wing`, `elevator` -> `horizontal_tail`, `rudder` -> `vertical_tail` | conventional; the DB names the surfaces after the moving part, so the name says "elevator" and "rudder" for the whole tail surface; each has two ribs |

No aircraft of the first six has a canard, twin fins or winglets; of the plan batch, WINDFREAK has
a winglet (see above).

`role` and `attached_to` (format 7.6, #1355) on BRYAN's body `Haube`, inserted after `name`:
`"role": "canopy"`, `"attached_to": "Rumpf"`. `Haube` is the canopy on `Rumpf` (its x range
0.134 to 0.238 m lies inside the fuselage's, its lower edge at the fuselage's top z = 0.027 m, its
half-width that of the fuselage). The marking is done by hand and explicitly, for slice 2 (the
canopy merge, canon rule `canopy-merge`): since then the solvers see one merged body instead of
the fuselage and the whole canopy, and BRYAN's goldens moved (before/after in the PR of #1355
slice 2). No other aircraft of the first six has a canopy body; every other body keeps the default
role `fuselage` without attachment. The plan batch's exports state their body roles themselves
(see above); nothing is marked by hand there.

BELEMNITOS' source carries a top-level `quelle` ("e-Hawk_Segler.airplane.json (aiHawk), umgewandelt
2026-10-13"), a provenance note for which the format has no field (the kernel rejects unknown
keys). The copy **omits** it; the test puts it back before it hashes.

RV-7's export gives the root rib of the main wing the bare designation `naca23013.5`, its other five
ribs the path `./components/airfoils/naca23013.5.dat`. The copy gives the root rib the same path
(the kernel resolves airfoil files by path); the test puts the designation back before it hashes.

## Airfoil files (byte-identical copies)

| file | SHA-256 |
|---|---|
| `bryan/bryan_profil.dat` | `75fc1827fb3059c6525464032b3a9c95f48c1205ef513750fd34532ebb69eb62` |
| `bryan/bryan_platte.dat` | `d221c31868aa05d295488b2286f66352406fe6b8649084bc98fb8737bd414595` |
| `jaguar/jaguar_test_da3dalus_export__tragflaeche_kulfan.dat` | `51eadb6d6121bd31cacfb08dead004223142b4f665eedc90e273953af4b92755` |
| `jaguar/jaguar_test_da3dalus_export__hoehenleitwerk_kulfan.dat` | `b902ac2c03d07c19921cbdaf522a4bd47aacf2c6d7f7c7365b8065856ba06003` |
| `jaguar/jaguar_test_da3dalus_export__seitenleitwerk_kulfan.dat` | `9a24aa95dc458b6c5a67965ad97a3797dc638ad06ec76250f8b4dbae651d8cb6` |
| `chekker/chekker_test_da3dalus_export__tragflaeche_kulfan.dat` | `67fd4dedb24e60450644ac2820fc6ac999b54802af4c253b5e27c9785d516e5b` |
| `chekker/chekker_test_da3dalus_export__hoehenleitwerk_kulfan.dat` | `7b3d6d3664542a344b0485c6ba3f54978dfdcf580acb5e50b56a17fe63da8b47` |
| `chekker/chekker_test_da3dalus_export__seitenleitwerk_kulfan.dat` | `a246dcdebed289a8acb57ac88afd05e48c0d3df6085c5cc8d866fb4ad09f41bd` |
| `belemnitos/mh32.dat` | `ad0928ce919261d66d0f58fa22bb450c5cb7f5f5710f8c5bd334005c5e48af4c` |
| `belemnitos/belemnitos_vlw_00.dat` | `55a9987860ab6f75de8c1c3c94f109eabf77d4a389cb8ba54a5e3258c63c0afb` |
| `belemnitos/belemnitos_vlw_01.dat` | `10c7e2d9c33fe6e8ef0dbafd3c9182886864b53e3f43a2cfd4c6165a1afdfec6` |
| `belemnitos/belemnitos_vlw_02.dat` | `ce30712593da820c9a1cbc3de18e92217325c4d92837289404753cbdf536659e` |
| `belemnitos/belemnitos_vlw_03.dat` | `1b1984d95564d7b828c96045c45e2dd86749d74b6df4dcd8fa02c53c12187dd3` |
| `belemnitos/belemnitos_vlw_04.dat` | `fe7f88c0651a1e4bf83e14719b53873b937cb4c07b32cfd2d9944892c3fe5c42` |
| `belemnitos/belemnitos_vlw_05.dat` | `15e69a3bd5289e786682db8fae5ecece396b43eac50b59dbba29604863d455c2` |
| `belemnitos/belemnitos_vlw_06.dat` | `5991bde121db4dd967c47580e74242b4a5b30a545ca07ee3b5844f541a185e8e` |
| `belemnitos/belemnitos_vlw_07.dat` | `c4fc111644816911b722c3ce0b1756311a0d16afa8e37f89f7e94f985614b84d` |
| `belemnitos/belemnitos_vlw_08.dat` | `32299353ef395127caf81fee23404854f110e872ec3e57e464b4b7e0fe79cb11` |
| `belemnitos/belemnitos_vlw_09.dat` | `93171808ee6f7171b6df2a60beb656095296ea1f2ae78ef3906e764164eed109` |
| `wiesel/wiesel_main_wing_kulfan.dat` | `3d9c5083d2b78957c9dbd9d1d062d5705106502fd0e4547238991e7ab7549f4a` |
| `wiesel/wiesel_horizontal_tail_kulfan.dat` | `433c17dc888ef530cccb0485ff2d691e23545c963f39cd99825f719c90cb2917` |
| `wiesel/wiesel_vertical_tail_kulfan.dat` | `43f596a38e6291726dee681c7b3b50e45faa2f60014f4e1fc1aed48778cebfcf` |
| `rv7/naca23013.5.dat` | `54262966a988b6e3839e035a860e7030fd41b8a4a1bb554ca0a1e93d98baa882` |
| `rv7/naca0015.dat` | `645e867c98ddbc808b315c0c0a672cf390aac23fe32112f83b560efb1b0e7bf9` |
| `rv7/n12.dat` | `82c981d6576fe7793e6657774b2d12ed36c14ec69237a9b72e99dbdbf9d8ddc0` |
| `a6m2_zero/a6m2_zero_main_wing_kulfan.dat` | `ef3def7c95da5cacac76714c3997e3e3c90ba4e1799057beb9386d2cd5228f3b` |
| `a6m2_zero/a6m2_zero_horizontal_tail_kulfan.dat` | `59f3e2994f5edcd758e606735aaf560af8bc867c8a316c15da69374b7e42ae8e` |
| `a6m2_zero/a6m2_zero_vertical_tail_kulfan.dat` | `52a2cf69950a36fe06879bc3d1f50c9450702994debb558bc24b9788bb4e399e` |
| `aeronca_champ/aeronca_champ_main_wing_kulfan.dat` | `a04ad110eb8205f034f273a05e1049c552bd4a7e56d25c48cddcb14e7860697e` |
| `aeronca_champ/aeronca_champ_horizontal_tail_kulfan.dat` | `c5e1bd2672b27fee18476eda3dc905e0f302021e46aae18967a0dbaa48314f72` |
| `aeronca_champ/aeronca_champ_vertical_tail_kulfan.dat` | `ecddd48808e3027a34fd63aa5777bae6c7aa9e1806a90e55fcd6391513decbda` |
| `albatros_4/sd7037.dat` | `53e771d17f09887ae3857a33a3d4103b63d8b51e3a11aa37b9b0341727e71bc7` |
| `albatros_4/albatros_4_v_tail_kulfan.dat` | `f2d83d6cb4907b688acafd5d1e9e7f569f49697effb18e0f64e395d6da1cad01` |
| `barracuda/barracuda_main_wing_kulfan.dat` | `99daaf9a65e34c4aa416de90a42cd73e00a32ad367cc661f1f4f9467f8234b25` |
| `barracuda/barracuda_v_tail_kulfan.dat` | `56737465686a728ac459688eaa652ee80f3d8807c516ac2ad42abb0804052aa1` |
| `bf109_e/bf109_e_main_wing_kulfan.dat` | `5f4b6d902b4495b6ed1d5afa1cfbcec1d23d66d9269d657f709acf4dd78549a3` |
| `bf109_e/bf109_e_horizontal_tail_kulfan.dat` | `d2ea328bc26738140d555155807f52d8cc25ce3f0093858f8f1e3b08d439bb7e` |
| `bf109_e/bf109_e_vertical_tail_kulfan.dat` | `2edb28ddf0cb1894cf1879937f175957a63d9084c71a4983709aed3294149abe` |
| `d520_dewoitine/d520_dewoitine_main_wing_kulfan.dat` | `48645ca42c612c0fd153c2d4aa02fd9d188b3b1b886ba48fee3adf9de246b85f` |
| `d520_dewoitine/d520_dewoitine_horizontal_tail_kulfan.dat` | `235e3dce2f7e70458886081e3ec7f4f1a85e7360b04317149d890ace502ad08f` |
| `d520_dewoitine/d520_dewoitine_vertical_tail_kulfan.dat` | `0a659002364927c8b720db9bc2d5038677391bef620a6d401307b63742d65c24` |
| `dardo/naca2410.dat` | `7d9de585d4be2b3e353fc09b3390e867db38cfd14ffb473e585b2dfa391f7c42` |
| `dardo/naca0006.dat` | `c514f892464c72a59eb5122fde0ab1b4f6477c36477f683abca62710b50ab915` |
| `dardo/dardo_vertical_tail_kulfan.dat` | `f7b5444985f1257584f3e6300b01dcbba270ef367b62229299b7183c169f6f4c` |
| `estrela/estrela_main_wing_kulfan.dat` | `354876e2c46083b09268fcd837a1d429dd40d91ecaec3a62515970c4fff4a125` |
| `estrela/estrela_horizontal_tail_kulfan.dat` | `6c2eb133fb1255cc00eff99c179888d564b8e282a469bc48e3aba541cda7a86a` |
| `estrela/estrela_vertical_tail_kulfan.dat` | `7a34c2eb2f6bf9a47f438009f2da843110ae2f155f390cc9589fe700243139ac` |
| `extra_300_ep/extra_300_ep_main_wing_kulfan.dat` | `e804e18d15bcb6251727d74799edc05b872e4ecb4a8a1d7b6eee9ffbdecfdcae` |
| `extra_300_ep/extra_300_ep_horizontal_tail_kulfan.dat` | `a2d03425322374516e901410ee7ff833eea3f399cd93c6dc399bdaba85435fba` |
| `extra_300_ep/extra_300_ep_vertical_tail_kulfan.dat` | `88031b4d388269ea9a114a58a268c99d2995334f961a95fe35fb840a00455c4f` |
| `f3a_competicion/f3a_competicion_main_wing_kulfan.dat` | `5d0b76bef647c172e730a089c3eb35f3a4d2675ffb114910cffe142224feece7` |
| `f3a_competicion/f3a_competicion_horizontal_tail_kulfan.dat` | `11560244f92b1b77ede210d9030c17a8ee29f957408595973678f63d83e3a8cf` |
| `f3a_competicion/f3a_competicion_vertical_tail_kulfan.dat` | `4cfcbbd58657e5c6d3215c3aa51bb8d650326221b7f72db03698ed4b5dc458fe` |
| `force_5/force_5_main_wing_kulfan.dat` | `9c4641c18aae7022ef8e3b3958d84b6732184825564cb43456f12bae8f9a3729` |
| `force_5/force_5_horizontal_tail_kulfan.dat` | `8619716d5b5d5a977c149754d3d871785fde48180ba4dc8b3fc58365e99310e6` |
| `force_5/force_5_vertical_tail_kulfan.dat` | `16f9d8279f1d519f6c604cb4182108d2ec081d274a983cc067d1dfb19ca6670c` |
| `force_four/force_four_main_wing_kulfan.dat` | `fea8bc0d0afd08faf247b28dcacd57f4d808b30cf3d18a1337fae44c4bfb1bbd` |
| `force_four/force_four_horizontal_tail_kulfan.dat` | `0cb52bf19c7e8989bd7ed7d75ee9b6028ce47bccff0830a4d702027c69373bcb` |
| `force_four/bryan_platte.dat` | `209c4d06a9752e9d1d2d9c8eef03caee3cb645f183c32cf447a5d8cd14142a65` |
| `fw190_a8/fw190_a8_main_wing_kulfan.dat` | `80a570b28d44422200b18855c77033a3a0d018091f6fc217ec24dceb0a96cb18` |
| `fw190_a8/fw190_a8_horizontal_tail_kulfan.dat` | `1a684258caeac32caa56ef8c27fdff231349ab958f52ce8e5a9abbd8bc719476` |
| `fw190_a8/fw190_a8_vertical_tail_kulfan.dat` | `6dbe0ff203b1b540e4b70dadff1b95f020eba3017a3193b4ea6c59e51a81f6e6` |
| `gee_bee_r3/gee_bee_r3_main_wing_kulfan.dat` | `0d2f7ce1c0e1a9dab5db71ed6440061c2d2ce5a2eafde642b9b01267caa8da74` |
| `gee_bee_r3/gee_bee_r3_horizontal_tail_kulfan.dat` | `547def8bcc18fb3e1f80eff92efd25f47d0d21ac61c0a5a435c0b2a843cb4409` |
| `gee_bee_r3/gee_bee_r3_vertical_tail_kulfan.dat` | `52b984b883089760a823ffac2c37a26665ecf9af86d3d4066a6d11f7ea92038b` |
| `kastaway/kastaway_main_wing_kulfan.dat` | `016c8743003ea2fefce2f831b4071de53d79b576588f956928b2c21093549ccc` |
| `kastaway/kastaway_horizontal_tail_kulfan.dat` | `3f99d4fc4b51534f008928bf7c75e5b78ecf03947f71053379251adb2f536b00` |
| `kastaway/kastaway_vertical_tail_kulfan.dat` | `a9acf1c0c67c6605a312eaa90313972cf45eb2a1b1089afc1c28ce65edf7063e` |
| `miles_magister/miles_magister_main_wing_kulfan.dat` | `bbe7f91f9e0b6929ff7d27a2cd5f24c615e9d77bfc7087a9753a3642f34f4eef` |
| `miles_magister/bryan_platte.dat` | `209c4d06a9752e9d1d2d9c8eef03caee3cb645f183c32cf447a5d8cd14142a65` |
| `miles_magister/miles_magister_vertical_tail_kulfan.dat` | `f19a080a6a946da400db3bfc088c6f913e033d071af071fd71b15aa517788d67` |
| `mini_funtana/mini_funtana_main_wing_kulfan.dat` | `c62a9b84780ec1aff2dcb9c82df36af87aa5075207ee7f37d17ad7c9707e871a` |
| `mini_funtana/mini_funtana_horizontal_tail_kulfan.dat` | `c23a38823b551ac620ae10375974daec2f504cdf61963fe4be563c03c495f51f` |
| `mini_funtana/bryan_platte.dat` | `209c4d06a9752e9d1d2d9c8eef03caee3cb645f183c32cf447a5d8cd14142a65` |
| `p36_hawk/p36_hawk_main_wing_kulfan.dat` | `9dff6c273fddb0adb104ec7954c3a2a3f993549e7ca731ded8dfa48d52fce483` |
| `p36_hawk/p36_hawk_horizontal_tail_kulfan.dat` | `3a90eab9ecfcd36c13c6c7945c284eda9c36557480fcfa292595e7ce16765867` |
| `p36_hawk/bryan_platte.dat` | `209c4d06a9752e9d1d2d9c8eef03caee3cb645f183c32cf447a5d8cd14142a65` |
| `p39/p39_main_wing_kulfan.dat` | `a607da7ce2b6c2f45c2ca4a5b33e22626302a75dc2f3d1b2afb9f30bf9ec0e5a` |
| `p39/naca0210.dat` | `435e48a13579417261955e312f233b25b94c0dd7a0f51bb2ecc36e294ec8c56b` |
| `snoopy/snoopy_main_wing_kulfan.dat` | `55d83bcc143f19334c8cd57eee403d2c818f5caf149ee0dd499ebf6d6f5e1cb9` |
| `snoopy/naca0008.dat` | `25045bbf2748e89088d3dd3d4fed50821ef943122780acc0a880e6dc676cb460` |
| `snoopy/snoopy_vertical_tail_kulfan.dat` | `0d230f5b0e6a376b521452708398557ed700d4348266c964582e50bfc444b9f7` |
| `sonas_40/sonas_40_main_wing_kulfan.dat` | `2efc1531d2b22658bc55f9c394459ff81b6fe96358ed9551ec6b3fe1f50cfe2d` |
| `sonas_40/sonas_40_horizontal_tail_kulfan.dat` | `1c5b71c917763b81a078746f9328cc6cbb61c79f93140e9ffbf397eb9c8b065c` |
| `sonas_40/sonas_40_vertical_tail_kulfan.dat` | `4c824abf832f736bd9d53108f3739f95ab60674eeb291af16a0395f750a15142` |
| `spirit_100/spirit_100_main_wing_kulfan.dat` | `39a88d985a692acfe9b84cce5470ed8521bb737e6ecaee7fe5c4185f6c4301aa` |
| `spirit_100/spirit_100_horizontal_tail_kulfan.dat` | `d134507b09ef64c97a38cbdfd682c4c27c82673cf55c173e546e17525ad3d045` |
| `spirit_100/spirit_100_vertical_tail_kulfan.dat` | `6ac6d51b39a9842f37471f55e98f15337944af2c21216602a655bc8c95d999bc` |
| `sprite/sprite_main_wing_kulfan.dat` | `e0767394202405d782f3848f6b590a40db0d719fd831ec11ca376e7fc4b5305c` |
| `sprite/sprite_horizontal_tail_kulfan.dat` | `3b2fd6af37c100a79f0ca985fef53779a928d2b98353ee03ae29291aed32d39e` |
| `sprite/sprite_vertical_tail_kulfan.dat` | `f222fe14f364432adcd10a9178ad62ce0267c5ad85d945d69c175df6d6c759a3` |
| `super_trident/super_trident_main_wing_kulfan.dat` | `a545907391d544c56d71980b30a953b2e0f307d0baeab1b148defdb2fdd4093e` |
| `super_trident/super_trident_horizontal_tail_kulfan.dat` | `9e980a193e51791966d02e04e48e3ffe7b5ca66414b43e186ea7099a99aac98d` |
| `super_trident/super_trident_vertical_tail_kulfan.dat` | `91dcd89a35b7742486f28c08cbabb18c397ebeed6dd698c732f71e148637c4c9` |
| `ultra_mini_stick/e168_15.dat` | `48f7e73386ab23a1e6b0e939e1dd02db5109851452dbe54e9270ce460031ba26` |
| `ultra_mini_stick/ultra_mini_stick_horizontal_tail_kulfan.dat` | `31ba99893f126a27c0db01d9fc53b14df1c20c5f87785618df09cd78fcf8d63b` |
| `ultra_mini_stick/ultra_mini_stick_vertical_tail_kulfan.dat` | `b3c696002c0058d9808fe5b73b53d9beb2ef2557dbb619549ba8ca1fdae06a05` |
| `voodoo/voodoo_main_wing_kulfan.dat` | `5d8eb98e2d854f630e7eb2c1f1fa4aa63b8da42d53aae311c1c63ca28be00e9b` |
| `voodoo/voodoo_vertical_tail_kulfan.dat` | `05a7348f12f0793b6aa9bb5292c80aeb4192f4111d6df7ddcfdf0504d334ec14` |
| `windfreak/windfreak_main_wing_kulfan.dat` | `62915d86a07f05ee990e52e0aa7ae6e853a80b41789a3c2114cd8da51b72ce7f` |
| `windfreak/windfreak_vertical_tail_kulfan.dat` | `201c0c7336bb29f14ae46cdd39041f9b5722d21a6dd04792d122ee7dc89718ac` |
| `windfreak/windfreak_tip_plate_kulfan.dat` | `94a0e79400b95365a6bfc4ffb6278e48931916d3a136e4526c7613e987a09275` |
| `wristocrat/wristocrat_main_wing_kulfan.dat` | `17668189add6b04dcb08b9689f6005b6d7bcf2a153b1393b8c0c8cf5f2901081` |
| `wristocrat/wristocrat_horizontal_tail_kulfan.dat` | `7e1ed736e3cb914e6af2079157a3b1202260d47e600c570a3652a378b44a88d2` |
| `wristocrat/wristocrat_vertical_tail_kulfan.dat` | `285c7673e2e8e19fad721c09abb99a26ae47ac2f9388c23bdc72ad56cca9993f` |
| `little_plank_iii/eh1590.dat` | `90c72858c4a7ebec64c49a44e2c38305c093b38b90f9cb73c65f9303be51769a` |
| `little_plank_iii/little_plank_iii_vertical_tail_kulfan.dat` | `454638f94fd8825a1d5648b32b8109f6fed43c15f2b26b41757e90c580008a3e` |
| `spectre/spectre_main_wing_kulfan.dat` | `ecf83b499759387e0dbcbdf88053c8b18a548d78c1b0d64c37d7379a0a7a8c5f` |
| `spectre/spectre_tip_fin_kulfan.dat` | `9a903f938978a5166415582b90719599afe217bba504448ec100b6270fd7de10` |
| `spectre/spectre_reflex_CC.dat` | `83c2b33be6455ab2b6cbaaef49af96785209fe50247db25ca726a012d12f416b` |
| `sting_ray/sting_ray_horizontal_tail_kulfan.dat` | `8dde5f08826df6c2cee81fb1bdf2c0d24b4872c9cd8e0da29e12a5ab7cd0ce73` |
| `sting_ray/sting_ray_main_wing_kulfan.dat` | `3d6586d5c54fbe8d10714c7189f1a390fd36f21bf806b05e1245923843e1f461` |
| `sting_ray/sting_ray_vertical_tail_kulfan.dat` | `873b257887ce5dfd7cd586c5b8325013065c29ea22c5346b93457ee59c871851` |
| `rcm_flying_wing/rcm_flying_wing_main_wing_kulfan.dat` | `be64ca0c8523956e2cf9161bce69d75f3836eaad907b222364d29033ad2fc51b` |
| `rcm_flying_wing/rcm_flying_wing_twin_fin_kulfan.dat` | `e9a2ac14f2bb4dec53631e589eb3878a26bd41833c9b2a8a0a067e3a8380610a` |
| `rcm_flying_wing/rcm_flying_wing_ventral_fin_kulfan.dat` | `6b116b180141eb3f3dfd18045de991686193e21eb42a8adc7b92ae81e2bd2116` |
| `me_163b/me_163b_main_wing_kulfan.dat` | `d3e365f909039649e6246463aef3017f35d8afea419429c7c6fac992e5125c7e` |
| `me_163b/me_163b_fin_kulfan.dat` | `2e7db468b4fa4ea8a2ad98d5d69fa045d25e8bf10ecac1803447242756c691a8` |
| `magnum_60/magnum_60_main_wing_kulfan.dat` | `475de1ca7309f1a003c8614fb15839b6e1b551346427b6ed4368ca7e96047c95` |
| `magnum_60/magnum_60_horizontal_tail_kulfan.dat` | `d6d97159cdc6d5b6b77821e946c62de8920583b595e191c111e8e9d4a223e2b8` |
| `magnum_60/magnum_60_vertical_tail_kulfan.dat` | `8e7c24d3ee6622eec856fb6d3c0842802d15fb056f3620ebd0ad8ad838a27854` |
| `cloud_niner/cloud_niner_main_wing_kulfan.dat` | `7277962ce6cefcbb13eeb28904642ab432be63bd881cd8e2500160d973f78a04` |
| `cloud_niner/cloud_niner_horizontal_tail_kulfan.dat` | `80cb4183660f29c353b8bdfcf164a03e69ab72ed7c4d284a6d9d14098dc339d7` |
| `cloud_niner/cloud_niner_fin_kulfan.dat` | `1be080b912f28f2df328870da8cb495c8d84b33256d32364153fff5ee3c92139` |
| `avistar_elite/avistar.dat` | `b71d63826ada136382d26bb4df7954cefce0b2f49ca5910c16c13d6ddb48dce5` |
| `avistar_elite/naca0006.dat` | `b4393d8fc137a5915778896ba5111c7672afd12c84058d62361f79e4a645cd4d` |
| `ultra_stick_120/ultra_stick_120_main_wing_kulfan.dat` | `37a644fc0248bcddcb4ee4ad0fec76c2837c6fca6ddcd10e7edc926fbee26c47` |
| `ultra_stick_120/naca0006.dat` | `b4393d8fc137a5915778896ba5111c7672afd12c84058d62361f79e4a645cd4d` |

BRYAN's sources are under `scripts/canon_checks/reference_fleet/bryan/`; JAGUAR's under
`~/Downloads/da3dalus-import/modelle/jaguar/profile/` (the same files the source JSON names under
`./components/airfoils/`).
CHEKKER's and BELEMNITOS' sources are under `~/Downloads/da3dalus-import/modelle/chekker/profile/`
and `~/Downloads/da3dalus-import/belemnitos/profile/` (BELEMNITOS' `mh32.dat` differs from
`components/airfoils/mh32.dat` in its name line, so the source's file is the copy; the other
`belemnitos_vlw_*.dat` and the CHEKKER files equal those in `components/airfoils/`). WIESEL's
and RV-7's come from `components/airfoils/` of the main checkout (the `wiesel_*_kulfan.dat` files are
untracked there), which is where the DB's airfoil paths point. The plan batch's (and the comparison models') are the export's `components/airfoils/` of commit `5effb44` (the plugin's
`*_kulfan.dat` files, `e168_15.dat`, `eh1590.dat`, `bryan_platte.dat`, `naca0006.dat`, `naca0008.dat`, `naca0210.dat`,
`naca2410.dat` and `sd7037.dat`); nine of them replace the former copies of the repository's tracked files and differ
from them only in the name line and the number format (every coordinate is equal). AVISTAR_ELITE's
`avistar.dat` is https://m-selig.ae.illinois.edu/ads/coord/avistar.dat (UIUC Airfoil Database,
fetched 2026-11-14) and its `naca0006.dat` is `components/airfoils/naca0006.dat`. ULTRA_STICK_120's
`ultra_stick_120_main_wing_kulfan.dat` is written by
`scripts/canon_checks/reference_fleet/ultra_stick_120/fit_wing_section.py` (not a copy: a Kulfan fit
to the section drawn on the plan) and its `naca0006.dat` is `components/airfoils/naca0006.dat`.

## Results recorded for the fleet (regression, not validated)

The goldens in the `test_*_fleet.py` files pin what this build computes (NeuralFoil xlarge, AVL
3.40). Where a formula does not compute for an aircraft, the structured error is the recorded
expected result:

| aircraft | recorded outcome |
|---|---|
| BRYAN, JAGUAR | every formula computes (values in the test files) |
| BELEMNITOS | stall, glide, sink, stall-break and roll-rate compute (the roll in the AeroBuildup world only: AVL's `p'b/2V` is beyond its range, as for BRYAN and JAGUAR). The neutral point computes since #1208 (the V-tail is the horizontal tail with `S_h,eff = sum S_i cos^2(nu_i)` and the true panel aspect ratio; regression values in the test files); the AVL neutral-point mesh is declared not converged (`avl_mesh_not_converged`, 1.27 % MAC against the 0.5 % tolerance). It has ailerons, so the turn sideslip and the rudder roll authority are `not_applicable`. The mass equals the source's, so no `conflicting_mass` is declared |
| RV-7 | clean stall, glide, sink, stall-break and the neutral point compute. The DB gives its flaps no deflection; the flap deflections are the maintainer's guess (take-off 15 deg, landing 30 deg, "guessed, maintainer 2026-10-26"), passed as caller parameters (`FLAP_DEFLECTIONS_DEG` in `reference_fleet.py`). Since #1212 the configured flaps reach AeroBuildup and AVL: `stall-speed-takeoff/-landing` (7.368 / 6.808 m/s, against 6.600 clean; AeroBuildup's flap shifts the lift curve but not C_L,max, so the flapped first peak is lower than the clean one) and the speeds from them are regression values, the roll rate on approach (landing configuration) is the AVL world's value with the AeroBuildup world declared `not_converged` (its flapped curve peaks at C_L 0.651 below the 0.681 the weight needs at V_app). Its export carries no mass, so there is no source mass to conflict with the 0.500 kg |
| CHEKKER | 37 of the 48 fuselage sections of `Rumpf` have `n_lower != n`; the kernel takes each as the equivalent symmetric section of equal cross-section area (#1307) and declares it per section (`fuselage_section_equivalent`). Stall, glide, sink, stall-break, the neutral point and the tail arms compute (regression values in the test files). The AVL neutral-point mesh is declared not converged (`avl_mesh_not_converged`, 0.55 % MAC against the 0.5 % tolerance). The roll rate is `not_applicable` (no aileron) |
| WIESEL | 46 of the 61 fuselage sections of `fuselage` have `n_lower != n`; as CHEKKER, with the same quantities computed and the AVL mesh converged. The inverted stall `inverted-max-lift-coefficient` is `not_converged` (the sweep has no trough, as for BRYAN). The roll rate is computed in the AeroBuildup world only (AVL's `p'b/2V` = 0.258 is beyond its range); NeuralFoil's lowest analysis confidence at the deflected strips is 0.028 (Re of the main wing from 170 to 1.1e5) |
| plan batch (28, #1372) | one compute per aircraft in `test_plan_batch_fleet.py` (stall, glide, sink, neutral point, design CG, roll rate on approach and the lateral chain of `test_mvp_chain_fleet.py`, at SM_target 0.10 and an aileron deflection of 20 deg); the golden is the value, or `not_applicable`, or the error with its causes. Every aircraft gives V_S, V_md, (L/D)max and V_mp except AERONCA_CHAMP, whose stall is `not_converged` (the optimum lies on the alpha bound, 5 deg), so its approach quantities are `upstream_failed`. VOODOO and WINDFREAK (flying wings) have the tailless neutral point (worlds textbook, AeroBuildup and AVL, ADR 0031, #1206; until #1206 `unsupported_layout`), and the design CG and the lateral chain compute in those three worlds. VOODOO's wing devices are `elevon` in the current export (`elevator` until gh-1448): an elevon is a roll device, so VOODOO has a roll rate (AeroBuildup world) and its turn sideslip and rudder roll authority are `not_applicable`, as for every aircraft with a roll device. The goldens were re-recorded on 2026-12-24 for the documents of gh-1448 (a member with a moved cell whole); no other status changed. ALBATROS_4, GEE_BEE_R3, P39 and SPIRIT_100 have flaps without a deflection, so the approach (landing configuration) is `upstream_failed` (`airplane-landing` `missing_input`). MINI_FUNTANA's AVL lateral runs give no derivatives and come back `internal` (bug #1373). The aircraft without an aileron have no roll rate (`not_applicable`); five declare the AVL neutral-point mesh as not converged (BARRACUDA, DARDO, FORCE_FOUR, SNOOPY, SPIRIT_100) |

**Re-recording of 2026-12-25 (gh-1448, plugin commits `37ce7fd`, `9d80058`, `d84b84f`).** Re-recorded whole, one member at a
time: SONAS_40, F3A_COMPETICION, EXTRA_300_EP, GEE_BEE_R3, MINI_FUNTANA (profile side), LITTLE_PLANK_III and SPECTRE
(re-export) and the new RCM_FLYING_WING and ME_163B; no other golden moved. SPECTRE's mass moved from 1.40 to 1.41 kg with
its area (21.5 g/dm2 x 65.5 dm2). SPECTRE's `weathercock-stability` is positive now (its tip fins are in the document) and
its flap device is gone, so its approach chain computes. RCM_FLYING_WING is recorded as delivered: the neutral reflex of
-3.4 deg (plan text "set elevons with 1/8 in up at neutral", plugins#15) is a caller parameter and **not applied** in the
goldens. Its twin fin and ventral fin are two surfaces typed `vertical_tail`; the vertical-tail arm needs exactly one, so
its vertical-tail volume and spiral parameters are `upstream_failed` (`unsupported_layout`, a twin tail is "not covered
yet" in the kernel). The AVL world computes for RCM_FLYING_WING and ME_163B (the elevon mixer names did not make AVL fail).
The old/new tables are in the PR of gh-1448.

**Recording of 2026-12-25 (gh-1448, plugin commit `9040e51`).** MAGNUM_60 is recorded whole through the real kernel (the
same run as the other members: SM_target 0.10, aileron deflection 20 deg, sea level, 2.95 kg). Every quantity of the chain
computes except `turn-sideslip`, `turn-sideslip-gain` and the two `rudder-roll-authority` quantities (`not_applicable`:
the model has an aileron, a roll device). The roll rate on approach (AeroBuildup world only) carries the kernel's
`avl_roll_rate_beyond_range` warning; the stall speed, C_L,max and the approach cells carry `reynolds_outside_band_at_device`.

**Recording of 2026-12-25 (gh-1448, plugin commit `a9e24e0`).** CLOUD_NINER is recorded whole through the real kernel
(the same run: SM_target 0.10, aileron deflection 20 deg, sea level, 2.95 kg). The roll rate on approach and the four
`-app` lateral cells are `upstream_failed` (cause `airplane-landing`, `missing_input`): the flaperon is a flap device, the
landing configuration needs a flap deflection and the batch gives none (as for the four flapped plan models); the
`turn-sideslip` and `rudder-roll-authority` quantities are `not_applicable`. Every other quantity computes in all worlds.

ME_163B's mass was changed from 1.03 to 2.90 kg the same day, after the plan's engine (.40 to .60 glow, sheet 2) was read (mass cell above); its golden row was re-recorded whole: stall, minimum-drag and minimum-sink speed, roll rate, the lateral cells, the AeroBuildup and AVL neutral points and the design CG moved, the textbook neutral point did not.

**Re-recording of 2026-12-25 (gh-1448), ME_163B's mass from the published article.** The mass changed from 2.90 to
3.18 kg (7 lb dry, the article's own figure, mass cell above; the new mass kind `published_dry`, which is not an
estimate). The golden row was re-recorded whole. Moved: stall speed 9.833 -> 10.273 m/s, minimum-drag speed
15.449 -> 16.293 m/s, minimum-sink speed 12.232 -> 12.799 m/s, C_L,max 1.0025 -> 1.0072, (L/D)max 14.91 -> 15.02,
roll rate on approach (AeroBuildup) 256.6 -> 267.9 deg/s, the AeroBuildup neutral point 0.45481 -> 0.45369 m, the AVL
neutral point 0.421966 -> 0.422032 m, the design CG in those two worlds, the vertical-tail volume in the AeroBuildup and
AVL worlds, and every lateral cell. Unchanged: the textbook neutral point and design CG (0.4288194 m, 0.3959718 m).

**Re-recording of 2026-12-25 (gh-1559, ADR 0032): the tailless neutral point has two worlds.** AeroBuildup is no
neutral-point world any more, for any layout (its `x_np` moved with `xyz_ref` and with the mass). The rows of the six
tailless members (VOODOO, WINDFREAK, LITTLE_PLANK_III, SPECTRE, RCM_FLYING_WING, ME_163B) in `GOLDEN` of
`test_plan_batch_fleet.py` and `GOLDEN_TAILLESS_NP` of `test_neutral_point_fleet.py` were re-recorded whole by running
the kernel: every interval cell lost its AeroBuildup entry and keeps textbook and AVL, which came out equal to the
recorded values (relative difference below 1e-9); no scalar cell moved. The LITTLE_PLANK_III exception of
`test_plan_comparison_fleet.py` (the AeroBuildup world ahead of the plan's mark) went with the world. The old/new
tables are in the PR of gh-1559.

**Re-recording of 2026-12-26 (gh-1448, plugin commit `3bd7bcc`).** SPECTRE was re-recorded whole (24 of 29 cells
moved, no status changed). Its frozen reference changed with the twist of the outer sections: span 2.333431 -> 2.347317 m,
S 0.655290 -> 0.658374 m2, MAC 0.289214 -> 0.288961 m; its mass rule (21.5 g/dm2 x S) gives 1.42 kg instead of
1.41 kg. Moved goldens (old -> new): stall speed 5.710 -> 6.051 m/s; C_L,max 1.0566 -> 0.9432; minimum-drag speed
8.981 -> 9.127 m/s; (L/D)max 21.369 -> 20.040; minimum-sink speed 6.529 -> 7.224 m/s; neutral point (textbook, AVL)
0.64718 / 0.64479 -> 0.64826 / 0.64674 m; design CG 0.61826 / 0.61587 -> 0.61936 / 0.61785 m; roll rate on approach
(AeroBuildup, AVL) 14.82 / 9.84 -> 16.82 / 10.78 deg/s; vertical-tail volume 0.02427 / 0.02439 -> 0.02395 / 0.02403;
spiral parameter md 5.26 / 5.29 -> 5.38 / 5.40, mp 2.78 / 2.80 -> 3.37 / 3.38; dihedral effect md -0.2599 -> -0.2397,
app -0.2935 -> -0.2642, mp -0.3244 -> -0.2819; weathercock stability md 0.0634 / 0.0638 -> 0.0610 / 0.0613, app
0.0660 / 0.0665 -> 0.0629 / 0.0632, mp 0.0711 / 0.0715 -> 0.0653 / 0.0655; roll due to yaw rate mp 0.2662 / 0.2668 ->
0.1709 / 0.1712; spiral criterion md 0.00023 / 0.00021 -> 0.00249 / 0.00249, app -0.00104 / -0.00107 -> 0.00119 /
0.00119, mp -0.00272 / -0.00276 -> 0.00010 / 0.00009; spiral doubling time md -107.7 / -116.8 -> -9.6 / -9.6 s, app
24.5 / 24.0 -> -20.3 / -20.4 s, mp 10.2 / 10.1 -> -247.8 / -273.3 s (the spiral criterion and the doubling time change sign in
the md, app and mp cells because the criterion is near zero). Static margin at the plan mark (x = 0.582787 m, textbook / AVL): (0.64718 - 0.582787) / 0.289214 = 22.3 % /
21.4 % MAC before, (0.64826 - 0.582787) / 0.288961 = 22.7 % / 22.1 % MAC now. The kernel records no pitching moment at a
given angle of attack and no trim quantity for the plan mark. **BARRACUDA and ALBATROS_4: no golden moved** (every cell
of both rows has the same status and equals the recorded value to solver noise, relative difference below 1e-8); the role
`ruddervator` makes the quantity `hinge-moment` (not in the batch) list a `rudder` entry per V-tail surface next to
`elevator_up` / `elevator_down`: BARRACUDA at 15 m/s, rudder 5 deg: -0.00174 and +0.00369 N m (right, left); ALBATROS_4
-0.00390 and +0.01488 N m; the elevator entries are equal to the old ones to the last digit. The AVL runs accepted the new
control names (every AVL world of both rows computes).

**Re-recording of 2026-12-24 (gh-1448).** The 28 plan documents became the digitising team's current exports (see
the plan batch above), and every golden that held a value of them moved with them: `GOLDEN` of
`test_plan_batch_fleet.py` (all 28 members, each re-recorded whole), `GOLDEN_TAILLESS_NP` of
`test_neutral_point_fleet.py` (the AeroBuildup world of VOODOO and WINDFREAK moved by 0.48 mm because the
documents now carry `xyz_ref`, the plan's CG mark; set back to (0, 0, 0) the old value returns), and STING_RAY's
frozen `asb_reference` (its stub section is gone). The second re-recording (the hinge positions unclipped,
commit `dc83662`) is described at the plan batch above. `test_spinner_merge_real.py` builds its "whole" Bf 109 from
the fleet's own spinner now. VOODOO is the one aircraft whose statuses changed: its wing devices are `elevon`.
The old/new tables are in the PR of gh-1448.

The static-margin goldens of the aircraft that compute use the design CG of the canon
(`cg-for-target-margin`: x_cg = x_NP - SM_target c_MAC with SM_target = 0.10, the canon's start
value) taken from the kernel, per neutral-point world; never a hand-chosen position. Where one CG
is needed, it is that of the AVL world. It moves the static margin, never the neutral point.

### Elevator trim against the simulation (gh-1619, 2026-12-27)

A comparison of two calculations, **not a validation**: neither side is a measurement, and nothing here
is a golden value. The kernel side is `elevator-deflection-trim-cruise-measured` (canon `elevator-trim`,
AVL world: inviscid, linear in the deflection, thrust neglected, no stall, **no fuselage in the run**),
computed through `compute()` with `cruise-speed-target` set to the simulation's speed, `aircraft-mass`
and `centre-of-gravity-measured` set to its mass and CG, and the altitude 179.75 m, which is the ISA
density 1.204 kg/m³ the simulation used. The simulation side is the trim angle of the Simulations-Agent
(szymansk/da3Dalus_simulation#2, comment of 2026-12-27 08:03 UTC; its pitching moments from the comment
of 12:15 UTC). Degrees, trailing edge down positive. No model failed and no
`trim_lift_coefficient_above_maximum` notice was declared; every row carries `fuselage_not_modelled`.
(At the slow speeds of the three tailless models the simulation finds no solution; those states are not
in the table.)

| model | mass kg | x_cg m | V m/s | kernel, no body | simulation | reading |
|---|---|---|---|---|---|---|
| ME_163B | 3.18 | 0.3887 | 14.75 | −8.09 | −15.4 | kernel about half. C_m with the control at rest: kernel −0.0410 without body (+0.0053 with AVL's body), simulation −0.052 (its core) and −0.053 (an inviscid AeroSandbox vortex lattice) |
| RCM_FLYING_WING | 1.20 | 0.2803 | 11.44 | −0.94 | −8.3 | 7° apart. C_m at rest: kernel −0.0062 without body (+0.0018 with), simulation −0.030 (core) and −0.017 (vortex lattice): AVL puts the neutral point 1.8 % MAC behind this CG |
| LITTLE_PLANK_III | 0.92 | 0.3312 | 7.63 | −0.01 | −4.9 | 5° apart; kernel C_m at rest −0.0001 (balanced at the plan's mark) |
| BARRACUDA | 1.54 | 0.3102 | 11.20 / 8.21 | −0.27 / −3.63 | −1.0 / −4.7 | kernel 0.7–1.1° less nose-up; change with speed −3.4° against −3.7° |
| ALBATROS_4 | 5.00 | 0.5519 | 12.03 / 8.82 | −1.02 / −4.82 | −1.9 / −5.8 | kernel 0.9–1.0° less nose-up; change with speed −3.8° against −3.9° |
| SNOOPY | 1.47 | 0.3957 | 8.99 / 6.59 | +4.83 / +3.02 | +3.5 / +1.3 | both nose-down (stabilator), kernel 1.3–1.7° more; change with speed −1.8° against −2.2° |
| ULTRA_STICK_120 | 8.95 | 0.3020 | 19.34 / 14.19 | −3.35 / −6.81 | −4.5 / −10.2 | kernel 1.2° and 3.4° less nose-up; change with speed −3.5° against −5.7° |

**Why the run has no body** (maintainer decision 2026-12-27, gh-1619). The first comparison ran with the
fuselages as AVL bodies and gave ME_163B +0.85°, RCM_FLYING_WING +0.26° and LITTLE_PLANK_III +0.23°.
Measured on ME_163B at this state: AVL's body raises C_L,α by 32 % (4.18 → 5.51 /rad) and moves the
neutral point 8.3 % MAC forward (0.4251 → 0.3978 m), so C_m at rest goes from −0.041 to +0.005. The design
CG is placed by a neutral point computed without the fuselage, so the trim is computed the same way; the
body-free C_m0 (+0.0131) is that of the simulation agent's vortex lattice (+0.013).

What the numbers say, no more: on ME_163B the kernel's moment at rest is 0.011 smaller in magnitude
than the simulation's, and the simulation's angle over its own moment (0.052 / 15.4° = 0.0034 per degree)
is a smaller control effect at equal lift than the kernel's (0.041 / 8.09° = 0.0051 per degree). On
RCM_FLYING_WING most of the gap is the moment at rest, that is the position of the neutral point. On the
tailed models the kernel's smaller magnitudes and flatter trend are in the direction its notices declare
(inviscid control effectiveness, thrust not in the balance); how much each explains is not shown by this
comparison. The differences are stated, not tuned away.

Mesh sensitivity of the kernel side, measured once on the same eleven states without body (declared mesh
against both counts doubled, no refinement run per call): up to 0.28° on ALBATROS_4, 0.10° on ME_163B, at
most 0.04° on the other five.

Open: the lateral-derivative and the hinge-moment runs still carry the fuselages as AVL bodies; the AVL
body model gets its own ticket.
