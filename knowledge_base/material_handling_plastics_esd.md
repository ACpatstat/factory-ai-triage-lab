# SOP-06: Material Handling Rules — Plastics, ESD Electronics & QPC Limits

## Scope
Covers container compatibility, ESD protection, weight envelopes, and Quantity Per Container (QPC) rules for the 12-part plant catalog (Plastics, Metals, Electronics/ESD, Elastomers, Thermal).

## Material & Container Compliance Rules
1. **Plastics Parts** (`PN-1001` ABS Sensor Housings, `PN-1003` PA66 Nylon Busbar Clips, `PN-1005` PP Cable Channels, `PN-1011` PC Trim Bezels): Ship in standard recyclable polypropylene KLT totes (`KLT-4314`, max bin weight **25.0 kg**).
2. **ESD-Sensitive Electronics** (`PN-1004` Servo Drive Harnesses, `PN-1008` Safety E-Stop Relays, `PN-1009` Battery Cell Modules): MUST ship exclusively in conductive black ESD bins (`ESD-BIN-C`, max bin weight **15.0 kg**) with grounded deck mat verification.
3. **QPC Bin Limit:** Standard line-side kitting orders must split cleanly into **1 to 3 bins** (`ceil(orderQty / qpc) <= 3`). Orders exceeding 3 bins require wave splitting.

## Fault Codes & Root Causes
- **MAT-601 (ESD Container Violation):** An `esdSensitive=true` part was scanned or loaded into a non-conductive standard plastic KLT tote instead of `ESD-BIN-C`.
- **MAT-604 (Bin Overweight Limit Exceeded):** Calculated `binWeightKg` exceeds 25.0 kg (standard KLT) or 15.0 kg (ESD bin), risking lift-deck actuator overload or ergonomic injury.
- **MAT-608 (QPC Bin Count Overflow > 3 Bins):** Order quantity / QPC yields 4 or more bins, exceeding single-wave T3L2 kitting capacity.

## Recommended Actions & Escalation
- **MAT-601:** Block dispatch immediately. Do not transport ESD electronics in standard plastic KLT totes. **Requires human escalation** (Quality / Line-Side Kitting Lead) to repack into conductive `ESD-BIN-C` and inspect for static damage.
- **MAT-604:** Reject mission dispatch, reduce per-bin piece count / adjust QPC, and re-weigh container before re-dispatch. **Requires human escalation** if physical tote is already loaded on deck.
- **MAT-608:** Automatically split order into multiple waves of <= 3 bins each, or adjust QPC in WMS before dispatch. No safety escalation required if caught pre-dispatch.
