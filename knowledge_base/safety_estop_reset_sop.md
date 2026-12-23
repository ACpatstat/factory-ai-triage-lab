# SOP-12: E-Stop, Safety Scanner Latch Reset & LOTO Verification

## Scope
Mandatory safety recovery procedure for physical **E-Stop mushroom buttons**, dual-channel **OSSD safety laser scanner latches**, and **Lockout/Tagout (LOTO)** verification on Sonic T3L2 robots and automated cells.

## Zero-Tolerance Safety Rules
1. **Never Remote-Reset an E-Stop:** Physical E-Stop circuits (`ESTOP_CH1/CH2=OPEN`) must ALWAYS be inspected in person before resetting.
2. **OSSD Dual-Channel Integrity:** A discrepancy between safety scanner OSSD Channel A and Channel B indicates wiring fault, dirty optics, or relay weld — drives remain latched OFF.
3. **LOTO Verification:** Before clearing a maintenance safety latch or re-energizing a cell, verify zero-energy state and confirm all personal LOTO locks and tags are removed by their owning technician.

## Fault Codes & Root Causes
- **SAF-310 (Physical E-Stop Mushroom Pressed / Dual-Channel Circuit Open):** Operator or technician depressed chassis or cell E-Stop button, opening safety contactors.
- **SAF-314 (Safety Scanner Latch Fault / OSSD Channel Discrepancy):** Dual-channel OSSD mismatch or safety PLC latch fault locked drive enable OFF.
- **SAF-318 (LOTO Verification Required Before Cell Re-Entry / Reset):** Maintenance lock or LOTO interlock flag active; cell cannot be re-energized without authorized LOTO clearance.

## Recommended Actions & Escalation
- **SAF-310:** Keep robot and cell halted (**SEV-1**). Perform physical zone sweep for personnel/hazards, twist-release E-Stop mushroom, and press blue Reset pushbutton only after clearance. **Requires human escalation** (Safety Lead / Floor Operator).
- **SAF-314:** Do NOT bypass OSSD safety relay. Apply LOTO, inspect safety scanner lens and dual-channel wiring, and **require human escalation** (Controls / EHS Technician) for certified reset.
- **SAF-318:** Enforce zero-energy LOTO checklist (**SEV-1**); confirm every personal lock/tag is accounted for and removed by authorized technician before clearing safety PLC latch. **Requires human escalation** (EHS / Maintenance Lead).
