# SOP-09: Industrial Wi-Fi Roaming Handover & VDA 5050 Reconnection

## Scope
Applies to Sonic T3L2 fleet wireless connectivity across 5GHz industrial access points (`AP-101` through `AP-124`) and VDA 5050 MQTT broker session continuity.

## Roaming & Heartbeat Standards
1. Fast BSS transition (802.11r) roaming handover between adjacent APs must complete in **< 500ms** with signal strength **RSSI >= -70 dBm**.
2. VDA 5050 MQTT heartbeat interval is 1.0s; a gap **> 5.0s** triggers safe-lane pause until broker connectivity is restored.
3. Upon MQTT reconnect, the robot MUST publish a full `state` message containing `lastNodeId`, `orderId`, and `loads[]` before accepting any new `orderUpdateId`.

## Fault Codes & Root Causes
- **WIF-901 (AP Roaming Handover Latency > 800ms / Weak RSSI < -75 dBm):** Transient wireless roam delay near steel racking or aisle transition; trajectory buffer remains intact.
- **WIF-904 (VDA 5050 Heartbeat Timeout > 5s / MQTT Broker Disconnect):** Robot lost MQTT broker session during AP handover and paused in safe lane awaiting reconnection.
- **WIF-908 (Persistent Roaming Drop / Split-Brain Order State):** Robot reconnected with a mismatched `orderUpdateId`, stale `lastNodeId`, or diverging `loads[]` state after repeated AP drops.

## Recommended Actions & Escalation
- **WIF-901:** Log roaming telemetry (AP MAC, RSSI, latency) and continue buffered trajectory; flag OT Network team only if > 3 events/hour on the same AP. No immediate human escalation required.
- **WIF-904:** Hold position in safe lane, execute automated MQTT reconnect with exponential backoff, and republish full VDA 5050 `state` + `loads[]` snapshot before resuming. No human escalation if reconnect succeeds within 30s.
- **WIF-908:** Freeze active order execution immediately to prevent duplicate moves or Ghost Loads. **Requires human escalation** (OT Network / AMR Fleet Engineer) to reconcile `lastNodeId` and `loads[]` with Fleet Controller and inspect faulty AP.
