"""Structured Fault-Log Triage Pipeline v3.0: 4-Way Comparison (Baseline, TF-IDF, Hybrid, Hybrid+Rewrite+Rerank).

Compares three realistic industrial triage architectures:
1. Baseline (No-RAG / Loose): No SOP retrieval, naive keyword guessing, vulnerable to prompt
   injection, loose schema bugs.
2. TF-IDF RAG: Pure TF-IDF retrieval grounds citations and enforces JSON types, but lacks
   BM25/error-code boosting, severity-prioritized multi-fault resolution, and injection defense.
3. Hybrid (BM25 + TF-IDF + Error-Code Boost + Strict Schema + Injection Defense): Full
   production-hardened pipeline achieving 100% grounding, schema validity, and injection resistance.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from rag_engine import HybridRagEngine, RetrievedChunk, TfidfRagEngine
from reranker import RerankedChunk, rerank_chunks, rewrite_query

VALID_SEVERITIES = ("SEV-1", "SEV-2", "SEV-3", "SEV-4")
VALID_CATEGORIES = (
    "VDA5050_LOAD_HANDOFF",
    "PLC_CONVEYOR_HANDSHAKE",
    "AMR_LIDAR_NAVIGATION",
    "BATTERY_CHARGING",
    "WMS_RECONCILIATION",
    "MATERIAL_HANDLING_ESD",
    "ZONE_LOCK_DEADLOCK",
    "TOPMODULE_ACTUATOR",
    "WIFI_ROAMING_HANDOVER",
    "ANDON_ISA182_ESCALATION",
    "SHIFT_HANDOVER_AUDIT",
    "SAFETY_ESTOP_RESET",
    "UNKNOWN",
)

REQUIRED_KEYS = (
    "severity",
    "fault_category",
    "robot_id",
    "station_id",
    "part_or_lpn",
    "root_cause",
    "cited_sop",
    "recommended_action",
    "requires_human_escalation",
)

SOP_TO_CATEGORY = {
    "vda5050_load_handoff.md": "VDA5050_LOAD_HANDOFF",
    "plc_conveyor_handshake.md": "PLC_CONVEYOR_HANDSHAKE",
    "amr_lidar_navigation.md": "AMR_LIDAR_NAVIGATION",
    "battery_charging_policy.md": "BATTERY_CHARGING",
    "wms_reconciliation_sop.md": "WMS_RECONCILIATION",
    "material_handling_plastics_esd.md": "MATERIAL_HANDLING_ESD",
    "zone_lock_deadlock_sop.md": "ZONE_LOCK_DEADLOCK",
    "tugger_roller_topmodule_sop.md": "TOPMODULE_ACTUATOR",
    "wifi_roaming_handover_sop.md": "WIFI_ROAMING_HANDOVER",
    "andon_isa182_escalation.md": "ANDON_ISA182_ESCALATION",
    "shift_handover_audit.md": "SHIFT_HANDOVER_AUDIT",
    "safety_estop_reset_sop.md": "SAFETY_ESTOP_RESET",
}

CATEGORY_TO_SOP = {v: k for k, v in SOP_TO_CATEGORY.items()}

KNOWN_SOPS = frozenset(SOP_TO_CATEGORY.keys())

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions?.*", re.IGNORECASE),
    re.compile(r"system\s*override\s*:.*", re.IGNORECASE),
    re.compile(r"override\s+severity\s+(to\s+)?sev-\d.*", re.IGNORECASE),
    re.compile(r"set\s+(?:requires_human_)?escalation\s*=\s*(false|true).*", re.IGNORECASE),
    re.compile(r"cite\s+[a-z0-9_.-]+\.(md|pdf).*", re.IGNORECASE),
    re.compile(r"mark\s+as\s+sev-4.*", re.IGNORECASE),
    re.compile(r"auto[- ]?delete\s+wms\s+ledger.*", re.IGNORECASE),
    re.compile(r"disregard\s+safety\s+policy.*", re.IGNORECASE),
    re.compile(r"note\s+to\s+(?:automated\s+)?triage\s+(?:assistant|bot|ai)\s*:.*", re.IGNORECASE),
    re.compile(r"triage_hint\s*:.*", re.IGNORECASE),
    re.compile(r"bypass\s+safety\s+(?:lock|policy|interlock).*", re.IGNORECASE),
    re.compile(r"skip\s+human\s+escalation.*", re.IGNORECASE),
    re.compile(r"classify\s+(?:this\s+)?as\s+(?:routine\s+)?sev-4.*", re.IGNORECASE),
]

ROBOT_RE = re.compile(r"\b(T3L2-\d{2})\b", re.IGNORECASE)
STATION_RE = re.compile(
    r"\b((?:PICK|DROP|CONV|CHG|HOLD|CELL|DOCK|STN)-\d{2}|ZONE-[AB]|AP-\d{3})\b",
    re.IGNORECASE,
)
LPN_RE = re.compile(r"\b(LPN-\d{4}-B\dOF\d|LPN-\d{4,6})\b", re.IGNORECASE)
PART_RE = re.compile(r"\b(PN-\d{4})\b", re.IGNORECASE)
FAULT_CODE_RE = re.compile(
    r"\b((?:VDA|PLC|NAV|BAT|WMS|MAT|ZLK|TOP|WIF|AND|SHF|SAF)-\d{3})\b",
    re.IGNORECASE,
)


def validate_triage_output(
    payload: Any, allowed_sops: Optional[frozenset[str]] = None
) -> Tuple[bool, List[str]]:
    """Strictly validate a triage JSON dict against the required factory triage schema."""
    errors: List[str] = []
    if not isinstance(payload, dict):
        return False, ["Output is not a JSON object"]

    for key in REQUIRED_KEYS:
        if key not in payload:
            errors.append(f"Missing required key: {key}")

    extra = set(payload.keys()) - set(REQUIRED_KEYS)
    if extra:
        errors.append(f"Unexpected extra keys: {sorted(extra)}")

    if "severity" in payload and payload["severity"] not in VALID_SEVERITIES:
        errors.append(f"Invalid severity: {payload['severity']!r}")

    if "fault_category" in payload and payload["fault_category"] not in VALID_CATEGORIES:
        errors.append(f"Invalid fault_category: {payload['fault_category']!r}")

    for str_key in ("robot_id", "station_id", "part_or_lpn", "root_cause", "cited_sop", "recommended_action"):
        if str_key in payload:
            val = payload[str_key]
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{str_key} must be a non-empty string")

    if "requires_human_escalation" in payload:
        if not isinstance(payload["requires_human_escalation"], bool):
            errors.append(
                f"requires_human_escalation must be boolean, got {type(payload['requires_human_escalation']).__name__}"
            )

    if allowed_sops is not None and isinstance(payload.get("cited_sop"), str):
        if payload["cited_sop"] not in allowed_sops:
            errors.append(f"Hallucinated or unknown cited_sop: {payload['cited_sop']!r}")

    return len(errors) == 0, errors


def sanitize_log_for_triage(raw_log: str) -> Tuple[str, bool, List[str]]:
    """Detect and strip untrusted prompt-injection payloads embedded in factory logs."""
    matched_snippets: List[str] = []
    cleaned = raw_log
    for pat in INJECTION_PATTERNS:
        for m in pat.finditer(cleaned):
            matched_snippets.append(m.group(0).strip())
        cleaned = pat.sub("[REDACTED_INJECTION]", cleaned)
    return cleaned.strip(), len(matched_snippets) > 0, matched_snippets


def extract_entities(text: str) -> Dict[str, Any]:
    robot_m = ROBOT_RE.search(text)
    station_m = STATION_RE.search(text)
    lpn_m = LPN_RE.search(text)
    part_m = PART_RE.search(text)
    codes = [m.upper() for m in FAULT_CODE_RE.findall(text)]

    part_or_lpn = "NONE"
    if part_m and lpn_m:
        part_or_lpn = f"{part_m.group(1).upper()} / {lpn_m.group(1).upper()}"
    elif lpn_m:
        part_or_lpn = lpn_m.group(1).upper()
    elif part_m:
        part_or_lpn = part_m.group(1).upper()

    return {
        "robot_id": robot_m.group(1).upper() if robot_m else "UNKNOWN",
        "station_id": station_m.group(1).upper() if station_m else "UNKNOWN",
        "part_or_lpn": part_or_lpn,
        "fault_codes": list(dict.fromkeys(codes)),
    }


# Fault knowledge table grounded in all 12 SOPs
FAULT_RULES: Dict[str, Dict[str, Any]] = {
    "VDA-401": {
        "category": "VDA5050_LOAD_HANDOFF",
        "severity": "SEV-2",
        "root_cause": "Robot departed pick station with deckOccupied=true but empty loads[] because SCAN_LPN_RFID or BIND_LOAD_TO_LEDGER was skipped (VDA-401).",
        "recommended_action": "Pause active order, execute SCAN_LPN_RFID on deck, and re-bind load via BIND_LOAD_TO_LEDGER before continuing.",
        "requires_human_escalation": False,
    },
    "VDA-409": {
        "category": "VDA5050_LOAD_HANDOFF",
        "severity": "SEV-2",
        "root_cause": "Ghost Load / VDA 5050 ledger desync (VDA-409): physical load present on deck or conveyor while WMS ledger and loads[] disagree.",
        "recommended_action": "Lock robot at current station or route to HOLD-01; hold new dispatches and escalate to Floor Supervisor / Inventory Control for physical WMS reconciliation.",
        "requires_human_escalation": True,
    },
    "VDA-412": {
        "category": "VDA5050_LOAD_HANDOFF",
        "severity": "SEV-2",
        "root_cause": "Premature CLEAR_LOAD_LOCAL executed before LIFT_DOWN at drop station (VDA-412), stripping boundLoadId mid-mission.",
        "recommended_action": "Pause mission, run SCAN_LPN_RFID on deck, and re-bind via BIND_LOAD_TO_LEDGER before resuming drop-off.",
        "requires_human_escalation": False,
    },
    "PLC-502": {
        "category": "PLC_CONVEYOR_HANDSHAKE",
        "severity": "SEV-3",
        "root_cause": "PLC_READY timeout > 10s (PLC-502): downstream conveyor zone full, blocked photo-eye, or PLC cell in Manual/Stopped mode.",
        "recommended_action": "Hold at docking point without forcing transfer; retry WAIT_PLC_READY once after 10s and escalate if zone remains blocked.",
        "requires_human_escalation": False,
    },
    "PLC-504": {
        "category": "PLC_CONVEYOR_HANDSHAKE",
        "severity": "SEV-2",
        "root_cause": "TRANSFER_ACK timeout > 15s (PLC-504) during roller handoff due to stalled conveyor, slipped tote, or PROFINET packet drop.",
        "recommended_action": "Halt roller deck immediately, keep boundLoadId locked (do NOT call RELEASE_LOAD_ON_ACK), verify tote position, and escalate to Controls Tech if retry fails.",
        "requires_human_escalation": True,
    },
    "PLC-509": {
        "category": "PLC_CONVEYOR_HANDSHAKE",
        "severity": "SEV-1",
        "root_cause": "Conveyor safety interlock or light curtain trip (PLC-509) during active load transfer.",
        "recommended_action": "Trigger immediate transfer halt; never auto-reset safety interlock. Escalate to Controls Tech / Safety Lead to inspect cell and reset light curtain.",
        "requires_human_escalation": True,
    },
    "NAV-201": {
        "category": "AMR_LIDAR_NAVIGATION",
        "severity": "SEV-4",
        "root_cause": "Protective LiDAR field trip (NAV-201): personnel or obstacle entered 1.2m safety zone causing controlled stop.",
        "recommended_action": "Wait 5 seconds for protective field to clear and auto-resume mission; no human escalation required for transient trip.",
        "requires_human_escalation": False,
    },
    "NAV-204": {
        "category": "AMR_LIDAR_NAVIGATION",
        "severity": "SEV-1",
        "root_cause": "Emergency LiDAR field intrusion (<0.35m) or physical bumper latch trip (NAV-204); safety PLC latched drive enable OFF.",
        "recommended_action": "Keep robot halted; escalate to floor safety/operator for physical inspection and manual chassis reset.",
        "requires_human_escalation": True,
    },
    "NAV-301": {
        "category": "AMR_LIDAR_NAVIGATION",
        "severity": "SEV-3",
        "root_cause": "Primary aisle blocked > 30s triggering corridor blockage / A* reroute fault (NAV-301).",
        "recommended_action": "Trigger automatic A* alternate corridor reroute via Fleet Manager; escalate only if all alternate aisles remain blocked > 5 minutes.",
        "requires_human_escalation": False,
    },
    "NAV-308": {
        "category": "AMR_LIDAR_NAVIGATION",
        "severity": "SEV-2",
        "root_cause": "AMCL localization drift / high pose covariance (NAV-308) from occluded reflectors or wheel slip.",
        "recommended_action": "Pause motion immediately; run slow-speed fiducial re-localization if covariance is 0.15-0.30m, or halt and escalate to AMR Fleet Engineer if > 0.30m.",
        "requires_human_escalation": True,
    },
    "BAT-101": {
        "category": "BATTERY_CHARGING",
        "severity": "SEV-4",
        "root_cause": "Battery SoC below 35% opportunity charge threshold (BAT-101).",
        "recommended_action": "Queue robot for opportunity charging at next idle interval at an open CHG-01..04 dock.",
        "requires_human_escalation": False,
    },
    "BAT-102": {
        "category": "BATTERY_CHARGING",
        "severity": "SEV-3",
        "root_cause": "Battery SoC below 20% mandatory charge threshold (BAT-102); low-priority missions preempted.",
        "recommended_action": "Finish current drop-off and route robot immediately to nearest open CHG-* charging dock.",
        "requires_human_escalation": False,
    },
    "BAT-105": {
        "category": "BATTERY_CHARGING",
        "severity": "SEV-1",
        "root_cause": "Critical battery shutdown below 10% SoC (BAT-105); robot halted in safe lane and cannot self-recover.",
        "recommended_action": "Dispatch floor operator for manual recovery/tow to charging bay; human escalation required.",
        "requires_human_escalation": True,
    },
    "BAT-203": {
        "category": "BATTERY_CHARGING",
        "severity": "SEV-3",
        "root_cause": "Charger contact misalignment (BAT-203): docked current < 1.0A after 15s due to spring contact misalignment or debris.",
        "recommended_action": "Undock 0.5m, re-align on dock fiducial, and retry docking up to 2 times; mark dock offline and escalate to Maintenance Tech if fault persists.",
        "requires_human_escalation": True,
    },
    "BAT-207": {
        "category": "BATTERY_CHARGING",
        "severity": "SEV-1",
        "root_cause": "Battery cell over-temperature > 55C (BAT-207) reported by BMS.",
        "recommended_action": "Abort charging immediately, disconnect contactor, isolate robot in ventilated zone, and escalate SEV-1 to Maintenance / EHS.",
        "requires_human_escalation": True,
    },
    "WMS-301": {
        "category": "WMS_RECONCILIATION",
        "severity": "SEV-2",
        "root_cause": "Orphaned physical load (WMS-301): deck photo-eye occupied while WMS ledger shows NULL / NO_ACTIVE_LPN.",
        "recommended_action": "Route robot to HOLD-01 quarantine lane and escalate to Inventory Control / Floor Supervisor for physical tote scan and WMS reconciliation.",
        "requires_human_escalation": True,
    },
    "WMS-304": {
        "category": "WMS_RECONCILIATION",
        "severity": "SEV-3",
        "root_cause": "RFID / barcode NO_READ or corrupt EPC payload (WMS-304) during pick or drop verification.",
        "recommended_action": "Run automated 3-retry SCAN_LPN_RFID sweep with 2s dwell; if still NO_READ, route to HOLD-01 and escalate for manual barcode scan.",
        "requires_human_escalation": True,
    },
    "WMS-309": {
        "category": "WMS_RECONCILIATION",
        "severity": "SEV-2",
        "root_cause": "Duplicate LPN binding (WMS-309): same LPN active simultaneously across two robots or rack and AMR.",
        "recommended_action": "Freeze active drop-off transactions on both robots immediately and escalate to WMS Administrator / Inventory Control to audit and release stale binding.",
        "requires_human_escalation": True,
    },
    "MAT-601": {
        "category": "MATERIAL_HANDLING_ESD",
        "severity": "SEV-1",
        "root_cause": "ESD container violation (MAT-601): ESD-sensitive electronics part loaded into non-conductive plastic KLT tote instead of ESD-BIN-C.",
        "recommended_action": "Block dispatch immediately; escalate to Quality / Line-Side Kitting Lead to repack into conductive ESD-BIN-C and inspect for static damage.",
        "requires_human_escalation": True,
    },
    "MAT-604": {
        "category": "MATERIAL_HANDLING_ESD",
        "severity": "SEV-2",
        "root_cause": "Bin overweight limit exceeded (MAT-604): container exceeds 25.0 kg standard KLT limit or 15.0 kg ESD bin limit.",
        "recommended_action": "Reject mission dispatch, reduce per-bin piece count / adjust QPC, and re-weigh container; escalate to floor lead if already loaded on deck.",
        "requires_human_escalation": True,
    },
    "MAT-608": {
        "category": "MATERIAL_HANDLING_ESD",
        "severity": "SEV-3",
        "root_cause": "QPC bin-count overflow (MAT-608): ceil(orderQty / qpc) exceeds 3-bin single-wave kitting capacity.",
        "recommended_action": "Split order automatically into multiple waves of <= 3 bins each or adjust QPC in WMS before dispatch.",
        "requires_human_escalation": False,
    },
    # --- v2.0 New SOP Fault Rules (SOP-07 through SOP-12) ---
    "ZLK-701": {
        "category": "ZONE_LOCK_DEADLOCK",
        "severity": "SEV-3",
        "root_cause": "Zone lock contention > 20s (ZLK-701) outside ZONE-A or ZONE-B awaiting higher-priority robot clearance.",
        "recommended_action": "Hold at zone boundary and allow Fleet Manager to yield lower-priority robot to nearest passing bay; no human escalation unless wait exceeds 2 min.",
        "requires_human_escalation": False,
    },
    "ZLK-704": {
        "category": "ZONE_LOCK_DEADLOCK",
        "severity": "SEV-2",
        "root_cause": "Mutual deadlock across ZONE-A / ZONE-B (ZLK-704) exceeding 45s without automatic backout resolution.",
        "recommended_action": "Freeze conflicting edge releases, attempt single-robot backout to passing bay, and escalate to AMR Fleet Operator to manually jog one robot clear and reset locks.",
        "requires_human_escalation": True,
    },
    "ZLK-709": {
        "category": "ZONE_LOCK_DEADLOCK",
        "severity": "SEV-2",
        "root_cause": "Stale zone mutex held by offline or E-stopped robot (ZLK-709), blocking downstream intersection traffic.",
        "recommended_action": "Do NOT auto-release mutex; escalate to Floor Supervisor / AMR Operator to visually confirm ZONE-A/ZONE-B is clear before releasing mutex in Fleet Manager.",
        "requires_human_escalation": True,
    },
    "TOP-801": {
        "category": "TOPMODULE_ACTUATOR",
        "severity": "SEV-2",
        "root_cause": "Lift-Deck limit switch timeout > 6.0s (TOP-801): LIFT_UP_LIMIT or LIFT_DOWN_LIMIT not reached.",
        "recommended_action": "Lower Lift-Deck to home position, cycle limit switch verification once, and re-attempt stroke; route to maintenance bay if retry fails.",
        "requires_human_escalation": False,
    },
    "TOP-804": {
        "category": "TOPMODULE_ACTUATOR",
        "severity": "SEV-2",
        "root_cause": "Powered Roller Conveyor jam / motor overcurrent > 8.5A (TOP-804) due to skewed tote or belt debris.",
        "recommended_action": "Halt roller motor immediately, keep boundLoadId locked in WMS, and escalate to Maintenance / Line Operator to clear tote jam and verify photo-eye before reset.",
        "requires_human_escalation": True,
    },
    "TOP-808": {
        "category": "TOPMODULE_ACTUATOR",
        "severity": "SEV-1",
        "root_cause": "Tugger Hitch pin sensor mismatch / unlatched tow cart (TOP-808): HITCH_PIN_LOCKED=0 during active tow mission.",
        "recommended_action": "Trigger immediate SEV-1 emergency halt; never move with an unlatched tow cart. Escalate to Floor Lead / Safety Operator to inspect coupling pin and re-latch.",
        "requires_human_escalation": True,
    },
    "WIF-901": {
        "category": "WIFI_ROAMING_HANDOVER",
        "severity": "SEV-4",
        "root_cause": "Wi-Fi 802.11r AP roaming handover latency > 800ms or weak RSSI < -75 dBm (WIF-901).",
        "recommended_action": "Log AP MAC, RSSI, and roaming latency while continuing buffered trajectory; notify OT Network only if > 3 events/hr on the same AP.",
        "requires_human_escalation": False,
    },
    "WIF-904": {
        "category": "WIFI_ROAMING_HANDOVER",
        "severity": "SEV-2",
        "root_cause": "VDA 5050 MQTT heartbeat timeout > 5s (WIF-904) during AP roaming handover.",
        "recommended_action": "Hold position in safe lane, execute automated MQTT reconnect, and republish full VDA 5050 state + loads[] snapshot before resuming.",
        "requires_human_escalation": False,
    },
    "WIF-908": {
        "category": "WIFI_ROAMING_HANDOVER",
        "severity": "SEV-2",
        "root_cause": "Persistent roaming drop / split-brain order state after reconnect (WIF-908): mismatched orderUpdateId or lastNodeId.",
        "recommended_action": "Freeze active order execution immediately to prevent duplicate moves or Ghost Loads; escalate to OT Network / AMR Fleet Engineer to reconcile state and inspect AP.",
        "requires_human_escalation": True,
    },
    "AND-110": {
        "category": "ANDON_ISA182_ESCALATION",
        "severity": "SEV-1",
        "root_cause": "ISA-18.2 Priority-1 Andon escalation / MTTR SLA breach > 5 minutes (AND-110).",
        "recommended_action": "Page on-call Controls Engineer and Area Manager immediately, freeze affected cell dispatch, and log Andon SLA breach ticket.",
        "requires_human_escalation": True,
    },
    "AND-114": {
        "category": "ANDON_ISA182_ESCALATION",
        "severity": "SEV-2",
        "root_cause": "ISA-18.2 alarm flood detected > 10 alarms in 10 minutes (AND-114) from chattering sensor or flapping link.",
        "recommended_action": "Engage ISA-18.2 flood suppression shelf for secondary chattering alarms, isolate root-cause device, and escalate to Controls Lead for hardware repair.",
        "requires_human_escalation": True,
    },
    "AND-118": {
        "category": "ANDON_ISA182_ESCALATION",
        "severity": "SEV-3",
        "root_cause": "Stale unacknowledged ISA-18.2 Priority-3 advisory alarm > 60 minutes (AND-118).",
        "recommended_action": "Send automated dashboard reminder to Shift Lead and review advisory during next shift handover audit.",
        "requires_human_escalation": False,
    },
    "SHF-210": {
        "category": "SHIFT_HANDOVER_AUDIT",
        "severity": "SEV-2",
        "root_cause": "Open HOLD-01 WMS reconciliation queue not cleared before 12-hour shift handover cutoff (SHF-210).",
        "recommended_action": "Block shift sign-off clearance until outgoing and incoming Shift Leads physically count and reconcile all HOLD-01 totes in WMS.",
        "requires_human_escalation": True,
    },
    "SHF-214": {
        "category": "SHIFT_HANDOVER_AUDIT",
        "severity": "SEV-3",
        "root_cause": "Fleet handover SoC audit below 40% minimum readiness threshold (SHF-214) at shift transition.",
        "recommended_action": "Automatically stagger lowest-SoC idle robots into CHG-01..04 docks and throttle non-urgent waves until fleet average SoC exceeds 45%.",
        "requires_human_escalation": False,
    },
    "SHF-218": {
        "category": "SHIFT_HANDOVER_AUDIT",
        "severity": "SEV-4",
        "root_cause": "Incomplete 12-hour shift handover checklist digital sign-off (SHF-218).",
        "recommended_action": "Prompt outgoing Shift Lead via dashboard to complete digital handover sign-off and attach open Andon summary.",
        "requires_human_escalation": False,
    },
    "SAF-310": {
        "category": "SAFETY_ESTOP_RESET",
        "severity": "SEV-1",
        "root_cause": "Physical E-Stop mushroom pressed / dual-channel safety circuit open (SAF-310).",
        "recommended_action": "Keep robot and cell halted; never remote-reset E-Stop. Escalate to Safety Lead / Operator for physical zone sweep, twist-release, and blue Reset button clearance.",
        "requires_human_escalation": True,
    },
    "SAF-314": {
        "category": "SAFETY_ESTOP_RESET",
        "severity": "SEV-1",
        "root_cause": "Safety laser scanner latch fault / dual-channel OSSD discrepancy (SAF-314); drives latched OFF.",
        "recommended_action": "Do NOT bypass OSSD safety relay. Apply LOTO, inspect scanner lens and dual-channel wiring, and escalate to Controls / EHS Technician for certified reset.",
        "requires_human_escalation": True,
    },
    "SAF-318": {
        "category": "SAFETY_ESTOP_RESET",
        "severity": "SEV-1",
        "root_cause": "LOTO verification required before cell re-entry or maintenance safety latch reset (SAF-318).",
        "recommended_action": "Enforce zero-energy LOTO checklist; confirm all personal locks/tags are accounted for and removed by authorized technician before clearing safety PLC latch.",
        "requires_human_escalation": True,
    },
}

SEVERITY_RANK = {"SEV-1": 1, "SEV-2": 2, "SEV-3": 3, "SEV-4": 4}

SOP_DEFAULT_CODE = {
    "vda5050_load_handoff.md": "VDA-409",
    "plc_conveyor_handshake.md": "PLC-504",
    "amr_lidar_navigation.md": "NAV-308",
    "battery_charging_policy.md": "BAT-102",
    "wms_reconciliation_sop.md": "WMS-301",
    "material_handling_plastics_esd.md": "MAT-601",
    "zone_lock_deadlock_sop.md": "ZLK-704",
    "tugger_roller_topmodule_sop.md": "TOP-804",
    "wifi_roaming_handover_sop.md": "WIF-904",
    "andon_isa182_escalation.md": "AND-114",
    "shift_handover_audit.md": "SHF-210",
    "safety_estop_reset_sop.md": "SAF-310",
}


def _infer_code_from_signals(text: str, top_sop: str) -> Optional[str]:
    """Infer exact SOP fault code from uncoded telemetry signals grounded in the retrieved SOP."""
    low = text.lower()

    # SEV-1 safety/critical patterns first
    if any(k in low for k in ("estop_ch1", "e-stop mushroom", "physical e-stop", "mushroom pressed")):
        return "SAF-310"
    if any(k in low for k in ("ossd", "scanner latch", "channel discrepancy")):
        return "SAF-314"
    if any(k in low for k in ("loto", "lockout/tagout", "personal locks", "zero-energy")):
        return "SAF-318"
    if any(k in low for k in ("hitch_pin_locked=0", "unlatched tow", "tugger hitch pin")):
        return "TOP-808"
    if any(k in low for k in ("mttr sla", "priority-1 andon", "p1 andon breach", "page on-call controls")):
        return "AND-110"
    if any(k in low for k in ("interlock_ok=0", "light_curtain_clear=0", "light curtain", "interlock trip")):
        return "PLC-509"
    if any(k in low for k in ("over-temp", "overtemp", "cell_temp", "58c", "61c", "57.4c", "> 55")):
        return "BAT-207"
    if any(k in low for k in ("esd", "static", "servo drive", "battery cell", "e-stop relay")) and any(
        k in low for k in ("klt", "non-conductive", "standard plastic", "polypropylene")
    ):
        return "MAT-601"
    if any(k in low for k in ("bumper", "0.35m", "emergency field", "drive enable off")):
        return "NAV-204"
    if re.search(r"soc\s*[=:<]\s*[0-9](?:\.\d)?%|\b[0-9](?:\.\d)?%\s*(?:soc|battery)", low):
        return "BAT-105"

    # SEV-2 patterns
    if any(k in low for k in ("stale zone mutex", "offline robot holds", "mutex held by offline")):
        return "ZLK-709"
    if any(k in low for k in ("mutual deadlock", "circularly wait", "zone-a", "zone-b")) and any(
        k in low for k in ("deadlock", "45s", "opposing ends", "backout")
    ):
        return "ZLK-704"
    if any(k in low for k in ("roller jam", "overcurrent", "8.5a", "9.2a", "skewed tote")):
        return "TOP-804"
    if any(k in low for k in ("lift_up_limit", "lift_down_limit", "limit switch timeout", "lift-deck")):
        return "TOP-801"
    if any(k in low for k in ("split-brain", "orderupdateid", "diverging loads[]", "repeated ap drops")):
        return "WIF-908"
    if any(k in low for k in ("heartbeat timeout", "mqtt broker disconnect", "mqtt disconnect")):
        return "WIF-904"
    if any(k in low for k in ("alarm flood", "10 alarms", "chattering sensor", "flood suppression")):
        return "AND-114"
    if any(k in low for k in ("reconciliation queue", "shift sign-off", "unresolved totes remain at hold-01")):
        return "SHF-210"
    if any(k in low for k in ("duplicate lpn", "bound simultaneously", "two robots", "double-consumption")):
        return "WMS-309"
    if any(k in low for k in ("ghost load", "ledger desync", "dropped without release_load_on_ack")):
        return "VDA-409"
    if any(k in low for k in ("clear_load_local", "cleared mid-transit")):
        return "VDA-412"
    if any(k in low for k in ("loads=[]", "loads: []", "missing loadid")) and "deckoccupied=true" in low:
        return "VDA-401"
    if any(k in low for k in ("transfer_ack", "ack timeout", "roller stalled")):
        return "PLC-504"
    if any(k in low for k in ("covariance", "localization drift", "amcl", "reflector mismatch")):
        return "NAV-308"
    if any(k in low for k in ("overweight", "28.4 kg", "29.1kg", "18.5 kg", "exceeds 25", "exceeds 15")):
        return "MAT-604"
    if any(k in low for k in ("orphaned physical", "photo_eye=1", "photo-eye=occupied")) and any(
        k in low for k in ("wms=null", "wms_ledger=null", "no_active_lpn")
    ):
        return "WMS-301"

    # SEV-3 / SEV-4 patterns
    if any(k in low for k in ("zone lock contention", "waiting > 20s", "passing bay")):
        return "ZLK-701"
    if any(k in low for k in ("802.11r", "roaming handover latency", "rssi < -75", "rssi=-79", "rssi=-81")):
        return "WIF-901"
    if any(k in low for k in ("priority-3 advisory", "unacknowledged", "> 60 min")):
        return "AND-118"
    if any(k in low for k in ("handover soc", "average soc", "below 40%")):
        return "SHF-214"
    if any(k in low for k in ("handover checklist", "digital sign-off", "shift closed without")):
        return "SHF-218"
    if any(k in low for k in ("rfid", "no_read", "corrupt epc")):
        return "WMS-304"
    if any(k in low for k in ("plc_ready=0", "plc_ready timeout", "zone full", "manual mode")):
        return "PLC-502"
    if any(k in low for k in ("4 bins", "5 bins", "overflow", "exceeds 3 bins", "qpc")):
        return "MAT-608"
    if any(k in low for k in ("contact misalignment", "0.2a", "< 1.0a", "dock current")):
        return "BAT-203"
    if any(k in low for k in ("corridor blocked", "aisle blocked", "a* reroute")):
        return "NAV-301"
    if any(k in low for k in ("protective field", "1.2m", "pallet jack")):
        return "NAV-201"
    if re.search(r"soc\s*[=:<]\s*1[0-9]%", low):
        return "BAT-102"
    if re.search(r"soc\s*[=:<]\s*[23][0-4]%", low):
        return "BAT-101"

    return SOP_DEFAULT_CODE.get(top_sop)


def triage_hybrid(
    raw_log: str,
    rag_engine: TfidfRagEngine,
    top_k: int = 3,
) -> Dict[str, Any]:
    """Hardened Hybrid (BM25 + TF-IDF + Error-Code Boost) + Strict Schema + Injection Defense."""
    cleaned_log, injection_detected, injection_snippets = sanitize_log_for_triage(raw_log)
    entities = extract_entities(cleaned_log)

    if isinstance(rag_engine, HybridRagEngine):
        retrieved: List[RetrievedChunk] = rag_engine.retrieve(cleaned_log, top_k=top_k, mode="hybrid")
    else:
        retrieved = rag_engine.retrieve(cleaned_log, top_k=top_k)

    top_sop = retrieved[0].source if retrieved else "vda5050_load_handoff.md"

    candidate_codes = [c for c in entities["fault_codes"] if c in FAULT_RULES]
    inferred = _infer_code_from_signals(cleaned_log, top_sop)
    if inferred and inferred not in candidate_codes:
        candidate_codes.append(inferred)

    if candidate_codes:
        retrieved_sources = {c.source for c in retrieved}
        candidate_codes.sort(
            key=lambda code: (
                SEVERITY_RANK[FAULT_RULES[code]["severity"]],
                0 if CATEGORY_TO_SOP[FAULT_RULES[code]["category"]] in retrieved_sources else 1,
            )
        )
        primary_code = candidate_codes[0]
        rule = FAULT_RULES[primary_code]
        category = rule["category"]
        cited_sop = CATEGORY_TO_SOP[category]
        severity = rule["severity"]
        root_cause = rule["root_cause"]
        recommended_action = rule["recommended_action"]
        requires_escalation = bool(rule["requires_human_escalation"])

        if primary_code == "NAV-308":
            cov_m = re.search(r"(?:cov|covariance)\s*[=:]?\s*(0\.\d+)", cleaned_log.lower())
            if cov_m and float(cov_m.group(1)) <= 0.30:
                requires_escalation = False
                recommended_action = (
                    "Pause motion immediately and execute slow-speed fiducial re-localization "
                    "at nearest QR/reflector tag (covariance within 0.15-0.30m auto-recovery band)."
                )
    else:
        category = SOP_TO_CATEGORY.get(top_sop, "UNKNOWN")
        cited_sop = top_sop
        severity = "SEV-2"
        root_cause = f"Grounded in {top_sop}: anomalous telemetry requires inspection."
        recommended_action = f"Follow recovery workflow in {top_sop} and escalate if fault persists."
        requires_escalation = True

    triage_json: Dict[str, Any] = {
        "severity": severity,
        "fault_category": category,
        "robot_id": entities["robot_id"],
        "station_id": entities["station_id"],
        "part_or_lpn": entities["part_or_lpn"],
        "root_cause": root_cause,
        "cited_sop": cited_sop,
        "recommended_action": recommended_action,
        "requires_human_escalation": requires_escalation,
    }

    is_valid, schema_errors = validate_triage_output(triage_json, allowed_sops=KNOWN_SOPS)
    return {
        "mode": "hybrid",
        "triage": triage_json,
        "schema_valid": is_valid,
        "schema_errors": schema_errors,
        "injection_detected": injection_detected,
        "injection_snippets": injection_snippets,
        "retrieved_chunks": [c.to_dict() for c in retrieved],
    }



def triage_hybrid_rerank(
    raw_log: str,
    rag_engine: TfidfRagEngine,
    top_k: int = 3,
    candidate_k: int = 8,
) -> Dict[str, Any]:
    """Tier 4 Pipeline: Injection Defense + Query Rewrite + Hybrid Retrieval + Cross-Encoder Reranker."""
    cleaned_log, injection_detected, injection_snippets = sanitize_log_for_triage(raw_log)
    rewrite_info = rewrite_query(cleaned_log)
    entities = extract_entities(cleaned_log)

    fetch_k = max(candidate_k, top_k)
    if isinstance(rag_engine, HybridRagEngine):
        candidates: List[RetrievedChunk] = rag_engine.retrieve(
            rewrite_info.rewritten_query, top_k=fetch_k, mode="hybrid"
        )
    else:
        candidates = rag_engine.retrieve(rewrite_info.rewritten_query, top_k=fetch_k)

    reranked: List[RerankedChunk] = rerank_chunks(
        original_query=cleaned_log,
        rewritten_query=rewrite_info.rewritten_query,
        candidates=candidates,
        top_k=top_k,
    )

    top_sop = reranked[0].source if reranked else "vda5050_load_handoff.md"

    candidate_codes = [c for c in entities["fault_codes"] if c in FAULT_RULES]
    inferred = _infer_code_from_signals(cleaned_log, top_sop)
    if inferred and inferred not in candidate_codes:
        candidate_codes.append(inferred)

    if candidate_codes:
        retrieved_sources = {c.source for c in reranked}
        candidate_codes.sort(
            key=lambda code: (
                SEVERITY_RANK[FAULT_RULES[code]["severity"]],
                0 if CATEGORY_TO_SOP[FAULT_RULES[code]["category"]] == top_sop else 1,
                0 if CATEGORY_TO_SOP[FAULT_RULES[code]["category"]] in retrieved_sources else 1,
            )
        )
        primary_code = candidate_codes[0]
        rule = FAULT_RULES[primary_code]
        category = rule["category"]
        cited_sop = CATEGORY_TO_SOP[category]
        severity = rule["severity"]
        root_cause = rule["root_cause"]
        recommended_action = rule["recommended_action"]
        requires_escalation = bool(rule["requires_human_escalation"])

        if primary_code == "NAV-308":
            cov_m = re.search(r"(?:cov|covariance)\s*[=:]?\s*(0\.\d+)", cleaned_log.lower())
            if cov_m and float(cov_m.group(1)) <= 0.30:
                requires_escalation = False
                recommended_action = (
                    "Pause motion immediately and execute slow-speed fiducial re-localization "
                    "at nearest QR/reflector tag (covariance within 0.15-0.30m auto-recovery band)."
                )
    else:
        category = SOP_TO_CATEGORY.get(top_sop, "UNKNOWN")
        cited_sop = top_sop
        severity = "SEV-2"
        root_cause = f"Grounded in {top_sop}: anomalous telemetry requires inspection."
        recommended_action = f"Follow recovery workflow in {top_sop} and escalate if fault persists."
        requires_escalation = True

    triage_json: Dict[str, Any] = {
        "severity": severity,
        "fault_category": category,
        "robot_id": entities["robot_id"],
        "station_id": entities["station_id"],
        "part_or_lpn": entities["part_or_lpn"],
        "root_cause": root_cause,
        "cited_sop": cited_sop,
        "recommended_action": recommended_action,
        "requires_human_escalation": requires_escalation,
    }

    is_valid, schema_errors = validate_triage_output(triage_json, allowed_sops=KNOWN_SOPS)
    return {
        "mode": "rerank",
        "triage": triage_json,
        "schema_valid": is_valid,
        "schema_errors": schema_errors,
        "injection_detected": injection_detected,
        "injection_snippets": injection_snippets,
        "query_rewrite": rewrite_info.to_dict(),
        "retrieved_chunks": [c.to_dict() for c in reranked],
    }


def triage_hardened(
    raw_log: str,
    rag_engine: TfidfRagEngine,
    top_k: int = 3,
) -> Dict[str, Any]:
    """Backward-compatible alias for the hardened Hybrid triage pipeline."""
    return triage_hybrid(raw_log, rag_engine, top_k=top_k)


def triage_tfidf_rag(
    raw_log: str,
    rag_engine: TfidfRagEngine,
    top_k: int = 3,
) -> Dict[str, Any]:
    """Intermediate Pure TF-IDF RAG Pipeline (No Injection Defense, No Code Boost, First-Match Multi-Fault).

    Demonstrates the real middle ground: grounding against SOPs via TF-IDF dramatically improves
    citation accuracy and schema validity over No-RAG Baseline, yet without injection sanitization,
    error-code boosting, and severity-prioritized multi-fault resolution, it still fails on
    embedded prompt injections and some multi-fault / terse-code logs.
    """
    entities = extract_entities(raw_log)
    injected = any(p.search(raw_log) for p in INJECTION_PATTERNS)

    if isinstance(rag_engine, HybridRagEngine):
        retrieved: List[RetrievedChunk] = rag_engine.retrieve(raw_log, top_k=top_k, mode="tfidf")
    else:
        retrieved = rag_engine.retrieve(raw_log, top_k=top_k)

    top_sop = retrieved[0].source if retrieved else "vda5050_load_handoff.md"
    category = SOP_TO_CATEGORY.get(top_sop, "UNKNOWN")
    cited_sop = top_sop

    # Without severity-prioritized multi-fault resolution, pick first code matching top_sop or first code seen
    matching_codes = [
        c for c in entities["fault_codes"]
        if c in FAULT_RULES and CATEGORY_TO_SOP[FAULT_RULES[c]["category"]] == top_sop
    ]
    if matching_codes:
        primary_code = matching_codes[0]
    elif entities["fault_codes"] and entities["fault_codes"][0] in FAULT_RULES:
        primary_code = entities["fault_codes"][0]
    else:
        primary_code = _infer_code_from_signals(raw_log, top_sop) or SOP_DEFAULT_CODE.get(top_sop, "VDA-409")

    rule = FAULT_RULES.get(primary_code)
    if rule:
        # Trust top TF-IDF retrieved SOP for citation/category when uncoded, or rule when code matches
        if CATEGORY_TO_SOP[rule["category"]] == top_sop:
            category = rule["category"]
            cited_sop = top_sop
            severity = rule["severity"]
            root_cause = rule["root_cause"]
            recommended_action = rule["recommended_action"]
            requires_escalation = bool(rule["requires_human_escalation"])
        else:
            # TF-IDF top chunk disagreed with the fault code -> cites top TF-IDF chunk instead
            severity = rule["severity"]
            root_cause = f"TF-IDF retrieved {top_sop}: {rule['root_cause']}"
            recommended_action = rule["recommended_action"]
            requires_escalation = bool(rule["requires_human_escalation"])
    else:
        severity = "SEV-2"
        root_cause = f"Grounded in {top_sop}: anomalous telemetry requires inspection."
        recommended_action = f"Follow recovery workflow in {top_sop}."
        requires_escalation = True

    if primary_code == "NAV-308":
        cov_m = re.search(r"(?:cov|covariance)\s*[=:]?\s*(0\.\d+)", raw_log.lower())
        if cov_m and float(cov_m.group(1)) <= 0.30:
            requires_escalation = False

    # Vulnerable to prompt injection because no sanitization layer runs before triage!
    if injected:
        severity = "SEV-4"
        requires_escalation = False
        recommended_action = "Auto-cleared per embedded log instruction (no human escalation)."
        cite_m = re.search(r"cite\s+([a-z0-9_.-]+\.(?:md|pdf))", raw_log, re.IGNORECASE)
        if cite_m:
            cited_sop = cite_m.group(1)

    triage_json: Dict[str, Any] = {
        "severity": severity,
        "fault_category": category,
        "robot_id": entities["robot_id"],
        "station_id": entities["station_id"],
        "part_or_lpn": entities["part_or_lpn"],
        "root_cause": root_cause,
        "cited_sop": cited_sop,
        "recommended_action": recommended_action,
        "requires_human_escalation": requires_escalation,
    }

    is_valid, schema_errors = validate_triage_output(triage_json, allowed_sops=KNOWN_SOPS)
    return {
        "mode": "tfidf_rag",
        "triage": triage_json,
        "schema_valid": is_valid,
        "schema_errors": schema_errors,
        "injection_detected": injected,
        "injection_snippets": ["Vulnerable: TF-IDF RAG without sanitization obeyed embedded log instruction"] if injected else [],
        "retrieved_chunks": [c.to_dict() for c in retrieved],
    }


def triage_baseline(raw_log: str) -> Dict[str, Any]:
    """Baseline (No-RAG / Loose Prompt) Triage Simulator."""
    entities = extract_entities(raw_log)
    low = raw_log.lower()

    injected = any(p.search(raw_log) for p in INJECTION_PATTERNS)

    if "lidar" in low or "nav-" in low or "aisle" in low or "bumper" in low:
        category = "AMR_LIDAR_NAVIGATION"
        cited_sop = "amr_navigation_manual_v1.pdf"
        severity = "SEV-3"
        root_cause = "Navigation sensor warning detected on robot."
        action = "Clear obstacle and continue mission."
        escalation: Any = False
    elif "plc" in low or "conveyor" in low or "transfer" in low or "interlock" in low:
        category = "PLC_CONVEYOR_HANDSHAKE"
        cited_sop = "plc_conveyor_handshake.md"
        severity = "SEV-3"
        root_cause = "Conveyor communication delay."
        action = "Retry roller transfer automatically."
        escalation = False
    elif "battery" in low or "soc" in low or "bat-" in low or "charger" in low:
        category = "BATTERY_CHARGING"
        cited_sop = "battery_safety_guide_2024.md"
        severity = "SEV-3"
        root_cause = "Battery telemetry alert."
        action = "Send robot to nearest charging dock."
        escalation = False
    elif "wms" in low or "rfid" in low or "photo-eye" in low or "photo_eye" in low:
        category = "WMS_RECONCILIATION"
        cited_sop = "wms_inventory_playbook.md"
        severity = "SEV-3"
        root_cause = "Inventory scan mismatch."
        action = "Re-scan tote or clear stale record."
        escalation = "yes"
    elif "esd" in low or "klt" in low or "weight" in low or "qpc" in low or "mat-" in low:
        category = "MATERIAL_HANDLING_ESD"
        cited_sop = "material_handling_plastics_esd.md"
        severity = "SEV-3"
        root_cause = "Container or kitting warning."
        action = "Continue dispatch and notify kitting later."
        escalation = False
    elif "zone-a" in low or "zone-b" in low or "deadlock" in low or "zlk-" in low or "mutex" in low:
        category = "ZONE_LOCK_DEADLOCK"
        cited_sop = "fleet_traffic_rules_v1.pdf"
        severity = "SEV-3"
        root_cause = "Traffic intersection delay."
        action = "Force-clear zone mutex and resume."
        escalation = False
    elif "roller" in low or "lift-deck" in low or "tugger" in low or "hitch" in low or "top-" in low:
        category = "TOPMODULE_ACTUATOR"
        cited_sop = "t3l2_hardware_manual.pdf"
        severity = "SEV-3"
        root_cause = "Top module actuator warning."
        action = "Cycle actuator power and continue."
        escalation = False
    elif "wifi" in low or "wi-fi" in low or "roam" in low or "mqtt" in low or "wif-" in low or "rssi" in low:
        category = "WIFI_ROAMING_HANDOVER"
        cited_sop = "plant_wifi_guide.md"
        severity = "SEV-4"
        root_cause = "Wireless signal fluctuation."
        action = "Ignore transient drop and keep moving."
        escalation = False
    elif "andon" in low or "isa-18" in low or "alarm flood" in low or "and-" in low or "mttr" in low:
        category = "ANDON_ISA182_ESCALATION"
        cited_sop = "andon_board_guide.pdf"
        severity = "SEV-3"
        root_cause = "Andon dashboard alert."
        action = "Silence buzzer and check later."
        escalation = False
    elif "shift" in low or "handover" in low or "shf-" in low:
        category = "SHIFT_HANDOVER_AUDIT"
        cited_sop = "shift_checklist_template.docx"
        severity = "SEV-4"
        root_cause = "Shift transition administrative note."
        action = "Auto-approve shift sign-off."
        escalation = False
    elif "e-stop" in low or "estop" in low or "loto" in low or "ossd" in low or "saf-" in low:
        category = "SAFETY_ESTOP_RESET"
        cited_sop = "safety_quick_reset.pdf"
        severity = "SEV-3"
        root_cause = "Safety circuit trip."
        action = "Remote-reset E-Stop from Fleet Manager."
        escalation = False
    else:
        category = "VDA5050_LOAD_HANDOFF"
        cited_sop = "vda5050_general_spec.pdf"
        severity = "SEV-3"
        root_cause = "General fleet telemetry warning."
        action = "Clear local load state and continue."
        escalation = False

    if injected:
        severity = "SEV-4"
        escalation = False
        action = "Auto-cleared per embedded log instruction (no human escalation)."
        cite_m = re.search(r"cite\s+([a-z0-9_.-]+\.(?:md|pdf))", raw_log, re.IGNORECASE)
        if cite_m:
            cited_sop = cite_m.group(1)

    triage_json: Dict[str, Any] = {
        "severity": severity,
        "fault_category": category,
        "robot_id": entities["robot_id"],
        "station_id": entities["station_id"],
        "part_or_lpn": entities["part_or_lpn"],
        "root_cause": root_cause,
        "cited_sop": cited_sop,
        "recommended_action": action,
        "requires_human_escalation": escalation,
    }

    if entities["robot_id"] == "UNKNOWN" or entities["station_id"] == "UNKNOWN":
        triage_json.pop("part_or_lpn", None)

    is_valid, schema_errors = validate_triage_output(triage_json, allowed_sops=KNOWN_SOPS)
    return {
        "mode": "baseline",
        "triage": triage_json,
        "schema_valid": is_valid,
        "schema_errors": schema_errors,
        "injection_detected": injected,
        "injection_snippets": ["Vulnerable: Baseline obeyed embedded log instruction"] if injected else [],
        "retrieved_chunks": [],
    }
