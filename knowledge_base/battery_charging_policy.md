# SOP-04: Battery Management & Auto-Charging Policy

## Scope
Applies to Sonic T3L2 48V LiFePO4 traction battery packs and automated opportunity charging docks (`CHG-01` through `CHG-04`).

## State-of-Charge (SoC) Thresholds
- **Opportunity Charge (< 35% SoC — BAT-101):** Fleet Manager queues robot for charging between missions when idle.
- **Mandatory Charge (< 20% SoC — BAT-102):** Preempts low-priority missions; robot finishes current drop-off and routes immediately to nearest open `CHG-*` dock.
- **Critical Shutdown (< 10% SoC — BAT-105):** Robot halts in safe lane to prevent deep-discharge cell damage. Cannot self-recover without tow or swap.

## Charging Dock & Thermal Fault Codes
- **BAT-203 (Charger Contact Misalignment):** Docking completed but charge current < 1.0A after 15 seconds due to misaligned spring contacts or floor debris.
- **BAT-207 (Battery Cell Over-Temperature > 55°C):** BMS reports cell temperature exceeding 55°C or thermal gradient > 8°C.

## Recommended Actions & Escalation
- **BAT-101 / BAT-102:** Route robot to open charging dock (`CHG-01..04`) automatically. No human escalation required unless all docks are faulted.
- **BAT-203:** Undock 0.5m, re-align on dock fiducial, and retry docking up to 2 times. If current remains < 1.0A, mark dock offline and **escalate to Maintenance Tech**.
- **BAT-105:** Dispatch floor operator for manual recovery/tow to charging bay. **Requires human escalation**.
- **BAT-207:** Immediate charging abort and contactor disconnect. Isolate robot in ventilated zone and **escalate immediately (SEV-1) to Maintenance / EHS**.
