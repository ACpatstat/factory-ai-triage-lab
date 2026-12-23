# SOP-08: Sonic T3L2 Top-Module Actuators (Lift-Deck, Powered Roller & Tugger Hitch)

## Scope
Covers fault recovery for Sonic T3L2 swappable top modules: electric scissor **Lift-Deck**, **Powered Roller Conveyor**, and **Tugger Hitch** tow-cart coupling.

## Actuator & Sensor Safeguards
1. Lift-Deck strokes must confirm both `LIFT_UP_LIMIT` and `LIFT_DOWN_LIMIT` proximity switches within 6.0 seconds.
2. Powered Roller motors trip overcurrent protection above **8.5A** to prevent belt damage or crushed totes. Never jog rollers blindly while a tote is skewed.
3. Tugger Hitch tow-cart missions require `HITCH_PIN_LOCKED=1` and `CART_PRESENT=1` continuously; moving with an unlatched tow cart is a **SEV-1** safety violation.

## Fault Codes & Root Causes
- **TOP-801 (Lift-Deck Limit Switch Timeout):** Lift-Deck failed to reach `LIFT_UP_LIMIT` or `LIFT_DOWN_LIMIT` within 6.0s due to sticky actuator, low hydraulic/electric bus voltage, or misaligned rack pin.
- **TOP-804 (Powered Roller Jam / Motor Overcurrent > 8.5A):** Tote skewed on roller deck, debris caught in belt, or side-guide binding caused roller motor current to exceed 8.5A.
- **TOP-808 (Tugger Hitch Pin Sensor Mismatch / Unlatched Tow Cart):** `HITCH_PIN_LOCKED=0` while tow mission is active or cart coupling sensor disagrees with pin state.

## Recommended Actions & Escalation
- **TOP-801:** Lower Lift-Deck to home position, cycle limit switch verification once, and re-attempt stroke. If second attempt fails, route empty robot to maintenance bay; no immediate safety escalation if single retry succeeds.
- **TOP-804:** Halt roller motor immediately and keep `boundLoadId` locked in WMS. **Requires human escalation** (Maintenance / Line Operator) to clear skewed tote or debris, verify photo-eye alignment, and reset roller drive.
- **TOP-808:** Trigger immediate **SEV-1** emergency halt. Never resume motion with an unlatched tugger hitch. **Requires human escalation** (Floor Lead / Safety Operator) to physically inspect coupling pin and re-latch cart.
