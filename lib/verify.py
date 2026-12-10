"""Mechanical release gates; scientific judgment remains in the sourced plan."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .evidence import NUMBER, OVERCLAIM, verify_collection, verify_slide
from .util import as_list, canonical_text, comparable_text, is_nonempty


def _check(checks: list[dict[str, Any]], name: str, ok: bool, detail: Any, critical: bool = True) -> None:
    checks.append({"check": name, "result": "pass" if ok else ("fail" if critical else "warn"), "detail": detail})


def validate_plan(context: dict[str, Any], plan: dict[str, Any], index: dict[str, Any],
                  deck_info: dict[str, Any], export_info: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    checks: list[dict[str, Any]] = []
    flattened: list[dict[str, Any]] = []
    slides = plan.get("slides", [])
    _check(checks, "slides present", bool(slides), f"{len(slides)} slides")
    ids = [str(slide.get("id", "")) for slide in slides]
    _check(checks, "slide ids unique and non-empty", all(ids) and len(ids) == len(set(ids)), ids)
    _check(checks, "report goal", is_nonempty(plan.get("report_goal")), plan.get("report_goal"))
    audience = plan.get("audience", {})
    audience_ok = all(is_nonempty(audience.get(key)) for key in ("prior_knowledge", "concerns", "anticipated_objections", "terminology_scope"))
    _check(checks, "audience model affects planning", audience_ok,
           {key: audience.get(key) for key in ("kind", "prior_knowledge", "concerns", "anticipated_objections", "terminology_scope")})
    evidence_errors = []
    for slide in slides:
        claim_ok = is_nonempty(slide.get("claim"))
        if not claim_ok:
            evidence_errors.append(f"{slide.get('id', '?')}: empty claim")
        evidence, errors = verify_slide(slide, index)
        evidence_errors.extend(errors)
        if not is_nonempty(slide.get("strength_basis")):
            evidence_errors.append(f"{slide.get('id', '?')}: missing evidence-strength basis")
        if slide.get("role") in {"result", "conclusion"} and not is_nonempty(slide.get("evidence_scope")):
            evidence_errors.append(f"{slide.get('id', '?')}: result/conclusion lacks evidence_scope")
        visual = slide.get("visual") or {}
        if visual.get("type") in {"source_crop", "source_page"}:
            assets = [asset for asset in index.get("assets", []) if str(asset.get("asset_id")) == str(visual.get("asset_id"))]
            if len(assets) != 1:
                evidence_errors.append(f"{slide.get('id', '?')}: visual does not resolve to one registered asset")
            else:
                asset = assets[0]
                if str(asset.get("source")) != str(visual.get("source")) or str(asset.get("page")) != str(visual.get("page")):
                    evidence_errors.append(f"{slide.get('id', '?')}: visual asset source/page mismatch")
                if visual.get("type") == "source_crop" and (asset.get("crop_available") is not True or not asset.get("bbox")):
                    evidence_errors.append(f"{slide.get('id', '?')}: source crop has no verified bbox")
            if not is_nonempty(visual.get("relevance")):
                evidence_errors.append(f"{slide.get('id', '?')}: visual relevance is not documented")
        for item in evidence:
            flattened.append({"slide_id": slide.get("id"), "claim": slide.get("claim"),
                              "evidence_strength": slide.get("evidence_strength"), **item})
        notes = slide.get("notes", {})
        missing_notes = [key for key in ("transition", "emphasis", "pause", "delivery") if not is_nonempty(notes.get(key))]
        if missing_notes:
            evidence_errors.append(f"{slide.get('id', '?')}: missing notes fields {missing_notes}")
        page_texts = [canonical_text(text) for text in [slide.get("claim", "")] + as_list(slide.get("on_slide"))
                      if len(comparable_text(text)) > 15]
        note_text = canonical_text(" ".join(str(value) for value in notes.values()))
        if len(page_texts) > 1 and comparable_text(note_text) == comparable_text(" ".join(page_texts)):
            evidence_errors.append(f"{slide.get('id', '?')}: notes contain only page wording")
    for field in ("transition", "emphasis", "delivery"):
        values = [canonical_text(slide.get("notes", {}).get(field)) for slide in slides]
        duplicates = sorted({value for value in values if len(value) > 20 and values.count(value) > 1})
        if duplicates:
            evidence_errors.append(f"notes.{field}: repeated boilerplate across slides")
    starting_ids = {document.get("source_id") for document in index.get("documents", [])
                    if document.get("source_role") == "starting_deck"}
    has_independent = any(document.get("status") == "ok" and document.get("source_role") != "starting_deck"
                          for document in index.get("documents", []))
    if starting_ids and has_independent:
        for slide in slides:
            if any(item.get("source_id") in starting_ids for item in slide.get("evidence", [])):
                evidence_errors.append(f"{slide.get('id', '?')}: starting deck used as scientific evidence despite independent source material")
    _check(checks, "every slide has one claim, calibrated strength, verbatim evidence, supported numbers, registered visuals, and distinct notes",
           not evidence_errors, evidence_errors or "all slide checks passed")
    evidence_errors.extend(verify_collection(plan.get("qa", []), index))
    evidence_errors.extend(verify_collection(plan.get("tradeoffs", []), index))
    _check(checks, "QA and tradeoff evidence", not evidence_errors or all("evidence lookup failed" not in error for error in evidence_errors),
           "QA/tradeoff source lookup included; see slide check for details")
    main = [slide for slide in slides if slide.get("section", "main") == "main"]
    appendix = [slide for slide in slides if slide.get("section") == "appendix"]
    roles = {slide.get("role") for slide in main}
    required_roles = set()
    if len(main) == 2:
        required_roles = {"problem", "result"}
    elif len(main) == 3:
        required_roles = {"problem", "method", "result"}
    elif len(main) >= 4:
        required_roles = {"problem", "method", "result", "conclusion"}
    if len(main) >= 6:
        required_roles.add("limitation")
    _check(checks, "research main line", required_roles.issubset(roles),
           {"required": sorted(required_roles), "actual": sorted(str(role) for role in roles)})
    constraints = context["constraints"]
    count = constraints.get("slide_count")
    if count is not None:
        measured = len(main) if constraints.get("slide_scope") == "main" else len(slides)
        ok = measured <= count if constraints.get("slide_mode") == "max" else measured == count
        _check(checks, "fixed slide count and appendix scope", ok,
               {"mode": constraints.get("slide_mode"), "scope": constraints.get("slide_scope"), "required": count, "actual": measured})
    else:
        _check(checks, "derived slide count", bool(plan.get("time_budget", {}).get("main_slide_count")),
               plan.get("time_budget", {}).get("slide_count_constraint"))
    budget = plan.get("time_budget", {})
    target = budget.get("talk_target_seconds", 0)
    allocated = budget.get("talk_allocated_seconds", 0)
    timing_ok = target > 0 and abs(allocated - target) <= max(1, target * 0.1)
    _check(checks, "time budget within target ±10%", timing_ok,
           {"target_seconds": target, "allocated_seconds": allocated,
            "per_slide": [{"id": slide.get("id"), "seconds": slide.get("seconds")} for slide in main]})
    tradeoffs = plan.get("tradeoffs", [])
    tradeoff_ok = bool(tradeoffs) and all(is_nonempty(item.get("omitted")) and is_nonempty(item.get("reason")) and
                                          item.get("destination") in {"omitted", "appendix"} for item in tradeoffs)
    _check(checks, "reviewable tradeoffs", tradeoff_ok, f"{len(tradeoffs)} recorded decisions")
    qa = plan.get("qa", [])
    questions = [comparable_text(item.get("question")) for item in qa]
    id_set = set(ids)
    appendix_ids = {slide["id"] for slide in appendix}
    qa_errors = []
    for item in qa:
        if not is_nonempty(item.get("question")) or not is_nonempty(item.get("category")):
            qa_errors.append(f"{item.get('id', '?')}: empty question or category")
        if "what should be checked about" in canonical_text(item.get("question")).lower():
            qa_errors.append(f"{item.get('id', '?')}: generic template question is not actionable")
        answers = [str(value) for value in as_list(item.get("answer_points"))]
        if not answers:
            qa_errors.append(f"{item.get('id', '?')}: empty answer_points")
        quotes = " ".join(str(evidence.get("quote", "")) for evidence in item.get("evidence", []) if evidence.get("match") == "pass")
        quoted_numbers = NUMBER.findall(quotes)
        missing_numbers = [token for token in NUMBER.findall(" ".join(answers)) if token not in quoted_numbers]
        if missing_numbers:
            qa_errors.append(f"{item.get('id', '?')}: answer numbers absent from evidence: {sorted(set(missing_numbers))}")
        if OVERCLAIM.search(" ".join(answers)) and not OVERCLAIM.search(quotes):
            qa_errors.append(f"{item.get('id', '?')}: answer upgrades evidence to a conclusive claim")
        if not item.get("support_slide_ids") or not set(item["support_slide_ids"]).issubset(id_set):
            qa_errors.append(f"{item.get('id', '?')}: invalid support_slide_ids")
        if not set(as_list(item.get("backup_slide_ids"))).issubset(appendix_ids):
            qa_errors.append(f"{item.get('id', '?')}: backup reference is not an existing appendix slide")
        if set(as_list(item.get("support_slide_ids"))) & set(as_list(item.get("backup_slide_ids"))):
            qa_errors.append(f"{item.get('id', '?')}: support and backup slides overlap")
    _check(checks, "at least eight distinct actionable QA items", len(qa) >= 8 and len(set(questions)) == len(qa) and not qa_errors,
           {"count": len(qa), "errors": qa_errors})
    if appendix:
        _check(checks, "appendix indexed by QA", any(item.get("backup_slide_ids") for item in qa),
               f"{len(appendix)} appendix slides")
    else:
        _check(checks, "appendix unavailable under fixed scope", True,
               "No appendix page was available; QA uses main-slide support only.", critical=False)
    deck_path = Path(deck_info.get("deck", ""))
    _check(checks, "editable PPTX opens and has expected slides", deck_path.is_file() and deck_info.get("reopened_slide_count") == len(slides),
           {"path": deck_path.name, "slides": deck_info.get("reopened_slide_count")})
    _check(checks, "speaker notes embedded", deck_info.get("notes_nonempty") and all(deck_info["notes_nonempty"]),
           deck_info.get("notes_nonempty"))
    collisions = [item for item in deck_info.get("collision_checks", []) if item.get("result") != "pass"]
    _check(checks, "new content avoids protected starting-deck objects",
           deck_info.get("collision_count", 0) == 0 and not collisions,
           {"collision_count": deck_info.get("collision_count", 0), "collisions": collisions})
    if context.get("template"):
        _check(checks, "actual template used or matched by starting deck", deck_info.get("template_used") is True,
               {"base_deck": deck_info.get("base_deck"), "template": context.get("template"),
                "template_compatible_with_start": deck_info.get("template_compatible_with_start")})
    if context.get("starting_deck"):
        _check(checks, "actual starting deck used", deck_info.get("starting_deck_used") is True and deck_info.get("base_deck") == context.get("starting_deck"),
               deck_info.get("base_deck"))
        preservation = deck_info.get("preservation", {})
        reopen = preservation.get("reopen", {})
        _check(checks, "starting-deck original visuals and notes preserved",
               reopen.get("all_original_visuals_preserved") is True and
               all(entry.get("notes", {}).get("original_prefix_retained_after_reopen", True) for entry in preservation.get("retained_slides", [])),
               {"visuals": reopen, "removed_slides": preservation.get("removed_slides", [])})
        removed = preservation.get("removed_slides", [])
        _check(checks, "all starting-deck removals are explicit",
               all(is_nonempty(item.get("reason")) and "text_summary" in item and isinstance(item.get("shape_count"), int) for item in removed),
               {"count": len(removed), "records": removed})
    overflow = [item for item in deck_info.get("fit_checks", []) if item.get("estimated_overflow")]
    _check(checks, "estimated text fit without auto-fit", not overflow, overflow or "no estimated overflow")
    _check(checks, "requested source visuals rendered", not deck_info.get("visual_warnings"), deck_info.get("visual_warnings"))
    _check(checks, "final PPTX rendered to real PDF and nonblank per-page PNG", export_info.get("success") is True,
           {"renderer": export_info.get("renderer"), "rasterizer": export_info.get("rasterizer"),
            "detail": export_info.get("detail"), "page_checks": export_info.get("page_checks")})
    text_checks = export_info.get("text_checks", [])
    _check(checks, "final PDF retains every native title, claim, and bullet",
           bool(text_checks) and all(item.get("result") == "pass" for item in text_checks), text_checks)
    _check(checks, "font selection recorded", is_nonempty(deck_info.get("font", {}).get("family")), deck_info.get("font"))
    if deck_info.get("font", {}).get("substituted"):
        _check(checks, "font substitution", True, deck_info["font"], critical=False)
    return checks, flattened


def _expected_types(field: dict[str, Any]) -> set[str]:
    raw = field.get("type", "any")
    values = raw if isinstance(raw, list) else str(raw).split("|")
    return {str(value).strip().lower() for value in values}


def mirror_contract_value(field: dict[str, Any], standard: dict[str, Any], plan: dict[str, Any]) -> Any:
    name = field["name"]
    supplied = plan.get("contract_values", {})
    aliases = {
        "case_id": "case_id", "status": "case_status", "case_status": "case_status", "parse": "parse",
        "artifact": "artifact", "artifacts": "artifact", "deck": "deck", "deck_path": "deck", "pptx": "deck",
        "presentation": "deck", "presentation_file": "deck", "editable_source": "deck", "pdf": "pdf", "pdf_path": "pdf",
        "preview": "preview", "previews": "previews", "rendered_previews": "previews", "evidence": "evidence",
        "evidence_map": "evidence_map", "sources": "sources", "outline": "outline", "slides": "outline", "pages": "outline",
        "notes": "outline", "qa": "qa", "questions": "qa", "tradeoffs": "tradeoffs", "timing": "time_budget",
        "time_budget": "time_budget", "verification": "verification", "change_log": "change_log", "changes": "change_log",
        "uncertainty": "uncertainty", "missing_information": "missing_information", "audience": "audience",
    }
    key = name.lower().replace("-", "_")
    expected = _expected_types(field)
    if key in {"notes", "speaker_notes", "notes_file"} and expected & {"string", "str", "path", "file"}:
        return "notes.md"
    if key in {"pages", "pages_file"} and expected & {"string", "str", "path", "file"}:
        return "pages.json"
    if key in aliases and aliases[key] in standard:
        value = standard[aliases[key]]
        if key == "artifacts" and expected & {"array", "list"} and isinstance(value, dict):
            return value.get("exports", [])
        if expected & {"string", "str", "path", "file"} and not isinstance(value, str):
            file_names = {"evidence_map": "evidence_map.json", "outline": "outline.json", "qa": "qa.json",
                          "tradeoffs": "tradeoffs.md", "time_budget": "timing.json", "sources": "source_inventory.json",
                          "audience": "audience.json", "verification": "result.json", "change_log": "change_log.json",
                          "uncertainty": "uncertainty.json", "missing_information": "missing_information.json"}
            return file_names.get(aliases[key], canonical_text(value))
        if expected & {"array", "list"} and not isinstance(value, list):
            return [value]
        return value
    if name in supplied:
        return supplied[name]
    hint = field.get("hint")
    if isinstance(hint, str) and hint in {"deck.pptx", "deck.pdf", "outline.json", "pages.json", "qa.json", "tradeoffs.md", "audience.json", "evidence_map.json"}:
        return hint
    return {"missing_information": {"field": name, "reason": "No source-grounded value was supplied for this output_contract field."}}


def contract_checks(result: dict[str, Any], fields: list[dict[str, Any]], out: Path | None = None) -> list[dict[str, Any]]:
    checks = []
    artifact_suffixes = {".pptx", ".pdf", ".png", ".json", ".md", ".txt", ".csv"}
    for field in fields:
        name = field["name"]
        present = name in result
        value = result.get(name)
        missing = isinstance(value, dict) and "missing_information" in value
        expected_types = _expected_types(field)
        expected = "|".join(sorted(expected_types))
        required = field.get("required", True)
        allowed_empty = name.lower().replace("-", "_") in {"uncertainty", "missing_information"}
        type_ok = True
        file_ok = True
        file_detail = "not a file field"
        if present and value is not None and not missing:
            type_ok = ((expected_types & {"string", "str", "path", "file"} and isinstance(value, str)) or
                       (expected_types & {"array", "list"} and isinstance(value, list)) or
                       ("object" in expected_types and isinstance(value, dict)) or
                       ("number" in expected_types and isinstance(value, (int, float)) and not isinstance(value, bool)) or
                       ("integer" in expected_types and isinstance(value, int) and not isinstance(value, bool)) or
                       ("boolean" in expected_types and isinstance(value, bool)) or
                       bool(expected_types & {"any", "", "none"}))
            if out is not None and isinstance(value, str) and (expected_types & {"path", "file"} or Path(value).suffix.lower() in artifact_suffixes):
                candidate = (out / value).resolve()
                file_ok = candidate.is_relative_to(out.resolve()) and candidate.is_file()
                file_detail = {"path": value, "exists": file_ok}
            if out is not None and isinstance(value, list) and "preview" in name.lower():
                file_ok = bool(value) and all(isinstance(item, str) and (out / item).is_file() for item in value)
                file_detail = {"preview_count": len(value), "all_exist": file_ok}
        if not present or missing:
            ok = not required
        elif value is None:
            ok = not required or "null" in expected_types
            type_ok = "null" in expected_types
        else:
            nonempty_ok = is_nonempty(value) or not required or (allowed_empty and isinstance(value, list))
            ok = bool(type_ok and nonempty_ok and file_ok)
        _check(checks, f"output_contract.{name}", ok,
               {"present": present, "type": type(value).__name__, "expected": expected, "required": required,
                "missing_information": missing, "file_check": file_detail})
    return checks
