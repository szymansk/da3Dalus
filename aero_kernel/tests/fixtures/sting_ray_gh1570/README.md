# STING_RAY documents of gh-1570 (test input, not fleet copies)

Two exports of STING_RAY (RCM 363) by the digitising team, private repository
`szymansk/da3Dalus-plugins`, branch `claude/plan-models-1798124011`, path
`data/plan-models/import/modelle/sting_ray_rcm_363/`, copied unchanged:

| file | commit | SHA-256 |
|---|---|---|
| `d65931a.flugzeug.json` | `d65931a` | `0e200df4bea1a268356407216167bede8fe86d7677b2fc15b515e39eab3fe675` |
| `d657dba.flugzeug.json` | `d657dba` | `1263ecb8ba1a232cc01e2ad5f430a5fb5839ed9b8df8d1b618e93fb15d29ff0e` |

The two differ only in the root section (`xyz_le` x 0.317024 / 0.317008 m, chord 0.31284 /
0.313055 m). The three `.dat` files are the airfoils of both commits (blob-identical in
`components/airfoils/`); a document's airfoil paths are resolved by file name, as for the
reference fleet. With the start of the best-glide problem off the lift balance, `minimum-drag-speed`
of `d65931a` ended in IPOPT's `Infeasible_Problem_Detected` while `d657dba` converged (gh-1570,
`test_minimum_drag_speed_start.py`). The fleet's STING_RAY copy is a separate document
(`aero_kernel/reference/sting_ray/`).
