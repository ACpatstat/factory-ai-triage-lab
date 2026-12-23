# SOP-02: PLC Conveyor Handshake & Transfer Timeout Recovery

## Scope
Applies to automated roller-deck and lift-deck handoffs between Sonic T3L2 AMRs and fixed plant conveyor PLCs (Allen-Bradley / Siemens PROFINET cells at `PICK-*`, `DROP-*`, `CONV-*`).

## Standard 4-Wire Handshake Sequence
1. AMR arrives and verifies `INTERLOCK_OK == 1` and `LIGHT_CURTAIN_CLEAR == 1`.
2. AMR checks `WAIT_PLC_READY` (`PLC_READY == 1`, timeout: 10 seconds).
3. AMR asserts `SEND_TRANSFER_REQ` (`TRANSFER_REQ = 1`) and starts roller transfer only after PLC confirms ready.
4. AMR monitors `WAIT_TRANSFER_ACK` (`TRANSFER_ACK == 1`, timeout: 15 seconds).
5. Only after `TRANSFER_ACK == 1` may the AMR call `RELEASE_LOAD_ON_ACK` and clear `loads[]`.

## Fault Codes & Root Causes
- **PLC-502 (PLC_READY Timeout > 10s):** Downstream conveyor zone is full, upstream photo-eye is blocked, or PLC cell is in Manual/Stopped mode.
- **PLC-504 (TRANSFER_ACK Timeout > 15s):** Roller transfer started or requested, but PLC never asserted `TRANSFER_ACK`. Common causes: stalled conveyor motor, slipped tote, or PROFINET packet drop.
- **PLC-509 (Safety Interlock / Light Curtain Trip):** `INTERLOCK_OK == 0` or `LIGHT_CURTAIN_CLEAR == 0` during active transfer.

## Recommended Actions & Escalation
- **PLC-502:** Hold at docking point, do not force transfer, retry `WAIT_PLC_READY` once after 10 seconds; escalate if zone remains blocked.
- **PLC-504:** Halt roller deck immediately, keep `boundLoadId` locked (do NOT call `RELEASE_LOAD_ON_ACK`), verify tote position, and **escalate to Controls Tech** if retry fails.
- **PLC-509:** Immediate E-stop / transfer halt. Never auto-reset a safety interlock; **requires human escalation** (Controls Tech / Safety Lead) to inspect cell and reset light curtain.
