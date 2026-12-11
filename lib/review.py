"""Compact, read-only review packet for agent-side scientific planning."""
from __future__ import annotations

from typing import Any

from .planner import iter_blocks


def _locator(block: dict[str, Any]) -> dict[str, Any]:
    return {key: block.get(key) for key in ("source", "source_id", "page", "line", "slide", "section") if block.get(key) is not None}


def _usage_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (item.get("source_id"), item.get("source"), item.get("page"), item.get("line"), item.get("slide"), item.get("quote"))


def make_review_packet(context: dict[str, Any], index: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    slides = []
    used_passages: dict[tuple[Any, ...], list[str]] = {}
    for slide in plan.get("slides", []):
        evidence = list(slide.get("evidence", []))
        for item in evidence:
            if item.get("quote"):
                used_passages.setdefault(_usage_key(item), []).append(str(slide.get("id")))
        slides.append({
            "id": slide.get("id"), "section": slide.get("section"), "role": slide.get("role"),
            "title": slide.get("title"), "claim": slide.get("claim"), "on_slide": slide.get("on_slide", []),
            "seconds": slide.get("seconds", 0), "evidence": [_locator(item) | {"quote": item.get("quote")} for item in evidence],
            "visual": slide.get("visual", {}),
        })
    candidates = []
    for position, block in enumerate(iter_blocks(index), 1):
        text = str(block.get("text") or block.get("quote") or "")
        candidates.append({
            "candidate": f"C{position:03d}", **_locator(block), "text": text[:1600],
            "truncated": len(text) > 1600, "used_on": used_passages.get(_usage_key(block), []),
        })
    assets = []
    for asset in index.get("assets", []):
        assets.append({key: asset.get(key) for key in ("asset_id", "source", "source_id", "page", "label", "caption", "bbox", "crop_available") if key in asset})
    return {
        "schema_version": "review_packet_v1",
        "purpose": "Compact index for scientific review; consult source_text.json and original materials for full context. It is not a semantic answer.",
        "case_id": context.get("case_id"), "report_goal": plan.get("report_goal"),
        "constraints": context.get("constraints", {}), "audience": plan.get("audience", {}),
        "time_budget": plan.get("time_budget", {}), "slides": slides, "candidates": candidates,
        "assets": assets, "candidate_count": len(candidates),
        "review_tasks": [
            "Write the problem → mechanism → primary result/control → limitation → conclusion chain with exact locators.",
            "Keep method, comparison, outcome, limitation, and follow-up within the same study; do not combine unrelated sources.",
            "Give each page one complete message; supporting bullets must add information rather than repeat the claim.",
            "Rewrite notes as speech that adds observation, comparison, boundary, and audience implication.",
            "Make QA direct, category-compatible, sourced, bounded, and supported by relevant non-overlapping page IDs.",
            "Inspect the final PNG pages for text density, clipping, visual relevance, and template preservation.",
        ],
    }
