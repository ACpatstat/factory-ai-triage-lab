# SOP-11: 12-Hour Shift Handover Audit & HOLD-01 Queue Clearance

## Scope
Mandatory handover protocol between Day Shift (06:00–18:00 CST) and Night Shift (18:00–06:00 CST) AMR Fleet Operators and Shift Leads.

## Handover Audit Checklist
1. **HOLD-01 Reconciliation Queue:** All quarantined totes at `HOLD-01` (Ghost Loads, RFID `NO_READ`, duplicate LPNs) MUST be physically verified and reconciled in WMS before shift sign-off.
2. **Fleet SoC Readiness:** Average active T3L2 fleet State of Charge must be **>= 40%** at handover so the incoming shift can launch peak kitting waves without charging bottlenecks.
3. **Digital Sign-Off:** Outgoing and incoming Shift Leads must sign the 12-hour handover log noting open Andon tickets, offline docks, and maintenance holds.

## Fault Codes & Root Causes
- **SHF-210 (Open WMS Reconciliation Queue Not Cleared at Shift Change):** One or more unresolved totes remain at `HOLD-01` with pending `VDA-409` / `WMS-301` discrepancies past handover cutoff.
- **SHF-214 (Fleet Handover SoC Audit Below 40% Minimum):** Active T3L2 fleet average SoC dropped below 40% at shift transition due to deferred opportunity charging.
- **SHF-218 (Incomplete 12-Hour Handover Checklist Sign-Off):** Outgoing shift closed without completing digital handover sign-off or documenting open advisory notes.

## Recommended Actions & Escalation
- **SHF-210:** Block shift sign-off clearance until outgoing and incoming Shift Leads physically count and reconcile every `HOLD-01` tote in WMS. **Requires human escalation** (Shift Lead / Inventory Control).
- **SHF-214:** Automatically stagger lowest-SoC idle robots into `CHG-01..04` docks and throttle non-urgent waves until fleet average SoC exceeds 45%. No emergency escalation required.
- **SHF-218:** Prompt outgoing Shift Lead via dashboard to complete digital handover sign-off and attach open Andon summary. No safety escalation required.
