# SOP-03: Sonic T3L2 LiDAR Safety Fields & Navigation Recovery

## Scope
Covers navigation, obstacle avoidance, and localization on Sonic T3L2 units equipped with dual SICK microScan3 safety LiDAR scanners and AMCL reflector localization.

## Fault Codes & Root Causes
- **NAV-201 (Protective Field Trip):** Personnel, pallet jack, or stray tote entered the 1.2m protective LiDAR zone. Robot executes controlled category-1 stop.
- **NAV-204 (Emergency Safety Field / Bumper Trip):** Hard intrusion inside 0.35m emergency field or physical bumper contact. Safety PLC latches drive enable OFF.
- **NAV-301 (Corridor Blockage / A* Reroute Timeout):** Primary aisle blocked for > 30 seconds; A* planner cannot find a valid alternate corridor within path cost limits.
- **NAV-308 (Localization Drift / AMCL Covariance High):** Pose covariance exceeds 0.15m (or 0.30m critical threshold) due to occluded reflectors, wet floor wheel slip, or unmapped rack changes.

## Recommended Actions & Escalation
- **NAV-201:** Wait 5 seconds for protective field to clear; auto-resume mission if clear. No human escalation required for transient trips.
- **NAV-301:** Trigger automatic A* alternate corridor reroute via Fleet Manager. Escalate only if all alternate aisles are blocked > 5 minutes.
- **NAV-204:** Safety latch requires physical area inspection and manual reset button press on T3L2 chassis. **Requires human escalation**.
- **NAV-308:** Pause motion immediately to prevent collision. If covariance is 0.15m–0.30m, execute slow-speed fiducial re-localization at nearest QR/reflector tag. If covariance > 0.30m, halt robot and **escalate to AMR Fleet Engineer**.
