"""Merge a compact agent-authored semantic patch into the deterministic rule plan."""
from __future__ import annotations

import copy
from typing import Any


SLIDE_FIELDS = {
    "section", "role", "title", "claim", "on_slide", "evidence_strength", "strength_basis",
    "evidence", "selection_reason", "visual", "notes",
}
QA_FIELDS = {"category", "question", "answer_points", "support_slide_ids", "backup_slide_ids", "evidence"}
TOP_LEVEL_FIELDS = {
    "format", "planner", "reviewed_slide_ids", "slide_updates", "qa_updates", "slide_order",
    "audience_update", "tradeoffs", "contract_values", "change_log", "uncertainty",
}


def _updates_by_id(raw: Any, label: str) -> dict[str, dict[str, Any]]:
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise ValueError(f"{label} must be an array")
    result: dict[str, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
            raise ValueError(f"Every {label} entry requires a non-empty string id")
        identifier = item["id"]
        if identifier in result:
            raise ValueError(f"Duplicate {label} id: {identifier}")
        result[identifier] = item
    return result


def _merge_mapping(target: dict[str, Any], update: dict[str, Any]) -> None:
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_mapping(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def _validate_evidence_list(value: Any, label: str) -> None:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} requires a non-empty evidence array")
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("source"), str) or not item["source"] or not isinstance(item.get("quote"), str) or len(item["quote"]) < 4:
            raise ValueError(f"{label} has invalid evidence structure")
        for key in ("line", "page"):
            if key in item and (not isinstance(item[key], int) or isinstance(item[key], bool) or item[key] < 1):
                raise ValueError(f"{label} has an invalid evidence {key}")


def _validate_merged_plan(plan: dict[str, Any]) -> None:
    roles = {"title", "problem", "background", "method", "innovation", "result", "limitation",
             "next_steps", "conclusion", "evidence", "appendix"}
    visual_types = {"none", "source_page", "source_crop", "text", "table"}
    audience = plan.get("audience")
    if not isinstance(audience, dict):
        raise ValueError("Merged audience must be an object")
    if audience.get("kind") not in {"group_meeting", "defense", "review", "general"}:
        raise ValueError("Merged audience.kind is invalid")
    for key in ("description", "prior_knowledge", "terminology_scope"):
        if not isinstance(audience.get(key), str) or (key != "description" and not audience[key]):
            raise ValueError(f"Merged audience.{key} must be a string" + (" with content" if key != "description" else ""))
    for key in ("concerns", "anticipated_objections"):
        value = audience.get(key)
        if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
            raise ValueError(f"Merged audience.{key} must be a non-empty string array")
    for slide in plan.get("slides", []):
        identifier = str(slide.get("id"))
        if slide.get("role") not in roles or slide.get("section") not in {"main", "appendix"}:
            raise ValueError(f"Merged slide {identifier} has an invalid role or section")
        for key in ("title", "claim", "strength_basis", "selection_reason"):
            if not isinstance(slide.get(key), str) or not slide[key]:
                raise ValueError(f"Merged slide {identifier} has an invalid {key}")
        if slide.get("evidence_strength") not in {"strong", "moderate", "weak", "speculative"}:
            raise ValueError(f"Merged slide {identifier} has invalid evidence strength")
        bullets = slide.get("on_slide")
        if not isinstance(bullets, list) or not bullets or not all(isinstance(item, str) and item for item in bullets):
            raise ValueError(f"Merged slide {identifier} has invalid on_slide support")
        notes = slide.get("notes")
        if not isinstance(notes, dict) or any(not isinstance(notes.get(key), str) or not notes[key]
                                             for key in ("transition", "emphasis", "pause", "delivery")):
            raise ValueError(f"Merged slide {identifier} has invalid notes")
        _validate_evidence_list(slide.get("evidence"), f"Merged slide {identifier}")
        visual = slide.get("visual")
        if not isinstance(visual, dict) or visual.get("type") not in visual_types or not isinstance(visual.get("relevance"), str) or not visual["relevance"]:
            raise ValueError(f"Merged slide {identifier} has invalid visual structure")
        if visual["type"] in {"source_page", "source_crop"}:
            required = ("asset_id", "source", "label", "caption")
            if any(not isinstance(visual.get(key), str) or not visual[key] for key in required):
                raise ValueError(f"Merged slide {identifier} lacks source visual identifiers")
            if not isinstance(visual.get("page"), int) or isinstance(visual.get("page"), bool) or visual["page"] < 1:
                raise ValueError(f"Merged slide {identifier} has an invalid visual page")
        if visual["type"] == "source_crop":
            bbox = visual.get("bbox")
            if not isinstance(bbox, list) or len(bbox) != 4 or not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in bbox):
                raise ValueError(f"Merged slide {identifier} has an invalid source-crop bbox")
    for item in plan.get("tradeoffs", []):
        if not isinstance(item, dict) or not isinstance(item.get("omitted"), str) or not item["omitted"] or not isinstance(item.get("reason"), str) or not item["reason"] or item.get("destination") not in {"omitted", "appendix"}:
            raise ValueError("Merged tradeoffs contain an invalid decision")
        _validate_evidence_list(item.get("evidence"), "Merged tradeoff")
    for item in plan.get("qa", []):
        if not isinstance(item, dict) or not isinstance(item.get("category"), str) or not item["category"] or not isinstance(item.get("question"), str) or not item["question"]:
            raise ValueError("Merged QA contains an invalid category or question")
        answers = item.get("answer_points")
        if not isinstance(answers, list) or not answers or not all(isinstance(answer, str) and answer for answer in answers):
            raise ValueError("Merged QA contains invalid answer_points")
        support = item.get("support_slide_ids")
        backup = item.get("backup_slide_ids")
        if not isinstance(support, list) or not support or not all(isinstance(identifier, str) and identifier for identifier in support):
            raise ValueError("Merged QA contains invalid support_slide_ids")
        if not isinstance(backup, list) or not all(isinstance(identifier, str) and identifier for identifier in backup):
            raise ValueError("Merged QA contains invalid backup_slide_ids")
        _validate_evidence_list(item.get("evidence"), "Merged QA item")
    if not isinstance(plan.get("contract_values"), dict):
        raise ValueError("Merged contract_values must be an object")
    if not all(isinstance(item, dict) for item in plan.get("change_log", [])):
        raise ValueError("Merged change_log must contain objects")
    if not all(isinstance(item, str) for item in plan.get("uncertainty", [])):
        raise ValueError("Merged uncertainty must contain strings")


def merge_compact_patch(rule_plan: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Return a new full plan; never mutate the fallback or accept partial ID matches."""
    if not isinstance(patch, dict) or patch.get("format") != "compact_patch_v1":
        raise ValueError("Not a compact_patch_v1 document")
    unknown_top = sorted(set(patch) - TOP_LEVEL_FIELDS)
    if unknown_top:
        raise ValueError(f"Unknown compact-patch fields: {unknown_top}")
    plan = copy.deepcopy(rule_plan)
    slides = {str(slide.get("id")): slide for slide in plan.get("slides", [])}
    qa_items = {str(item.get("id")): item for item in plan.get("qa", [])}
    reviewed_raw = patch.get("reviewed_slide_ids")
    if not isinstance(reviewed_raw, list) or not reviewed_raw or not all(isinstance(item, str) for item in reviewed_raw):
        raise ValueError("reviewed_slide_ids must be a non-empty array of slide IDs")
    if len(set(reviewed_raw)) != len(reviewed_raw):
        raise ValueError("reviewed_slide_ids contains duplicates")
    unknown_reviewed = sorted(set(reviewed_raw) - set(slides))
    if unknown_reviewed:
        raise ValueError(f"Reviewed slide IDs do not exist: {unknown_reviewed}")
    reviewed = set(reviewed_raw)

    slide_updates = _updates_by_id(patch.get("slide_updates"), "slide_updates")
    qa_updates = _updates_by_id(patch.get("qa_updates"), "qa_updates")
    if not slide_updates and not qa_updates:
        raise ValueError("compact_patch_v1 requires at least one non-empty slide or QA update")
    for identifier, update in slide_updates.items():
        if set(update) == {"id"}:
            raise ValueError(f"Slide update {identifier} contains no revised fields")
        if identifier not in slides:
            raise ValueError(f"Slide update references unknown id: {identifier}")
        if identifier not in reviewed:
            raise ValueError(f"Slide {identifier} was modified without being listed in reviewed_slide_ids")
        unknown = sorted(set(update) - SLIDE_FIELDS - {"id"})
        if unknown:
            raise ValueError(f"Unknown fields in slide update {identifier}: {unknown}")
        for key, value in update.items():
            if key == "id":
                continue
            if key in {"notes", "visual"} and isinstance(value, dict):
                merged = copy.deepcopy(slides[identifier].get(key, {}))
                _merge_mapping(merged, value)
                slides[identifier][key] = merged
            else:
                slides[identifier][key] = copy.deepcopy(value)

    for identifier, update in qa_updates.items():
        if set(update) == {"id"}:
            raise ValueError(f"QA update {identifier} contains no revised fields")
        if identifier not in qa_items:
            raise ValueError(f"QA update references unknown id: {identifier}")
        unknown = sorted(set(update) - QA_FIELDS - {"id"})
        if unknown:
            raise ValueError(f"Unknown fields in QA update {identifier}: {unknown}")
        for key, value in update.items():
            if key != "id":
                qa_items[identifier][key] = copy.deepcopy(value)

    if "slide_order" in patch:
        order = patch["slide_order"]
        if not isinstance(order, list) or not all(isinstance(item, str) for item in order):
            raise ValueError("slide_order must be an array of every existing slide ID")
        if len(order) != len(slides) or set(order) != set(slides) or len(set(order)) != len(order):
            raise ValueError("slide_order must contain every existing slide ID exactly once")
        plan["slides"] = [slides[identifier] for identifier in order]
    if "audience_update" in patch:
        if not isinstance(patch["audience_update"], dict):
            raise ValueError("audience_update must be an object when supplied")
        _merge_mapping(plan.setdefault("audience", {}), patch["audience_update"])
    if "tradeoffs" in patch:
        if not isinstance(patch["tradeoffs"], list):
            raise ValueError("tradeoffs must be an array when supplied")
        plan["tradeoffs"] = copy.deepcopy(patch["tradeoffs"])
    if "contract_values" in patch:
        if not isinstance(patch["contract_values"], dict):
            raise ValueError("contract_values must be an object when supplied")
        _merge_mapping(plan.setdefault("contract_values", {}), patch["contract_values"])
    for key in ("change_log", "uncertainty"):
        value = patch.get(key)
        if value is not None:
            if not isinstance(value, list):
                raise ValueError(f"{key} must be an array")
            plan.setdefault(key, []).extend(copy.deepcopy(value))
    plan["planner"] = "agent"
    fallback_review_note = "The fallback is extractive and has not received agent-level scientific or narrative review."
    plan["uncertainty"] = [item for item in plan.get("uncertainty", []) if item != fallback_review_note]
    plan["uncertainty"].append(
        "Agent semantic review applies to the recorded reviewed_slide_ids and QA updates; unmodified fields remain deterministic fallback content."
    )
    plan.setdefault("change_log", []).append({
        "file": "semantic_plan.json",
        "change": f"Applied compact_patch_v1 to {len(slide_updates)} slides and {len(qa_updates)} QA items.",
        "reason": "Agent reviewed the listed source-grounded pages; unmodified fallback fields were inherited by explicit ID merge.",
        "reviewed_slide_ids": sorted(reviewed),
        "updated_slide_ids": sorted(slide_updates),
        "updated_qa_ids": sorted(qa_updates),
    })
    _validate_merged_plan(plan)
    return plan
