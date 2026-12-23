# SOP-10: ISA-18.2 Andon Alarm Management & Escalation Tiers

## Scope
Standardizes alarm prioritization, Mean Time to Repair (MTTR) SLAs, flood suppression, and Controls Engineer paging across all AMR cells and conveyor lines per **ISA-18.2**.

## ISA-18.2 Priority Tiers & MTTR Targets
1. **Priority 1 (Critical / SEV-1):** Safety, E-Stop, fire/thermal, or full line stoppage. Acknowledge within **2 min**, MTTR target **< 5 min**. Auto-pages on-call Controls Engineer.
2. **Priority 2 (High / SEV-2):** Single-cell halt, PLC handshake failure, or WMS ledger lock. Acknowledge within **5 min**, MTTR target **< 15 min**.
3. **Priority 3 (Advisory / SEV-3):** Preventive warnings, low-priority retries, or chattering diagnostics. Target resolution **< 60 min**.
4. **Alarm Flood Rule:** More than **10 alarms in 10 minutes** from one cell constitutes an ISA-18.2 alarm flood and requires root-cause shelving to prevent operator fatigue.

## Fault Codes & Root Causes
- **AND-110 (ISA-18.2 Priority-1 Andon Breach / MTTR SLA Exceeded > 5 min):** Critical cell or safety alarm remained unresolved past the 5-minute Priority-1 MTTR SLA.
- **AND-114 (Alarm Flood Detected > 10 Alarms / 10 min):** Chattering photo-eye, flapping PROFINET link, or cascading conveyor faults flooded the Andon board.
- **AND-118 (Stale Unacknowledged Priority-3 Advisory > 60 min):** Low-severity advisory alarm sat unacknowledged on the shift dashboard past 60 minutes.

## Recommended Actions & Escalation
- **AND-110:** Escalate immediately as **SEV-1** — page on-call Controls Engineer and Area Manager, freeze affected cell dispatch, and record Andon incident timestamp. **Requires human escalation**.
- **AND-114:** Activate ISA-18.2 alarm flood suppression shelf for secondary chattering alarms, isolate primary root-cause sensor/node, and **require human escalation** (Controls Lead) to repair chattering hardware.
- **AND-118:** Send automated reminder to Shift Lead dashboard and queue advisory for review during next shift audit. No emergency human escalation required.
