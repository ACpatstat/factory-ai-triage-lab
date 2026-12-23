# SOP-05: WMS Inventory Reconciliation & Sensor Mismatch SOP

## Scope
Governs discrepancy handling between the Warehouse Management System (WMS) ledger, Fleet Manager state, and physical T3L2 deck sensors (photo-eye + UHF RFID reader).

## Fault Codes & Root Causes
- **WMS-301 (Orphaned Physical Load):** Deck photo-eye reads `OCCUPIED (1)`, but WMS ledger shows `NULL / NO_ACTIVE_LPN` for that robot. Usually caused by manual operator placement or failed bind transaction.
- **WMS-304 (RFID vs. Photo-Eye Mismatch):** Photo-eye detects container on deck, but UHF RFID reader returns `NO_READ` or corrupt EPC tag (damaged label, metal shielding on adjacent tote, or unlabelled container).
- **WMS-309 (Duplicate LPN Binding):** Same LPN (e.g., `LPN-1009-B1OF3`) is bound simultaneously to two different T3L2 units or active in both a rack location and a moving AMR.

## Recommended Actions & Escalation
- **WMS-304:** Execute automated 3-retry `SCAN_LPN_RFID` sweep with 2-second dwell. If RFID still fails, route robot to `HOLD-01` for manual barcode scan (**requires human escalation**).
- **WMS-301:** Never auto-delete or fabricate a WMS ledger entry. Quarantine robot at `HOLD-01` and **escalate to Inventory Control** for physical LPN verification and ledger binding.
- **WMS-309:** Freeze both robots' active drop-off transactions immediately to prevent double-consumption in ERP. **Requires human escalation** (WMS Administrator / Inventory Control) to audit and release the stale binding.
