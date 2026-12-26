import json
from typing import Any, Dict, List, Tuple


def build_track_b_noncode_packet(
    task: str,
    prior_ids: List[str],
    prior_snippets: List[str],
    current_conv_id: str,
    expected_hops: List[str],
    deliverable_preview: str = ""
) -> Dict[str, Any]:
    deduped = []
    seen = set()
    for pid in prior_ids:
        if pid and pid not in seen:
            seen.add(pid)
            deduped.append(pid)

    missing = []
    if not current_conv_id or not isinstance(current_conv_id, str):
        missing.append("current_conv_id")
    if len(deduped) < 1:
        missing.append("prior_ids")
    if not expected_hops or not isinstance(expected_hops, list) or len(expected_hops) == 0:
        missing.append("expected_hops")
    if not deliverable_preview or not isinstance(deliverable_preview, str):
        missing.append("deliverable_preview")

    status = "INCOMPLETE" if missing else "COMPLETE"

    return {
        "task": task.strip() if isinstance(task, str) else "",
        "current_conv_id": current_conv_id.strip() if isinstance(current_conv_id, str) else "",
        "prior_ids": deduped,
        "prior_snippets": [s.strip() for s in prior_snippets if isinstance(s, str)],
        "expected_hops": [h.strip() for h in expected_hops if isinstance(h, str)],
        "deliverable_preview": deliverable_preview.strip() if isinstance(deliverable_preview, str) else "",
        "status": status,
        "missing": missing
    }


def format_packet_for_celtic(packet: Dict[str, Any]) -> str:
    if not isinstance(packet, dict):
        return "ERROR: Invalid packet"

    cid = packet.get("current_conv_id", "")
    priors = packet.get("prior_ids", [])
    hops = packet.get("expected_hops", [])
    preview = packet.get("deliverable_preview", "")
    status = packet.get("status", "INCOMPLETE")
    missing = packet.get("missing", [])

    lines = ["TRACK_B_NONCODE_PACKET", "=" * 30]
    lines.append(f"CURRENT_CONV_ID: {cid or '[EMPTY]'}")
    lines.append("")

    lines.append("PRIOR_MEMORY_IDS:")
    if priors:
        for pid in priors:
            lines.append(f"  • {pid}")
    else:
        lines.append("  [NONE]")
    lines.append("")

    lines.append("EXPECTED_HOPS:")
    logged = set(priors)
    if hops:
        for hop in hops:
            mark = "[LOGGED]" if hop in logged else "[PENDING]"
            lines.append(f"  {mark} {hop}")
    else:
        lines.append("  [NONE]")
    lines.append("")

    lines.append("DELIVERABLE_PREVIEW:")
    if preview:
        excerpt = preview[:280] + "..." if len(preview) > 280 else preview
        lines.append(excerpt)
    else:
        lines.append("[MISSING_DELIVERABLE]")
    lines.append("")

    lines.append(f"STATUS: {status}")
    if missing:
        lines.append("MISSING: " + ", ".join(missing))

    result = "\n".join(lines)
    if len(result) > 880:
        result = result[:877] + "..."
    return result


def validate_noncode_packet(packet: Dict[str, Any]) -> Tuple[bool, List[str]]:
    if not isinstance(packet, dict):
        return False, ["invalid_packet_type"]

    cid = packet.get("current_conv_id", "")
    priors = packet.get("prior_ids", [])
    hops = packet.get("expected_hops", [])
    preview = packet.get("deliverable_preview", "")

    errors = []
    if not isinstance(cid, str) or not cid.strip():
        errors.append("current_conv_id")
    if not isinstance(priors, list) or len(priors) < 1:
        errors.append("prior_ids")
    if not isinstance(hops, list) or len(hops) == 0:
        errors.append("expected_hops")
    if not isinstance(preview, str) or not preview.strip():
        errors.append("deliverable_preview")

    return (len(errors) == 0, errors)
