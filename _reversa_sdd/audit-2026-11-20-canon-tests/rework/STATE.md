# Überarbeitung der Befunde — Logbuch

Dieses Blatt ist die einzige Quelle für den Stand der Überarbeitung. Es wird nach jedem abgeschlossenen
Teilschritt fortgeschrieben, eingecheckt und nach `github` geschoben (Zweig
`docs/canon-test-audit-2026-11-20`, PR #1433).

- **Basis:** `main` = 72c4b5c6 (unverändert seit dem Review)
- **Begonnen:** 2026-11-21
- **Umfang:** voll (alle 179 Befunde)

## Wiedereinstieg

1. Diese Datei lesen. Der erste Schritt, der nicht `fertig` ist, ist der Einstiegspunkt.
2. Das Review ist seit 2026-11-22 auf `main` (PR #1433). Das Buch zu Schritt 6 läuft auf dem Zweig
   `docs/canon-test-review-step6` in `.worktrees/canon-test-audit`.
3. Die eingefrorenen Kopien sind nach Abschluss gelöscht. Werden sie wieder gebraucht:
   je Einheit `git archive 72c4b5c6 | tar -x -C <Ordner>`, dann `git init`, `git add -A`, ein Commit.
4. Schritt 2 ist je Arbeitspaket wiederaufnehmbar: der Prüfer schreibt `verify/<WP>.json` nach jedem
   Befund. Ein Paket ist fertig, wenn jede ID aus `input/<WP>.json` in `verify/<WP>.json` steht. Für ein
   unfertiges Paket denselben Auftrag erneut vergeben (`VERIFY_BRIEF.md`); der Prüfer setzt fort.
5. Schritt 3 ist je Mutation wiederaufnehmbar: `aero/queue.json` ist die Liste, `aero/results.jsonl`
   bekommt eine Zeile je erledigtem Eintrag; das Skript überspringt Erledigtes.

## Orte

| Was | Wo |
|---|---|
| Auftrag der Prüfer | `rework/VERIFY_BRIEF.md` |
| Eingabe je Paket | `rework/input/<WP>.json` |
| Ergebnis je Paket | `rework/verify/<WP>.json` |
| Mutationen als Patch | `rework/patches/<WP>/<Befund>.patch` |
| Produktionsfehler | `rework/defects/` |
| Handwerte der hohen Befunde | `rework/handvalues.json` |
| Aero-Gegenprobe | `rework/aero/` |
| Eingefrorene Kopien | `/private/tmp/claude-501/-Users-szymanski-Projects-da3Dalus-cad-modelling-service/f61e5dfe-bbac-4dc3-a375-00d069aa35d6/scratchpad/rework/copies/<Einheit>` |

## Schritte

| # | Schritt | Stand | Ergebnis |
|---|---|---|---|
| 0 | Vorbereitung: Arbeitskopie, 14 Kopien, Eingaben, Auftrag | fertig | 2026-11-21 |
| 1 | Fünf Produktionsfehler nachstellen, Bug-Tickets | fertig | alle 5 nachgestellt; 3 Tickets, 2 an den Maintainer (siehe unten) |
| 2 | Unabhängige Prüfung je Paket (12 Prüfer) | fertig | 179 geprüft: 73 bestätigt (Mutation), 97 gelesen bestätigt, 4 widerlegt, 5 Fehlerspur |
| 2b | Handwerte der 21 hohen Befunde nachrechnen | fertig | 13 richtig, 1 falsch (P6b-F01), 2 unvollständig (P6b-F03, P6b-F05), 1 Formel fraglich (P7b-F03), 4 ohne Zahl; `handvalues.json` |
| 3 | Aero-Gegenprobe der überlebenden Mutationen | fertig | 19 Mutationen gegen 32 Aero-Tests (alle unverändert grün): 17 gefangen, 2 überleben (P6a-F09, P6b-F03); `aero/results.jsonl`, `aero/baseline.jsonl` |
| 4 | Zusammenführen: Duplikate, Schweregrade, niedrige Befunde filtern | fertig | `python3 rework/build.py`: 134 zu bearbeiten (21 hoch, 59 mittel, 54 niedrig), 29 gestrichen, 4 widerlegt, 7 warten, 5 Produktionsfehler; keine Duplikate über Paketgrenzen; `rework/summary.json` |
| 5 | Ablage erneuern: `findings.json`, Briefe, Schreiben, Dashboard | fertig | `findings.json`, `wp/*.md`, README-Nachtrag; Dashboard https://claude.ai/artifact/M7Q9tmDTkgPCQyG3ub1BM9 aktualisiert (Datenquelle `findings` auf Version 2, Seite mit Reiter „Nachprüfung“). Die Seite ist nur per Skript gegen die Daten geprüft, nicht im Browser gesehen |
| 6 | Abarbeiten der Arbeitspakete | läuft | Abschnitt „Schritt 6“ unten |

## Schritt 1 — Produktionsfehler

| Befund | Nachgestellt | Ticket |
|---|---|---|
| P8-F08 | ja | #1434 (gilt app-weit, nicht nur für `/canon/compute`) |
| P3-F04 | ja, nur mit Test-Stub | #1447 (latent, über die API nicht erreichbar; Vorbedingung `stall_speed_usable` wird ergänzt) |
| P1-F11 | ja | #1435 |
| P7a-F05 | ja | kein Ticket: keine geschriebene Anforderung nennt `taxonomy.yaml`; vom Maintainer am 2026-11-21 gestrichen |
| P7b-F08 | ja | #1436 |

Skripte und Ausgaben: `defects/<Befund>.py`, `defects/<Befund>.txt`, Zusammenfassung `defects/result.json`.

**Nebenbefund, Ticket #1437 (priority:critical, Iron Law 6):** Der nächtliche CI-Lauf `test` ist seit mindestens 2026-11-11 jeden Tag rot. Auf 72c4b5c6 (Lauf 44721669112) endet er nach 3000 s bei 22 % mit Exit 124; davor 20 fehlgeschlagene Aero-Tests ohne Traceback. Zwei davon lokal auf derselben Basis gegengeprüft: beide grün (255 s). Ursache der CI-Fehler ungeklärt. Folge für Schritt 3: die Aero-Stufe ist in CI nicht grün belegt; die Gegenprobe misst deshalb je Test zuerst die unveränderte Basis.

## Schritt 2 — Prüfung je Paket

| Paket | Befunde | Stand | bestätigt | gelesen bestätigt | widerlegt | äquivalent | nicht geprüft | Fehlerspur |
|---|---|---|---|---|---|---|---|---|
| WP-P1 | 16 | fertig | 7 | 8 | 0 | 0 | 0 | 1 |
| WP-P2 | 17 | fertig | 4 | 13 | 0 | 0 | 0 | 0 |
| WP-P3 | 18 | fertig | 12 | 5 | 0 | 0 | 0 | 1 |
| WP-P4a | 13 | fertig | 6 | 6 | 1 | 0 | 0 | 0 |
| WP-P4b | 5 | fertig | 0 | 5 | 0 | 0 | 0 | 0 |
| WP-P5 | 19 | fertig | 5 | 12 | 2 | 0 | 0 | 0 |
| WP-P6a | 20 | fertig | 10 | 9 | 1 | 0 | 0 | 0 |
| WP-P6b | 16 | fertig | 8 | 8 | 0 | 0 | 0 | 0 |
| WP-P7a | 18 | fertig | 9 | 8 | 0 | 0 | 0 | 1 |
| WP-P7b | 19 | fertig | 9 | 9 | 0 | 0 | 0 | 1 |
| WP-P8a | 11 | fertig | 1 | 10 | 0 | 0 | 0 | 0 |
| WP-P8b | 7 | fertig | 2 | 4 | 0 | 0 | 0 | 1 |

## Entscheidungen des Maintainers

| Befund | Stand |
|---|---|
| P5-F08 | **entschieden 2026-11-21:** Flaperons sind die Mischung aus Klappe und Querruder; Flaperons zusammen mit Klappen und Querrudern sind sinnlos. Regel wird gebaut: Ticket #1439 |
| P4-F07 | war bereits entschieden (D9 vom 2026-10-17, ARCHITECTURE §8.5): Ticket #1441 |
| P4-F08 | **entschieden 2026-11-21:** die Spezifikation gilt, die `INFO`-Zeile „optional input absent“ wird gebaut: Ticket #1442 |
| P7a-F04 | **entschieden 2026-11-21:** nur die kleine Fassung von Stufe 4 (Bericht nennt geänderte Eingaben, Ausgaben, Einheiten): Task-Ticket #1443 |
| P6b-F11 | **entschieden 2026-11-21:** Zeilenzahl gegen die Kopfzeile der AVL-Ausgabe prüfen, sonst Fehler „did not complete“: Ticket #1444 |
| P5-F06 | keine Entscheidung nötig: Code fehlt nur in der Liste der Regel `positive-lengths`, Ticket #1445; der Befund bleibt offen und wird mit der Korrektur getestet |
| P8-F13 | **entschieden 2026-11-21:** einmal messen, dann löschen. Gemessen 2026-11-22: 2,8 % (Kommentar in #1142); App-Test entfernt mit PR #1446 (offen, nicht gemergt); der Kernel-seitige Schlusstest bleibt als Befund offen |
| P7b-F03 | keine Entscheidung nötig: Textfehler bei exklusiver Grenze, Ticket #1440; der Befund bleibt offen und wird mit der Korrektur getestet (erwartet „> 5“) |
| P7a-F05 | **entschieden 2026-11-21:** bleibt, wie es ist (`taxonomy.yaml` speist Tag-Prüfungen und Navigator, nicht die Rechnung); Befund gestrichen, kein Ticket |
| P3-F04 | **entschieden 2026-11-21:** Vorbedingung `stall_speed_usable` wird ergänzt: Ticket #1447 |

## Schritt 6 — Abarbeiten (Freigabe des Maintainers 2026-11-22: „ja umsetzen“)

Epic #1448. Je Paket ein Ticket, ein Worktree `.worktrees/gh-<N>`, ein Zweig `test/gh-<N>-<slug>`, ein Subagent
(Vorlage README Abschnitt 7). Nach dem Bericht: Diff lesen, **gelöschte `def test_`-Namen gegen den Brief prüfen**, schnelle Stufe selbst laufen lassen, PR öffnen, nach
grüner CI mergen. Stände: `offen` → `läuft` (Subagent gestartet) → `Bericht` (Zweig gepusht) → `PR #N` → `gemergt`.

| Welle | Paket | Ticket | Zweig | Stand |
|---:|---|---|---|---|
| 1 | WP-P4a | #1449 | test/gh-1449-p4a-cache-engine-rules | **gemergt** PR #1461 (9d58ac1d: 7 Tests, 7 von 7 Mutationen; nachgeprüft: Dateien grün, P4-F03 getötet) |
| 1 | WP-P7b | #1450 | test/gh-1450-p7b-evaluation | **gemergt** PR #1462 (8a36220e: 30 Testfälle, 9 von 9 Mutationen; nachgeprüft: Dateien grün, P7b-F01 getötet) |
| 1 | WP-P6a | #1451 | test/gh-1451-p6a-opti-fakes | **gemergt** PR #1466 (6f72a133: 23 Fälle, 11 von 11 Mutationen; nachgeprüft). Rest: Aero-Hälften von P6a-F09 und F10 |
| 1 | WP-P6b | #1452 | test/gh-1452-p6b-avl | **gemergt** PR #1465 (4fa7515a: 14 Fälle, 9 von 9 Mutationen; nachgeprüft). Rest: P6b-F12 |
| 1 | WP-P3 | #1453 | test/gh-1453-p3-powertrain-performance | **gemergt** PR #1463 (ac2f5bd5: 16 Tests, 12 von 12 Mutationen; nachgeprüft). Rest: P3-F16 (Aero), P1-F09 zum Teil (Frage an den Produktivcode) |
| 2 | WP-P1 | #1454 | test/gh-1454-p1-closed-form-preconditions | **gemergt** PR #1464 (588ae063: 12 Tests + 40 Fälle, 8 von 8 Mutationen; nachgeprüft). Rest: P1-F15 in test_tail_arms.py, P1-F13 Aero-Teil |
| 2 | WP-P2 | #1455 | test/gh-1455-p2-aero-stability | **gemergt** PR #1468 (36fcf1d5 + 3b810783: 19 Tests, 5 von 5 Mutationen; nach Rückgabe wiederhergestellt, Namen je Datei geprüft: nur die fünf vorgeschriebenen Umbenennungen fehlen) |
| 2 | WP-P5 | #1456 | test/gh-1456-p5-validation-geometry | **gemergt** PR #1470 (e68bdce6: 24 Tests, 5 von 5 Mutationen; nachgeprüft). Rest: P5-F06 mit #1445 |
| 2 | WP-P7a | #1457 | test/gh-1457-p7a-importer | **gemergt** PR #1467 (bb4e5411: 27 Fälle, 9 von 9 Mutationen; nachgeprüft). Rest: P7a-F17 in test_importer_abscissa.py |
| 3 | WP-P8a | #1458 | test/gh-1458-p8a-reference-fleet | **gemergt** PR #1472 (24e5ab66: 250 schnelle Tests, 1 von 1 Mutation; nachgeprüft). Rest: P8-F06, P8-F03 (Recorder), P8-F18 Teil 1 |
| 3 | WP-P8b | #1459 | test/gh-1459-p8b-app-layer | **gemergt** PR #1471 (070b0bf1: 3 neue + 3 verschärfte Tests, 4 von 4 Mutationen; nachgeprüft). Rest: P8-F13 (Aero) |
| 3 | WP-P4b | #1460 | test/gh-1460-p4b-test-isolation | **gemergt** PR #1469 (049468e4: 5 Tests robust, gemeinsamer Lauf 2 rot → grün, nachgeprüft). Rest: P4-F17 |

Ein Paket im Stand `läuft` ohne laufenden Subagent (nach einem Neustart): Zweig und Worktree prüfen
(`git -C .worktrees/gh-<N> log --oneline -3`, `status`); liegt kein Commit vor, Subagent neu starten.

Zusätze zu den Briefen, die im Dispatch stehen müssen: P7b-F03 nur die obere Bandgrenze prüfen (untere exklusive
Grenze gehört zu #1440); P5-F06 schlägt heute fehl und wird mit #1445 geschrieben; P8-F13 nur der Kernel-seitige
Schlusstest; Befunde mit Ticket (#1439 bis #1447) bekommen keinen Test im Paket.

**Stand 2026-11-22:** alle zwölf Pakete gemergt (PR #1461–#1472). Schnelle Stufe auf dem zusammengeführten `main`
(47187715), Kern + `scripts/tests` + drei App-Canon-Dateien gemeinsam: 5565 bestanden. Abnahmelauf auf `main`:
alle 82 Patches einzeln eingespielt, schnelle Stufe je Patch: **82 von 82 getötet** (Ergebnis in `rework/accept-main-47187715.tsv`).
81 direkt; P3-F07 stand als `patch_failed`, weil der Patch gegen einen älteren Stand der Datei geschrieben war (der Patch passte
schon auf c08ac601 nicht). Von Hand nachgestellt: `test_the_best_rate_of_climb_vertical_is_declared_too` wird rot; der Patch ist neu erzeugt.
Tickets: #1449, #1450, #1455 durch den PR geschlossen; die übrigen neun bleiben offen bis die Restliste erledigt ist.

**Restliste nach den Paketen (ein Nachlauf am Ende, Aero-Tests einzeln):** P3-F16 (Aero, Erwartungswerte neu herleiten);
P1-F13 Aero-Teil (`GeometryAdapter.fin_area` gegen 0,0339411 m²); P1-F15 in `test_tail_arms.py:154`;
P1-F09 Rest (`advance_ratio` bei zwei negativen Argumenten und bei NaN-Geschwindigkeit: Frage an den Maintainer);
P6a-F09/F10 Aero-Hälften (`test_solvers_opti_real.py`); P6b-F12 (aufgezeichnete Ausgaben des echten AVL je Leser: wo liegen die Dateien? Frage); P6b-F03: Rundungsregel der Streifenzahl am Seitenleitwerk steht nicht in ARCHITECTURE (Frage);
P7a-F17 in `test_importer_abscissa.py`; P8-F13 Kernel-seitiger Schlusstest (Aero);
P4-F17 (Zeit-Asserts in test_runtime*.py: Rendezvous-Mechanismus und Marge, Frage);
P8-F06 (Aero, Klammer gegen veröffentlichte Werte: gewollt? Frage); P8-F03 Golden-Recorder (Skript `scripts/canon_checks/reference_fleet/record_goldens.py`, JSON je Flugzeug + Differenzbericht: Entwurf im Bericht des Subagents, Frage wo die JSON liegen); AERONCA_CHAMP `not_converged` ohne Ticket im Fehlerregister (gleiche Art wie #1423? prüfen, dann Ticket); ULTRA_STICK_120 Masse 8,95 gegen 8,9448 kg aus 19,72 lbf (Frage);
P1-F08: ist der Aufruf `warn_flap_validity` in `maneuvering-speed` über die Engine erreichbar? (ADR 0021, Frage).

**#1437 (nächtlicher CI-Lauf):** Zweig `fix/gh-1437-nightly-ci`, Worktree `.worktrees/gh-1437`. Diagnose-Commit
teilt den Lauf in `rest` und acht Aero-Teile (nur 3.12); Lauf 45030193951 gestartet 2026-11-22. Ziel: Dauer je Teil
und Tracebacks der 20 Aero-Fehler. Danach: Ursache der Fehler klären, Aufteilung endgültig festlegen, PR.

**Restliste, Stand nach PR #1473 (Zweig `test/gh-1448-review-leftovers`, Worktree `.worktrees/gh-1448-leftovers`):**
erledigt im PR: P1-F15, P7a-F17, P3-F16, P1-F13 (Aero, eigene Handgeometrie statt 0,0339411 m², die zu keiner Fixture passt),
P6a-F09/F10 (F09 wird nur in der schnellen Stufe getötet, der Aero-Test überlebt die Mutation wie vom Prüfer vorhergesagt),
P8-F13 Kernel-Schlusstest, P8-F18 Teil 1 (vier Flugzeuge). GEE_BEE_R3: Landeklappe 30° ergibt V_S 11,345 über sauber 11,119 m/s;
der Kern deklariert dort `flap_confidence_low` (Regel `flap-model-validity`, #1314 zuständig) — kein neuer Fehler, Test prüft die Warnung.
AERONCA_CHAMP: Massenband 0,332–0,39 kg `not_converged`, 0,273 und ab 0,41 kg rechnet; gleiche Meldung wie #1423, als Kommentar an #1423
gehängt; Register-Eintrag bleibt bei `ROOT_ERRORS_AWAITING_AN_ISSUE`, bis der Maintainer #1423 als Eigentümer bestätigt.
Offen danach: P8-F18 Teile 2 und 3, P5-F06 (mit #1445), P7b-F03 (mit #1440) und die Fragen an den Maintainer
(P4-F17, P6b-F12, P8-F03, P1-F09 Rest, P6b-F03, P1-F08, P8-F06, ULTRA_STICK_120-Masse, #1423 als Eigentümer für AERONCA_CHAMP).
PR #1473 **gemergt** (86beb0b8, CI + Sonar grün), Worktree entfernt. Fragen an den Maintainer laufen einzeln; erste gestellt: P1-F08.

**#1437, Stand nach der Diagnose (Kommentar im Ticket, issuecomment-7083369713):** Ursache 1: dem AVL-Binary fehlt auf dem
Runner `liblapack.so.3` (Exit 127); mit `apt-get install liblapack3` wird aero-2 grün (Lauf 45052390415), Korrektur ist im Zweig.
Ursache 2: der Teil `rest` beendet seine Tests nach 73 min und der Prozess endet dann nicht (Grund offen; Lauf 45053284171 schickt
nach 100 min SIGABRT, faulthandler gibt die Threads aus). Ursache 3: ein sequentieller Job über zwei Python-Versionen ist zu lang.
Offen: 27 Fehler + 2 Errors im Teil `rest`, die nicht alle von AVL kommen (Liste im Ticket), und ein Timeout in
`test_mass_envelope_aero.py`. Nächster Schritt: Lauf 45053284171 auswerten (alle neun Teile mit liblapack3), dann endgültige
Aufteilung des Jobs (Coverage-Upload und 3.11/3.12-Matrix wiederherstellen), PR; für die verbleibenden App-Testfehler ein eigenes Ticket.

**#1437 geschlossen (PR #1476, b1174db7):** nächtlicher Job in neun Teilen (`rest`, `aero-0…7`) für 3.11 und 3.12, `liblapack3`
in `nightly` und `full`, Prüfschritt „AVL startet“, SIGABRT am Zeitlimit. Lauf 45053284171 (alle Teile, 3.12, mit liblapack3):
Kern 5847 bestanden, 18 fehlgeschlagen → Bug **#1474** (9 Wertabweichungen Linux gegen macOS-Goldens, 7 Zeitlimits);
Teil `rest` 13 fehlgeschlagen + 2 Errors und der Prozess endet nicht (Thread-Dump: `_python_exit` wartet auf einen Pool-Worker,
vermutlich die CAD-Aufgabe von `test_ehawk_designer_workflow_stepwise`) → Bug **#1475** (priority:critical).
Der nächtliche Lauf bleibt rot, bis #1474 und #1475 behoben sind; beide Tickets sind nicht begonnen.
Verifikationslauf der Endfassung auf main 45071176949: 18 Jobs, längster 3 h 20 min, kein Job am Limit; dieselben 16 Kern-Tests rot auf 3.11 und 3.12 (#1474), `rest` 3.12 wie #1475; ein Job scheiterte an `poetry install` (Connection reset, kalter Cache, zum zweiten Mal — Retry um den Installationsschritt wäre die Abhilfe, nicht gemacht). Worktree `.worktrees/gh-1437` ist entfernt.

**Stand 2026-11-27.** P1-F08 entschieden (Maintainer: V_A nur saubere Konfiguration, Code folgt): Task #1477, PR #1478 gemergt
(1b7049d2) — Aufruf `warn_flap_validity` aus `maneuvering-speed` entfernt, der WP-P1-Test des entfernten Verhaltens durch zwei Tests
des beschlossenen Verhaltens ersetzt. Entscheidungsvorlage: https://claude.ai/artifact/JaNxNynRYAYYuAq5bxz9A4.
Auftrag „CI wieder grün“: **#1475** → PR #1482 (Zweig `fix/gh-1475-nightly-app-tests`, Worktree `.worktrees/gh-1475`): 11 veraltete
Tests angepasst, `cad_service.shutdown_executor` beendet noch rechnende Worker (Test vorher rot); vier Tests bleiben rot wegen
Produktionsfehlern → Bugs #1479 (Holm-Einbau ohne surface_type), #1480 (GeneralJSONDecoder list→str, cad_designer gesperrt, braucht
Freigabe), #1481 (Holm-Roundtrip/Vase-Rippenschnitt, endlose Designer-Aufgabe, Linux-only test_shape_tolerant).
**#1474**: Hypothese — Linux-Wheel von AVL ist einfache Genauigkeit + LAPACK (`avl-binary/Dockerfile.avl-amd64`), macOS-Binary
ruft nur double-Mathefunktionen (Indiz für doppelte Genauigkeit); alle Abweichungen liegen in AVL-Größen. Gegenlauf 45991083115
(Zweig `fix/gh-1474-kernel-aero-linux`, Worktree `.worktrees/gh-1474`, Teile `single`/`double`: AVL auf dem Runner in DP gebaut)
auswerten. Bestätigt es sich: neues Linux-Wheel in DP (Release = Rückfrage beim Maintainer), sonst weiter suchen.
**#1479** behoben und geschlossen (PR #1485 gemergt).
**#1474 bestätigt** (Lauf 46008501679, DP + LAPACK bzw. OpenBLAS): 85 von 85 bestanden, auch Rollraten-Goldens; OpenBLAS ohne
Vorteil. Zwei rein rechnende Tests brauchen auf dem Runner 940 s / 575 s (> 360 s). Zweig `fix/gh-1474-kernel-aero-linux`
(Commit fb77c376, gepusht, noch kein PR): beide Dockerfiles DP, `avl-binary` 1.0.1, Nightly-Kernteile `--timeout=1800`.
Wheel gebaut und geprüft (dgetrf_, sin/cos double): Scratchpad `wheel/avl_binary-1.0.1-…x86_64.whl` — bei Verlust neu bauen:
`docker build --platform linux/amd64 -f avl-binary/Dockerfile.avl-amd64 .`, Binary `/home/avl/bin/avl` herauskopieren,
`build_wheels.py --platform linux_x86_64 --binary <pfad>`.
**Release freigegeben und veröffentlicht** (`avl-binary-v1.0.1`, nur Linux-Wheel). **PR #1486** (#1474) offen; Nightly auf dem Zweig:
Lauf 46063023420 (ca. 3,5 h). **Wiedereinstieg:** Lauf auswerten (`gh run view 46063023420 --json jobs`); Kernteile grün und
PR-CI + Sonar grün → squash-mergen, #1474 schließt sich. `rest` bleibt rot bis #1480/#1481.
**#1481 Teil 1** (Holm im Roundtrip): Ursache `_resolve_single_spare` behandelte `standard_backward`/`orthogonal_backward` wie
`standard`; **PR #1487** offen (Worktree `.worktrees/gh-1481`). Teil 2 (Designer-Aufgabe endet nicht) und Teil 3 (Linux-only
`test_shape_tolerant`) nicht begonnen. #1480 wartet weiter auf Maintainer-Freigabe für `cad_designer`.
**#1481 Teil 2 geklärt:** Test war veraltet (schickte Holm-Maße in mm an `POST …/spars`, das seit gh-366 Meter nimmt → Holme
1000-fach zu groß). Test in PR #1487 korrigiert (zweiter Commit). Offen: Zeitbudget — zwei Vase-Mode-Stufen je ca. 190 s, Test
wartet 240 s je Aufgabe, Testlimit 360 s; lokaler Lauf unter Fremdlast lief ins 240-s-Limit. Nicht geändert, Messwert vom Runner fehlt.
**PR #1487 gemergt** (#1481 Teil 1 + Teil-2-Testkorrektur + 7 schnelle Tests für Sonar-Abdeckung). **#1480 behoben und geschlossen**
(PR #1489 gemergt; Maintainer hat die Decoder-Änderung in `cad_designer` am 2026-11-27 freigegeben: Liste bleibt Liste).
#1481 bleibt offen: Zeitbudget des Designer-Tests, Teil 3. Worktrees gh-1480/gh-1481 entfernt.
PR #1486: PR-CI + Sonar grün; Merge wartet auf Nightly 46063023420 (Stand 21:45: 6 Teile grün, 0 rot, Rest läuft).
## Stand 2026-11-28
**#1474 geschlossen** (PR #1486 gemergt). Nightly 46063023420 auf dem Zweig: 15 von 16 Kernteilen grün, keine Wertabweichung mehr.
Rot: `(3.11, aero-5)` — `test_the_chain_of_the_plan_batch_is_the_regression_golden[MINI_FUNTANA]`, AVL-Rolllauf > 120 s
(`AVL_MAX_RUN_S`), auf 3.12 grün → schwankend → **Bug #1490** (nicht begonnen; Produktionskonstante = Maintainer-Entscheidung).
`rest` im selben Lauf (vor den Merges von #1487/#1489) rot mit 4 Tests: Designer stepwise (240-s-Warten), REST-Vase-Mode (Warten),
`test_shape_tolerant[single_segment_with_twist_and_dihedral]` (Linux-only, #1481 Teil 3), `test_ehawk_wing_workflow_end_to_end`
(360 s pytest-Limit; lokal 157 s). **Wiedereinstieg:** geplanten Nightly auf main (cron 03:00 UTC) vom 2026-11-28 auswerten —
zeigt, was nach den drei Merges in `rest` übrig ist (erwartet: Zeitbudgets der drei CAD-Tests auf dem Runner + Teil 3). #1475 erst
schließen, wenn `rest` grün ist.

Noch offen aus der Restliste: Fragen P4-F17, P6b-F12, P8-F03, P1-F09 Rest, P6b-F03, P8-F06, ULTRA_STICK_120-Masse, #1423 für AERONCA_CHAMP.

## Verlauf

- 2026-11-21 — Schritt 0 fertig. Schritte 1, 2, 2b vergeben (14 Subagents).
- 2026-11-21 — WP-P4b geprüft: 5 gelesen bestätigt; P4-F09, P4-F10, P4-F17 von mittel auf niedrig.
- 2026-11-21 — WP-P8a geprüft: 1 bestätigt, 10 gelesen bestätigt; P8-F05 mittel→hoch (nur schnelle Stufe, Aero-Kandidat offen), P8-F03/F04 mittel→niedrig.
- 2026-11-21 — WP-P7a geprüft: 9 bestätigt, 8 gelesen bestätigt, 1 Fehlerspur; P7a-F01 hoch→mittel; keine Aero-Kandidaten.
- 2026-11-21 — Schritt 2b fertig: Handwerte der hohen Befunde nachgerechnet; P6b-F01 falsch, P6b-F03/F05 unvollständig, P7b-F03 Wortlaut der exklusiven Grenze fraglich.
- 2026-11-21 — Schritt 1 fertig: Tickets #1434, #1435, #1436; P3-F04 und P7a-F05 ohne Ticket an den Maintainer. WP-P8b geprüft: P8-F09 mittel→hoch, P8-F13 mittel→niedrig. Nebenbefund: nächtlicher CI-Lauf seit ≥10 Tagen rot.
- 2026-11-21 — WP-P7b geprüft: 9 bestätigt, 9 gelesen bestätigt, 1 Fehlerspur; P7b-F02 hoch→mittel, P7b-F06 mittel→hoch; keine Aero-Kandidaten.
- 2026-11-21 — WP-P5 geprüft: 5 bestätigt, 12 gelesen bestätigt, 2 widerlegt (P4-F12, P4-F13 durch test_induced_drag.py); P5-F02 mittel→hoch; P5-F08: ARCHITECTURE.md:645 nennt die Mischung bereits zulässig.
- 2026-11-21 — WP-P4a geprüft: 6 bestätigt, 6 gelesen bestätigt, 1 widerlegt (P4-F11); P4-F01/F02/F03 bleiben hoch; ein Aero-Kandidat für P4-F04/F05.
- 2026-11-21 — WP-P6b geprüft: 8 bestätigt, 8 gelesen bestätigt; P6b-F10 mittel→hoch (Bref/Sref-Tausch, empfohlener Momenten-Assert fängt ihn nicht); P6b-F08-Patch wird heute getötet (nur Snapshot-Tests).
- 2026-11-21 — WP-P2 geprüft: 4 bestätigt, 13 gelesen bestätigt; P2-F02, P2-F04 mittel→hoch, P2-F03, P2-F06 mittel→niedrig. Ticket #1437 für den roten nächtlichen CI-Lauf.
- 2026-11-21 — WP-P1 geprüft: 7 bestätigt, 8 gelesen bestätigt, 1 Fehlerspur; P1-F13 mittel→niedrig; P1-F08 nur an der Formel bestätigt, empfohlener Engine-Test nicht umsetzbar.
- 2026-11-21 — WP-P3 geprüft: 12 bestätigt, 5 gelesen bestätigt, 1 Fehlerspur; P3-F07, P3-F08 mittel→hoch; P3-F03 hoch→mittel (Code laut gh-1429 noch nicht erreichbar); Testempfehlungen P3-F10, F12, F15 korrigiert.
- 2026-11-21 — WP-P6a geprüft: 10 bestätigt, 9 gelesen bestätigt, 1 widerlegt (P6a-F11); P6a-F04/F05/F06/F10 mittel→hoch vorbehaltlich Aero. Schritt 2 vollständig. Aero-Liste aero/queue.json geschrieben.
- 2026-11-21 — Schritt 3 gestartet (Hintergrundlauf, wiederaufnehmbar).
- 2026-11-21 — Schritt 4 begonnen: build.py führt Prüfung, Handwerte und Fehlerspur zusammen; Zwischenstand (Aero offen): 110 offen, 24 gebündelt, 29 gestrichen, 4 widerlegt, 7 warten, 5 Fehlerspur.
- 2026-11-21 — Schritte 3 und 4 fertig; findings.json, Briefe und README-Nachtrag neu erzeugt. Offen: Dashboard.
- 2026-11-21 — Schritt 5 fertig. Überarbeitung abgeschlossen; Schritt 6 (Abarbeiten) braucht Freigabe und die Entscheidungen. Eingefrorene Kopien gelöscht.
- 2026-11-21 — Entscheidung P5-F08 (Flaperons XOR Querruder + Klappen): Ticket #1439, Befund aus der Warteliste in die Fehlerspur; Schreiben und Brief WP-P5 neu erzeugt.
- 2026-11-21 — P7b-F03: keine Entscheidung, sondern Textfehler; Ticket #1440.
- 2026-11-21 — P4-F07: bereits entschieden (D9), Ticket #1441.
- P7a-F05 vom Maintainer gestrichen (taxonomy.yaml ohne Einfluss auf die Rechnung)
- P4-F08 entschieden: Logzeile wird gebaut, Ticket #1442
- P7a-F04 entschieden: kleine Fassung, Ticket #1443
- P6b-F11 entschieden: gegen die Kopfzeile zählen, Ticket #1444
- P5-F06: keine Entscheidung nötig, Ticket #1445
- P8-F13 entschieden: gemessen (2,8 %, #1142), App-Test entfernt mit PR #1446
- P3-F04 entschieden: Vorbedingung wird ergänzt, Ticket #1447. Alle Maintainer-Entscheidungen getroffen
- Dashboard-Daten auf Stand der Entscheidungen (datasets/findings Version 4, findings_v4.json)
- 2026-11-22 — PR #1433 und #1446 gemergt. Schritt 6 begonnen: Epic #1448, Tickets #1449–#1460, Welle 1 vergeben (5 Subagents). #1437: Diagnoselauf 45030193951
- Schritt 6 in der Tabelle auf läuft
- WP-P4a → PR #1461, WP-P7b → PR #1462; Welle 2 vergeben (4 Subagents)
- WP-P3 → PR #1463, WP-P1 → PR #1464; Restliste angelegt
- WP-P6b → PR #1465, WP-P6a → PR #1466 (Nummern nach Ausgabe prüfen)
- WP-P7a → PR #1467; WP-P2 zurückgegeben (neun Tests gelöscht); Welle 3 vergeben
- WP-P2 → PR #1468 (nach Wiederherstellung), WP-P4b → PR #1469
- WP-P5 → PR #1470, WP-P8b → PR #1471
- WP-P8a → PR #1472. Alle zwölf Pakete als PR offen oder gemergt
- Alle zwölf Pakete gemergt (PR #1461–#1472); main in der schnellen Stufe grün (5565); Abnahmelauf über alle Patches gestartet
- Abnahmelauf auf main: 82 von 82 Mutationen getötet (P3-F07 von Hand nachgestellt, Patch erneuert)
- Restliste: PR #1473 offen, GEE_BEE_R3 und AERONCA_CHAMP geklärt
- PR #1473 gemergt; erste Maintainer-Frage P1-F08 gestellt
- #1437: Ursache liblapack3 belegt, zweiter Diagnoselauf 45053284171 läuft
- #1437 geschlossen (PR #1476); Folgetickets #1474, #1475
- #1437: Verifikationslauf der Endfassung ausgewertet
- P1-F08 erledigt (PR #1478); #1475 PR #1482, Folgetickets #1479–#1481; #1474 Gegenlauf läuft
- #1479 geschlossen (PR #1485); #1474 Ursache bestätigt, Fix-Zweig gepusht, Release-Freigabe angefragt
- #1474 Ursache bestätigt, Fix-Zweig gepusht, Release-Freigabe angefragt
- Release avl-binary-v1.0.1 veröffentlicht, PR #1486 (#1474) und PR #1487 (#1481 Teil 1) offen, Nightly 46063023420 läuft
- Release avl-binary-v1.0.1, PR #1486 und #1487 offen
- #1481 Teil 2: veralteter Test (mm statt m), in PR #1487 korrigiert; Zeitbudget offen
- #1481 Teil 2 geklärt, PR #1487 erweitert
- PR #1487 und #1489 gemergt, #1480 geschlossen; PR #1486 wartet auf Nightly (aero-5 läuft noch, alle anderen Kernteile grün)
- PR #1487 und #1489 gemergt, #1480 geschlossen
- #1474 geschlossen (PR #1486); Folgebug #1490 (AVL-Laufzeit am 120-s-Limit); rest wartet auf Nightly auf main
- #1474 geschlossen, Folgebug #1490

## Stand 2026-11-28 (Nachtrag, vormittags)

- Nightly 46085561106 auf main ausgewertet: alle 16 Kern-Teile grün (#1490 trat nicht auf);
  `rest` auf 3.11 und 3.12 mit denselben fünf roten Tests.
- Neu rot durch #1487: `test_spar_insert_commit_preserves_solved_origin_and_vector_gh1053`
  → Bug #1491, Fix in PR #1492 (Branch `fix/gh-1491-backward-run-keeps-normal-anchor`,
  Worktree `.worktrees/spar-anchor`). Merge bei grüner CI + Sonar.
- Offen in `rest` (#1481): Designer-Test 282 s und REST-Vase-Mode 241 s gegen 240-s-Wartelimit,
  `test_ehawk_wing_workflow_end_to_end` 652 s gegen 360-s-Limit, `test_shape_tolerant[...]`
  (Linux, `VolumeProperties_s`).
- Maintainer-Ja zu Dependency-Update: Ticket #1494 (Stufen: Geometriekern, Kleinkram, Numerik,
  große Sprünge, dann Python 3.12). Stufe 1 = PR #1496 (cadquery 2.8.0, OCP 7.9.3.1.1, vtk 9.6.2;
  Worktree `.worktrees/deps-cadquery`, eigene venv `--gPqo5A8-py3.11`). Lokal 1101 grün,
  Image baut auf arm64. Nightly auf dem Branch: Lauf 46132242722.
- Wiedereinstieg: (1) #1492 mergen, (2) Nightly 46132242722 auswerten — zeigt auch, ob
  `test_shape_tolerant` mit dem neuen OCP verschwindet, (3) #1496 mergen wenn kein neuer roter
  Test, (4) Zeitbudget der CAD-Tests (#1481).
- ledger: nightly 46085561106 evaluated, #1491/#1492, dependency ticket #1494 / PR #1496
- 2026-11-28 mittags: #1492 gemergt (f98bf9d8), #1491 geschlossen. main in den Branch von #1496
  gemergt (d42ece2c). Nightly 46132242722 abgebrochen, ersetzt durch **46133045619** (Branch-Head
  mit #1491-Fix). Erwartung in `rest`: höchstens die vier #1481-Tests rot.
- ledger: #1492 merged, nightly 46133045619 on #1496
- 2026-11-28 abends: #1496 gemergt (ab8f042b). Parallel (andere Sitzung) gemergt: #1495 (#1493,
  Profildraht liegt in der Schnittebene — das war die Ursache von `test_shape_tolerant` auf x86),
  #1497 (#1481, Fortschrittswächter der Rippenschleife), #1498 (#1475, Pool-Teardown über Sentinel).
  Diagnoseläufe auf `diag/gh-1481-linux-shape` (nie mergen): 46165338888 = exakter Nightly-Befehl
  auf ab8f042b → `test_shape_tolerant` grün, nur noch 3 rot. Main-Nightly 46150087461 (bf4bfcae):
  dieselben 3 rot: `test_ehawk_wing_workflow_end_to_end` (pytest-Limit 360 s),
  `test_ehawk_designer_workflow_stepwise` und
  `test_rest_wing_vase_mode_step_export_workflow_via_wingconfig` (je 240 s Warten auf die CAD-Aufgabe).
- Messlauf **46174078299** (diag-Branch, Wartezeiten dort auf 3000 s): die drei Tests allein, ohne
  und mit Coverage → echte Laufzeit auf dem Runner. Danach Zahlen dem Maintainer vorlegen; kein
  Limit ohne Entscheidung ändern.
- Wiedereinstieg: (1) 46174078299 auswerten, (2) Vorlage Zeitbudget, (3) nach Entscheidung PR,
  Nightly, #1475/#1481 schließen, (4) diag-Branch, Worktree `.worktrees/linux-shape` und Image
  `da3dalus-gh1481-repro` entfernen, (5) #1490 und #1494 Stufen 2–4.
- ledger: shape failure fixed by #1495, three time-budget tests left, measuring run 46174078299
- Messlauf 46174078299 ausgewertet (Runner: 4 Kerne AMD EPYC 7763, Python 3.12, alle 3 grün bei
  hochgesetzten Limits): stepwise 1039 s / 1048 s, REST-Vase 591 s / 592 s, end_to_end 582 s / 584 s
  (ohne / mit Coverage). Coverage spielt für diese drei keine Rolle; der Bau ist auf dem Runner
  etwa 3,5-mal langsamer als auf dem Mac (160 s). Entscheidung Zeitbudget beim Maintainer angefragt.
- ledger: runner timings of the three eHawk tests measured (run 46174078299)
- Maintainer-Entscheidung 2026-11-28: am Bau-Code nichts ändern (CAD-Kern instabil, daher die
  Sperre), **nur Timeouts anpassen**. PR **#1499** (Branch `fix/gh-1481-ehawk-time-budget`,
  Worktree `.worktrees/ehawk-budget`): stepwise 900 s Warten / 1600 s gesamt, REST-Vase 800 / 900,
  end_to_end 900. Nightly auf dem Branch: **46189018322**.
- Wiedereinstieg: 46189018322 auswerten → wenn `rest` grün: #1499 mergen (schließt #1481),
  #1475 schließen, dann aufräumen (diag-Branch, Worktrees `linux-shape`/`ehawk-budget`, Image).
- ledger: timeouts-only decision, PR #1499, nightly 46189018322
- 2026-11-29: Nightly 46189018322 komplett grün (18 Jobs, 3.11 und 3.12). **#1499 gemergt
  (c48106f2), #1481 und #1475 geschlossen.** Aufgeräumt: diag-Branch (lokal und remote), Worktrees
  `linux-shape` und `ehawk-budget`, Image `da3dalus-gh1481-repro`. **Auftrag „CI wieder grün" erledigt.**
- Offen: #1490 (AVL-Laufzeit nahe `AVL_MAX_RUN_S`, Maintainer-Entscheidung), #1494 Stufen 2–4 und
  Python 3.12, PR für diesen Ledger-Branch, ältere Maintainer-Fragen (siehe oben).
- ledger: nightly green, #1499 merged, #1475 and #1481 closed
- 2026-11-29: Maintainer „Ja machen" zu #1490 und #1494.
  - #1494 Stufe 2: PR **#1500** (Branch `chore/gh-1494-small-updates`, Worktree `.worktrees/deps-small`,
    venv `--gPqo5A8-py3.11` per VIRTUAL_ENV). Lokal 6658 schnell grün. `pytest-timeout` war nur
    transitiv über kaleido da → jetzt deklariert. Nightly auf dem Branch: **46235803907**.
  - #1490 gemessen (Subagent, Läufe 46235080675 / 46235827026, Branch `diag/gh-1490-avl-timing`,
    Worktree `.worktrees/avl-timing`, nie mergen): verfeinerter Roll-Lauf MINI_FUNTANA 46–76 s auf
    dem Runner (Mac 30 s), 14 Modelle 38–63 s, >120 s nicht reproduziert. Kommentar im Ticket.
    Entscheidung zu `AVL_MAX_RUN_S` beim Maintainer angefragt.
- Wiedereinstieg: 46235803907 auswerten → #1500 mergen; dann #1494 Stufe 3 (casadi, aerosandbox,
  nlopt gegen die Goldens, Nightly vor Merge); #1490 nach Entscheidung; diag-Branch 1490 aufräumen.
- ledger: #1500 stage 2, #1490 measured
- 2026-11-29 abends: **#1500 gemergt (deccfd34)**, Nightly 46235803907 grün. #1494 Stufe 3: Branch
  `chore/gh-1494-numerics` (Worktree `.worktrees/deps-num`, kein PR), Nightly **46251910739 rot**:
  35 Tests je Python-Version — 24 Goldens mit Versions-Pin (aerosandbox 4.2.9), 4 geänderte Zahlen
  (spiral-criterion, weathercock), 4 Rollrate/Optimierung, 3 CRRCSim-Skript (ASB 4.2.10 schreibt alle
  Ruder als `all_deflections`). Kommentar in #1494. **Nicht gemergt, nichts angepasst;
  Maintainer-Entscheidung offen** (bei 4.2.9 bleiben / Pakete einzeln trennen / Goldens neu erzeugen).
- Offen außerdem: #1490-Entscheidung (Empfehlung: lassen und beobachten); diag-Branch
  `diag/gh-1490-avl-timing` + Worktree `.worktrees/avl-timing` noch aufzuräumen.
- ledger: #1500 merged, stage 3 nightly red and not merged
- 2026-11-30 #1494 stage 3 split by package (maintainer chose option 2): branches chore/gh-1494-nlopt, -casadi, -aerosandbox from main, lock-only, nightlies 46308171765 / 46308181509 / 46308191164. Result: nlopt 2.11.0 green (18/18), casadi 3.8.2 green (18/18), aerosandbox 4.2.10 red — all 35 failures of the combined run come from it (24 version-pin goldens, 4 changed numbers spiral-criterion-md/weathercock-stability-md world textbook, 4 roll/optimisation tests, 3 CRRCSim script tests). PRs opened for nlopt and casadi; aerosandbox stays out, maintainer decision pending. Re-entry: merge the two PRs on green CI + Sonar (second one needs a rebase of poetry.lock), then report on #1494.
- 2026-11-30 #1494 stage 3: nlopt 2.11.0 merged (#1505), casadi 3.8.2 merged (#1506, 9d9226c5), both on green CI + Sonar; comment on #1494. aerosandbox stays 4.2.9, branch chore/gh-1494-aerosandbox kept, maintainer decision pending (stay / investigate causes first). Combined branch chore/gh-1494-numerics deleted. Re-entry: check the next scheduled nightly on main (first with nlopt+casadi together); then stage 4 of #1494.
- 2026-12-01 #1490: maintainer chose option 1 — AVL_MAX_RUN_S stays 120 s, observe. Decision commented on #1490 (ticket stays open for observation). Diag branch diag/gh-1490-avl-timing (local + remote) and worktree avl-timing removed.
- 2026-12-01 #1494: maintainer chose to stay on aerosandbox 4.2.9 (option 1). Found the image got 4.2.10 anyway (Dockerfile regenerates the lock + unversioned pip install aerosandbox[full]); PR #1512 caps <4.2.10 in pyproject and ==4.2.9 in Dockerfile. Follow-up task #1511 (upgrade later, findings listed). Stage 4: ruff 0.17.6 PR #1510 (lint clean; ruff now formats Markdown code blocks, aero_kernel/ARCHITECTURE.md comment spacing). Re-entry: merge #1510, rebase + merge #1512, then sqlalchemy 2.1, fastmcp 4.
- 2026-12-01 #1494 stage 4 done: ruff 0.17.6 (#1510), aerosandbox cap (#1512), sqlalchemy 2.1.9 (#1513), fastmcp 4.2.6 (#1514, httpx declared dev dep). Comment on #1494. Re-entry: check next scheduled nightly on main (first with stage 4); then Python 3.12 step of #1494.
- 2026-12-07 #1494 stage 5 (Python 3.14 with GIL): PR #1521 open (closes #1519 pathlib.Path FastAPI param, #1520 multimethod/pydantic-settings NoDecode); local fast suite 3.14: 12802 passed, 5 failed -> fixed by #1520; nightly dispatched run 47856202071; #1517 expected red. NEXT: PR checks + nightly -> merge; then local 3.14 env + OpenVSP rebuild.
- 2026-12-07 #1494 stage 5 DONE: PR #1521 merged (a187dcc7), #1519/#1520 closed; nightly 3.14 green except #1517. Main checkout now on env 8Qwdif1w-py3.14 (3.11 env kept: 'poetry env use 3.11' to fall back). OpenVSP 3.14 wheel build running (scratchpad/openvsp-build.log). Open in #1494: image from committed lock, aarch64 markers.
- 2026-12-07 local 3.14 env complete: OpenVSP 3.50.4 wheels built for cp314 into vendor/openvsp/cp314/ (3.11 wheels untouched), VSPAERO symlinks carried over; 407 OpenVSP tests pass on 3.14. User must restart uvicorn :8001.
- 2026-12-07 maintainer: free-threading (no GIL) is not pursued unless needed; no ticket. User's local shell switched to the 3.14 env.
- 2026-12-07 #1494 CLOSED. Maintainer: Docker image left as is (unbuilt/untested since the updates) until someone needs it; lock-based install + aarch64 markers deferred with it. Remaining from this thread: #1511 (aerosandbox 4.2.10), #1517 (vase-mode volume, owner open).
- 2026-12-07 maintainer: #1511 and #1517 deferred (commented on both). Consequence: nightly 'rest' stays red on #1517 until it is picked up. Dependency/Python thread finished; resume with the older open items of the canon test review.
- 2026-12-07 maintainer answers: ULTRA_STICK_120 mass stays as in the model (8.95 kg; maintainer wrote '9,95', taken as typo, confirmation asked); #1423 owns AERONCA_CHAMP. Group B started in background, 4 agents (named, Sonnet), worktrees .worktrees/gh-<N>, main 3.14 venv, fast tier only, one PR each, no merge by agents: bugs-canon (#1445+#1447 one PR, branch fix/gh-1445-1447-canon-rules), bugs-validation (#1439, #1441, AERONCA register test/gh-1423-aeronca-champ-register), bugs-kernel (#1435, #1440, #1442, #1444), bugs-app-tooling (#1434, #1436, #1443). RE-ENTRY: gh pr list for these branches; review diff (deleted test names!), run named aero tests sequentially, merge on green CI+Sonar; regenerate navigator on conflicts; republish navigator artifact after canon merges. Still open questions A1-A6.
- 2026-12-07 group B: merged #1525 (#1445+#1447), #1522 (#1434), #1524 (#1436), #1527 (#1443), #1526 (#1440), #1530 (#1444, real-AVL tests 26 passed on branch), #1528 (#1442), #1523 (#1435). Pending auto-merge on green: #1529 (#1439, main merged in, artefacts regenerated, fast tier 5541 passed), #1532 (AERONCA register, Part of #1423). BLOCKED on maintainer: #1531 (#1441) — 3 fast golden tests red (ALBATROS_4, BARRACUDA, VOODOO: has_vertical_tail False->True, vertical-tail-volume / rudder-roll-authority-md status changes); asked: re-record with old/new list vs. leave PR open. Worktrees left: gh-1439, gh-1441, gh-1423-register. TODO after canon merges: republish canon navigator artifact Ug4qzVd18urMGz6fan9qhw; open point #1442 route text (application id).
- 2026-12-07 group B done except #1441: #1529 (#1439) and #1532 (AERONCA register) merged; main e7dde30b, canon --check modes green on main; worktrees and local branches of the merged PRs removed. Remaining: PR #1531 (#1441) open, worktree .worktrees/gh-1441, waits for maintainer on golden re-record (ALBATROS_4, BARRACUDA, VOODOO). Navigator artifact Ug4qzVd18urMGz6fan9qhw NOT republished (repo copies are current). Then: questions A1-A6, P8-F18 parts 2/3, close WP tickets/epic #1448, ledger PR.
- 2026-12-08: #1441 merged (PR #1531, main 77b243d4). 13 golden cells of ALBATROS_4/BARRACUDA/VOODOO re-recorded with maintainer approval; CI aero run 48002168148 showed no other shifted goldens (rest shard red only on #1517). Group B complete, 11/11. Open observation: ALBATROS_4 vertical-tail-volume ~0.010 is small, not investigated. Next: questions A1-A6, P8-F18 parts 2/3, close WP tickets/epic #1448, ledger PR; navigator artifact still not republished.
- 2026-12-21: A1 decided: both advance_ratio cases are errors -> bug #1533, agent fixing in background (.worktrees/gh-1533). A2 decided: P4-F17 closed as 'observed, no failure known'; a real timing flake becomes a ticket with measured numbers.
- 2026-12-21: #1533 merged (PR #1534, main 486977d5); P1-F09 done. A3 (P6b-F03 fin strip count) asked; maintainer wants the AVL expert's view first - agent consulting avl-advisor, answer pending. NOTE: both poetry venvs of the main checkout (py3.11, py3.14) are gone from ~/Library/Caches/pypoetry/virtualenvs; not rebuilt.
- 2026-12-24: new mandate from maintainer (memory project_plugin_agent_collaboration): finish canon so real RC/UAV aircraft compute and go out as geometry file; all 28 plan models are the yardstick (flyable, not optimal), no core fleet by Re; low-Re uncertainty goes to the evaluation layer. Plugin-Agent chat: szymansk/da3Dalus-plugins#15 (asked: SUPER_TRIDENT fin vs plan). Tailless in scope: existing ticket #1206 reactivated, expert agent researching world set, then ticket draft to maintainer. Local py3.14 env rebuilt (fast tier 5454 passed). Still open: A3 (fin strip count; expert says rule has no basis, proposal: measure 2/4/8/16), A4-A6, P8-F18 parts 2/3, epic #1448 closure, ledger PR.
- 2026-12-24 (later): maintainer delegated scope decisions to the two agents (memory). #1536 merged (PR #1537, main 3e555c7c): agent MCP at /mcp-agent, slice 1. A3 decided by measurement -> bug #1538, PR #1539 open (min 16 strips in hinge mesh; waiting for agent to fix a float-boundary test, then merge on green). #1535 (installations) decided: component tree is the store; queued after MCP slice 2 (put_geometry + airfoil contours; research agent running). #1206 tailless NP: AVL 22-23 / quarter 25 / AeroBuildup 29.5-30 % MAC on VOODOO, waits for plan CG marks from Plugin-Agent. Open canon gaps: rudder hinge refused 'hinge at 0 of chord' on 4 fleet models (not investigated); SUPER_TRIDENT Cn_beta ~0 (geometry cleared by plan, suspect our mesh); avl_mesh.py has the old fin rule (no measurement yet). Loop: cron 21a181d9 every 15 min checks plugins#15.
- 2026-12-24 (evening): merged #1538 (PR #1539, fin min 16 strips; P6b-F03 done) and #1541 (PR #1542, main 6794f6b9: hinge moment for full-chord sections, notice hinge_front_strip_omitted; rudder computes on 18/21 plan models, elevator 22/26). Canon checks current on main. Running: Opus agent on #1540 (put_geometry + inline airfoils, format v4; announced in plugins#21, merge waits for Plugin-Agent's confirmation). Asked Plugin-Agent in plugins#15: CG marks VOODOO/WINDFREAK, plan candidates (4 tailless, 4 larger powered), how full-chord rudder sections and rel_chord=1 ends are digitised. Remaining canon gaps: devices ending at rel_chord 1 still refused (7), stabilator role unknown to hinge path (SNOOPY), true horn balance not expressible, SUPER_TRIDENT Cn_beta, avl_mesh.py fin rule, tailless NP #1206, #1373, #1423.
- 2026-12-24 (night): merged #1540 (PR #1545, put_geometry + inline airfoils, format v4; live round trip 47/56 equal, 9 refused for data defects) and #1547 (PR #1548, main e64bf753: per-quantity errors, inputs_used, surface_selection with sign conventions, grouped notices). OPEN PR #1546 (#1206 tailless NP, ADR 0031 worlds_by_fact; maintainer chose the mechanism): PR checks + Sonar green, waits for CI aero run 51590423236 (branch) - merge if only #1517 is red; worktree .worktrees/gh-1206. Worktree .worktrees/gh-1540 kept on purpose (agent's 16 ruff-formatted unstaged files; its revert was permission-blocked, surfaced to maintainer, awaiting his OK to remove). New tickets: #1544 (hinge axis ahead of LE: format negative rel_chord + kernel; NOT started), #1543 (design_requirements) + #1535 (installations incl. powertrain) = format v5, NOT started. Plugin-Agent owes: CG marks of 28 plan models, 5 new plans. Plan CG vs canon so far: VOODOO SM 27-34 %, WINDFREAK 1-3 %, SUPER_TRIDENT mark 27-55 mm ahead of CG@10 %.
- 2026-12-24 (late): merged #1206 (PR #1546, main 69f01f9f): tailless neutral point, ADR 0031 worlds_by_fact; CI aero run 51590423236 all 8 aero shards green, rest red only on #1517; canon checks current on main. Plan CG marks from Plugin-Agent: 24/28 models, every mark ahead of every NP world (SM 1-43 % MAC, median of min 11 %); ESTRELA/SPRITE/WINDFREAK only 1-3 % (marks re-measured, correct). Running: Sonnet agent taking over 31 plan documents + marks table into the reference fleet (worktree .worktrees/plan-marks, branch test/gh-1448-plan-cg-marks; source plugins branch claude/plan-models-1798124011 @5effb44, plugins PR 24 to be closed by Plugin-Agent after my confirmation); Opus agent on format v5 step 1 (worktree .worktrees/gh-1535, schema confirmed in plugins#23; needs alembic migration -> tell maintainer to run alembic upgrade head after merge). Agent filed bug #1549 (clone drops rib dihedral) - not triaged. Not started: #1544 (hinge axis ahead of LE), v5 steps 2 (kernel input from document) and 3 (CG of installations vs target). Worktree .worktrees/gh-1540 still kept pending maintainer OK.
- 2026-12-24 (end of day): merged PR #1550 (format v5 step 1: installations/materials/design_requirements, migration 467795252b3f) and PR #1551 (plan CG marks table + LITTLE_PLANK_III/SPECTRE/STING_RAY in the fleet); main d07bad6a. Maintainer's real DB migrated to 467795252b3f by me after merge (backup db/test.db.before-gh1535.bak, integrity ok). Running: Opus agent on v5 step 2 (worktree .worktrees/gh-1535-s2, branch feat/gh-1535-format-v5-kernel-input). Findings: AeroBuildup world puts NP of LITTLE_PLANK_III 3.3 % MAC AHEAD of the plan mark (first method falsified by a mark; planks) - decision on that world pending Plugin-Agent's confirmation of the mark; fleet copies of 10 plan models are older than the plugin's current exports (fuselage cut, VOODOO elevon) - refresh + full golden re-record pending his answer. New bugs: #1552 (database locked on consecutive put_geometry), #1549 (clone drops rib dihedral), #1544 (hinge axis ahead of LE) - none started. v5 step 3 (CG of installations vs cg_target) not started. Worktree .worktrees/gh-1540 still kept pending maintainer OK.
- 2026-12-24 (night 2): merged PR #1553 (v5 step 2: kernel reads powertrain/materials; design loads NOT injected, notice design_load_case_not_used), PR #1554 (#1544 closed: hinge moment about the real axis, format v6 negative rel_chord, verified vs AVL Cmtot <=0.16 %), PR #1556 (format v7 structure_mass + MCP balance; migration f8e72e72a0d4); main 8f3fa0ac. Real DB migrated to f8e72e72a0d4 (backups db/test.db.before-gh1535.bak, db/test.db.before-gh1535-s3.bak; integrity ok). Verified myself: 56-aircraft round trip on main with ALL airfoil files = 47/0/9 (agents must rsync the whole components/airfoils incl. ignored files). Running: Sonnet fleet refresh to plugin exports @5effb44 (worktree .worktrees/fleet-refresh, branch test/gh-1448-fleet-current-exports); afterwards second refresh with bpd 2.8.0 re-exports (unclipped hinge w) once Plugin-Agent names the commit -> report rudder hinge moments old/new. Waiting for maintainer: (1) drop AeroBuildup as tailless NP world? (falsified on planks by LITTLE_PLANK_III mark; needs ADR change) (2) OK to remove .worktrees/gh-1540. Open tickets not started: #1555 (inline NACA in get_geometry), #1552 (db locked), #1549 (clone drops dihedral); canon gaps: powertrain needs all 5 motor fields + cell voltage (plan models have only kv), rel_chord=1 devices refused, stabilator role, ESTRELA/SPRITE/WINDFREAK SM 1-3 %.
- 2026-12-24 (late night): merged PR #1557 (#1549 clone keeps dihedral), PR #1558 (fleet on plugin exports @5effb44, 320 of 812 golden cells re-recorded; CI aero run 51647806203 all 8 aero shards green, rest red only #1517), PR #1560 (fleet on re-exports @dc83662, unclipped hinge w; goldens bit-equal; hinge moments: 17 of 153 values moved, max P39 rudder +63 % magnitude); main a8f18f28. Closed #1535, #1543 (installations/design requirements done in 3 steps; plugin tested balance on BRYAN). New: #1559 (AeroBuildup NP depends on xyz_ref), #1555 (inline NACA), #1561 (tapering device rel_chord=1 + stabilator role) - Opus agent running in .worktrees/gh-1561. Waiting for maintainer: (1) drop AeroBuildup as tailless NP world (recommended; #1559 closes with it), (2) allow up to 3 aero runs in parallel locally (measured ~2.4 GB per run, 18 GB Mac), (3) remove .worktrees/gh-1540. Next for the goal: first end-to-end slice with one concrete design; powertrain needs all five motor fields (plan models only have kv); battery sizing not built.
- 2026-12-25 02:20 UTC: merged PR #1562 (#1561 closed: hinge moment for devices tapering to zero chord and for stabilator; no hinge refusal left in the fleet: elevator 37, rudder 29, aileron 27, flap 6); CI aero run 51680373747 all 8 aero shards green (longest 3h24), rest red only #1517; canon checks current; main f68b1572. No agent running. Waiting for maintainer: (1) drop AeroBuildup as tailless NP world (#1559 closes with it), (2) allow up to 3 parallel local aero runs, (3) remove .worktrees/gh-1540. Not done: navigator artifact Ug4qzVd18urMGz6fan9qhw republish (pending since 2026-12-08). Open tickets: #1555 (inline NACA), #1552 (db locked), #1559. Next for the goal: first end-to-end slice with one concrete design; powertrain needs complete motor data; battery sizing; torsion, tail loads, landing impact; tailless trim condition; MINI_FUNTANA #1373, AERONCA_CHAMP #1423; A4-A6 and epic #1448 closure; ledger PR.
- 2026-12-25 04:xx UTC: merged PR #1563 (#1552 closed: background recompute/retrim no longer hold the SQLite write lock; recompute no longer atomic, marker recompute_incomplete written but read by nobody; known gap: OP stuck COMPUTING after a process kill, no startup recovery, no ticket) and PR #1564 (#1555 closed: get_geometry inlines NACA designations); main updated. No agent running. Powertrain research done: canon Q-PT-6 decided route A / defaults (cell voltage by chemistry, eta 0.75, I0=0) but kernel implements route B for complete data only, canon remark 'awaiting the maintainer's decision (gh-1397)'; 0 of 91 library motors compute, 45 have rm; asked maintainer: build the decided design fully (recommended) / only the simple defaults / leave. Waiting for maintainer on: powertrain variant, first end-to-end design, AeroBuildup tailless world (#1559), parallel local aero runs, .worktrees/gh-1540, ticket for stuck COMPUTING. Open: #1559, #1517, #1511, navigator artifact republish, A4-A6, epic #1448 closure, ledger PR.
