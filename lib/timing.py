"""Deterministic slide-count and integer timing allocation helpers."""
from __future__ import annotations

import math
from typing import Any


def _time_targets(constraints: dict[str, Any], default_minutes: bool = False) -> tuple[int, int, int, list[str]]:
    raw_minutes = constraints.get("duration_minutes")
    if raw_minutes is None and default_minutes:
        raw_minutes = 10
    try:
        minutes = float(raw_minutes) if raw_minutes is not None else 0.0
    except (TypeError, ValueError, OverflowError):
        minutes = 0.0
    if not math.isfinite(minutes):
        minutes = 0.0
    total = max(0, int(round(minutes * 60)))
    target = total
    reserve = 0
    assumptions: list[str] = []
    if constraints.get("includes_qa"):
        if constraints.get("qa_minutes") is not None:
            try:
                reserve = max(0, int(round(float(constraints["qa_minutes"]) * 60)))
            except (TypeError, ValueError, OverflowError):
                reserve = 0
        else:
            reserve = int(round(total * 0.2))
            assumptions.append("The task includes Q&A but gives no separate Q&A duration; 20% was reserved explicitly as a planning assumption.")
        target = max(0, total - reserve)
        reserve = total - target
    return total, target, reserve, assumptions


def _appendix_allowance(total: int) -> int:
    if total >= 12:
        return 2
    if total >= 8:
        return 1
    return 0


def _appendix_for_main(main: int) -> int:
    if main >= 8:
        return 2
    if main == 7:
        return 1
    return 0


def _slide_counts(constraints: dict[str, Any], available: int) -> tuple[int, int, list[str]]:
    notes: list[str] = []
    _, net_seconds, reserve, assumptions = _time_targets(constraints, default_minutes=True)
    derived = max(1, min(12, int(round(net_seconds / 75)))) if net_seconds > 0 else 0
    count = constraints.get("slide_count")
    mode = constraints.get("slide_mode", "derived")
    scope = constraints.get("slide_scope", "total")
    if count is None:
        main = min(derived, available)
        appendix = min(_appendix_for_main(main), max(0, available - main))
        notes.append(f"No fixed slide count was supplied; reserved {reserve} seconds for Q&A and derived {main} main slides "
                     f"from {net_seconds} net speaking seconds at approximately 75 seconds per slide.")
        notes.extend(assumptions)
        return main, appendix, notes
    count = max(0, int(count))
    if mode == "exact" and scope == "main":
        main = count
        appendix = min(_appendix_for_main(main), max(0, available - main))
    elif mode == "exact":
        appendix = _appendix_allowance(count)
        main = count - appendix
    elif scope == "main":
        main = min(count, derived)
        appendix = min(_appendix_for_main(main), max(0, available - main))
    else:
        total = min(count, derived + 2)
        appendix = _appendix_allowance(total)
        main = total - appendix
    if available < main + appendix:
        notes.append("The source has too few extractable evidence blocks for the requested slide count; no text was invented.")
        appendix = max(0, min(appendix, available - main))
        main = min(main, available)
    return max(0, main), max(0, appendix), notes


def allocate_timing(plan: dict[str, Any], constraints: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    total, target, reserve, assumptions = _time_targets(constraints)
    main = [slide for slide in plan.get("slides", []) if slide.get("section", "main") == "main"]
    audience = str(plan.get("audience", {}).get("kind") or constraints.get("audience_kind") or "general")
    route = config.get("routes", {}).get(audience, {})
    weights = dict(route.get("timing_weights") or config.get("timing_weights") or
                   {"title": 0.5, "method": 1.5, "result": 1.0})
    safe_weights: dict[str, float] = {}
    for role, value in weights.items():
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            number = 1.0
        safe_weights[role] = number if math.isfinite(number) and number > 0 else 1.0
    weights = safe_weights
    denominator = sum(weights.get(str(item.get("role")), 1.0) for item in main)
    if main and target > 0:
        if denominator <= 0:
            raw = [target / len(main) for _ in main]
        else:
            raw = [target * weights.get(str(slide.get("role")), 1.0) / denominator for slide in main]
        seconds = [int(math.floor(value)) for value in raw]
        remainder = target - sum(seconds)
        order = sorted(range(len(main)), key=lambda i: (raw[i] - seconds[i], -i), reverse=True)
        for offset in range(remainder):
            seconds[order[offset % len(order)]] += 1
    else:
        seconds = [0 for _ in main]
        if target and not main:
            assumptions.append("No main slides were available, so the positive net speaking target could not be allocated.")
    for slide, value in zip(main, seconds):
        slide["seconds"] = int(value)
    for slide in plan.get("slides", []):
        if slide.get("section") == "appendix":
            slide["seconds"] = 0
    allocated = sum(int(slide.get("seconds", 0)) for slide in main)
    budget = {"talk_target_seconds": target, "talk_allocated_seconds": allocated,
              "total_case_duration_seconds": total if constraints.get("duration_minutes") is not None else None,
              "qa_reserved_seconds": reserve, "main_slide_count": len(main),
              "appendix_slide_count": len(plan.get("slides", [])) - len(main),
              "seconds_per_main_slide_average": round(allocated / len(main), 2) if main else None,
              "allocation_weights": weights, "timing_route": audience, "assumptions": assumptions,
              "slide_count_constraint": {"mode": constraints.get("slide_mode"), "count": constraints.get("slide_count"),
                                         "scope": constraints.get("slide_scope")}}
    plan["time_budget"] = budget
    return budget
