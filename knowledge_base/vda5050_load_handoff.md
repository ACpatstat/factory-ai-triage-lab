# SOP-01: VDA 5050 Load Handoff & Ghost Load Prevention

## Scope
Applies to all Sonic T3L2 autonomous mobile robots (T3L2-07 through T3L2-31) executing pick-and-drop workflows under VDA 5050 v2.0 fleet orchestration.

## Core VDA 5050 Load State Rules
1. Every carried container MUST be represented in the telemetry `loads[]` array with a non-empty `loadId` (LPN), `loadType`, and `loadPosition`.
2. Before lifting or departing a pick station, the workflow MUST execute `SCAN_LPN_RFID` followed by `BIND_LOAD_TO_LEDGER` so `boundLoadId` matches `wmsLedgerLoadId`.
3. Never call `CLEAR_LOAD_LOCAL` before reaching the drop station and receiving confirmed release. Premature local clearing creates a Ghost Load where the physical deck photo-eye remains TRUE while the fleet controller reports an empty deck.

## Fault Codes & Root Causes
- **VDA-401 (Missing loadId in loads[]):** Robot departed pick station with `deckOccupied=true` but `loads[]` is empty because `SCAN_LPN_RFID` or `BIND_LOAD_TO_LEDGER` was skipped.
- **VDA-409 (Ghost Load / Ledger Desync):** Physical load exists on the T3L2 deck or drop conveyor, but WMS ledger and VDA 5050 `loads[]` disagree (e.g., load dropped without `RELEASE_LOAD_ON_ACK` or cleared mid-transit after Wi-Fi reconnect).
- **VDA-412 (Premature CLEAR_LOAD_LOCAL):** Workflow cleared `boundLoadId` prior to `LIFT_DOWN` at the target drop station.

## Recommended Actions & Escalation
- For **VDA-401** or **VDA-412**: Pause active order, run `SCAN_LPN_RFID` on deck, and re-bind via `BIND_LOAD_TO_LEDGER` if LPN is valid.
- For **VDA-409 (Ghost Load)**: Lock robot at current station or route to `HOLD-01`. Do NOT dispatch a new mission until WMS ledger and physical deck are reconciled. **Requires human escalation** (Floor Supervisor / Inventory Control) whenever physical verification is needed.
