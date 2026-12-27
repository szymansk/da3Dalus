---
canon: cruise-speed-target
kind: quantity
symbol: V_cruise,target
unit: m/s
role: target
tags:
  - canon/quantity
  - module/envelope-targets
  - role/target
type: scalar
data: app:Goals.cruise_speed_mps

positive: true
---

# Cruise-speed target · `V_cruise,target`

Mission requirement (mostly UAV): the speed the aircraft must cruise at. Optional. Replaces the former generic `cruise-speed`, which was a substitution (`V_cruise := V_md`).

**Unit.** `m/s`

**Used by.** [[aileron-deflection-required]] · [[cruise-target-performance]] · [[roll-rate-cruise-target]] · [[elevator-trim]]
