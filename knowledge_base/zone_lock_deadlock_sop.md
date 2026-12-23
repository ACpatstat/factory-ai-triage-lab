# SOP-07: Traffic Zone-Lock & Deadlock Resolution (ZONE-A / ZONE-B)

## Scope
Applies to all Sonic T3L2 robots traversing single-lane shared intersections, narrow kitting aisles, and pass-through transfer zones (`ZONE-A`, `ZONE-B`, `CELL-01..04`) managed by the Fleet Traffic Controller.

## Priority Yield & Mutex Rules
1. Only one T3L2 robot may hold an exclusive mutex on `ZONE-A` or `ZONE-B` at any time.
2. **Priority Yield Order:** Loaded robots (`deckOccupied=true`) have priority over empty robots. Between two loaded robots, `SEV-1` / urgent line-side kitting orders have priority; on a tie, the lower robot ID (e.g., `T3L2-07`) yields to the nearest passing bay.
3. A robot holding a zone lock must refresh its VDA 5050 lease every 2 seconds; locks from offline robots must NEVER be forcefully cleared without physical zone verification.

## Fault Codes & Root Causes
- **ZLK-701 (Zone Lock Contention > 20s):** Robot queued outside `ZONE-A` or `ZONE-B` waiting > 20s for a higher-priority robot to clear the intersection.
- **ZLK-704 (Mutual Deadlock Across ZONE-A / ZONE-B):** Two or more T3L2 robots entered opposing ends of a single-lane corridor or circularly wait on `ZONE-A` and `ZONE-B` locks for > 45s without automatic backout.
- **ZLK-709 (Stale Zone Mutex Held by Offline Robot):** A disconnected or E-stopped robot still holds an active zone mutex, blocking all downstream fleet traffic.

## Recommended Actions & Escalation
- **ZLK-701:** Hold at zone boundary; Fleet Manager automatically routes the lower-priority robot to the nearest passing bay. No human escalation required unless wait exceeds 2 minutes.
- **ZLK-704:** Freeze conflicting edge releases, attempt single-robot reverse backout to nearest passing bay; if deadlock persists > 45s, **requires human escalation** (AMR Fleet Operator) to manually jog one robot clear and reset zone locks.
- **ZLK-709:** Do NOT auto-release a stale mutex while the holding robot is offline. **Requires human escalation** (Floor Supervisor / AMR Operator) to visually confirm `ZONE-A`/`ZONE-B` is clear before issuing Fleet Manager mutex release.
