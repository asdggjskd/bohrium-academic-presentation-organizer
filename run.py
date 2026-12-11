#!/usr/bin/env python3
"""One case per invocation: prepare, source-grounded planning, deck, render, verify."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

from lib.caseio import load_case
from lib.deck import build_deck, inspect_layouts
from lib.export import export_deck
from lib.evidence import verify_collection, verify_slide
from lib.planner import make_rule_plan, normalize_plan
from lib.probe import probe_runtime
from lib.review import make_review_packet
from lib.sources import build_source_index, source_inventory
from lib.util import atomic_write_json, atomic_write_text, is_nonempty, read_json, sha256_file, utc_now
from lib.verify import _expected_types, contract_checks, mirror_contract_value, validate_plan


def _early_result(context: dict[str, Any], reason: str, failed: bool = False) -> dict[str, Any]:
    missing = list(context.get("missing_information", []))
    if reason:
        missing.append({"field": "execution", "reason": reason})
    case_id = context.get("case_id") if is_nonempty(context.get("case_id")) else {"missing_information": {"field": "case_id", "reason": "Missing case identifier."}}
    status = "failed" if failed else ("blocked" if context.get("missing_information") else "incomplete")
    standard = {"case_id": case_id, "parse": context.get("parse", {"status": "failed", "notes": [reason]}),
                "case_status": status, "artifact": {"editable_source": None, "exports": [], "preview": None},
                "evidence": [], "verification": [], "change_log": [], "missing_information": missing, "uncertainty": []}
    result = dict(standard)
    for field in context.get("contract_fields", []):
        result[field["name"]] = mirror_contract_value(field, standard, {})
    for key in ("case_id", "parse", "case_status", "artifact", "evidence", "verification", "change_log", "missing_information", "uncertainty"):
        result[key] = standard[key]
    result["missing_information_items"] = missing
    for field in context.get("contract_fields", []):
        if field["name"].lower().replace("-", "_") == "missing_information":
            result[field["name"]] = ("missing_information.json" if bool(_expected_types(field) & {"string", "str", "path", "file"}) else missing)
    return result


def _write_early_result(context: dict[str, Any], out: Path, reason: str, failed: bool = False) -> dict[str, Any]:
    result = _early_result(context, reason, failed)
    atomic_write_json(out / "missing_information.json", result.get("missing_information_items", result.get("missing_information", [])))
    atomic_write_json(out / "result.json", result)
    return result


def _notes_markdown(plan: dict[str, Any]) -> str:
    lines = ["# Speaker notes", "", "These notes are separate from on-slide wording. Times apply to the main talk; appendix time is zero.", ""]
    for slide in plan.get("slides", []):
        notes = slide.get("notes", {})
        lines += [f"## {slide.get('id')} — {slide.get('title')}", "",
                  f"**Time:** {slide.get('seconds', 0)} s; **evidence strength:** {slide.get('evidence_strength')}", "",
                  f"- Transition: {notes.get('transition', '')}", f"- Emphasis: {notes.get('emphasis', '')}",
                  f"- Pause: {notes.get('pause', '')}", f"- Delivery: {notes.get('delivery', '')}", ""]
    return "\n".join(lines)


def _tradeoffs_markdown(plan: dict[str, Any]) -> str:
    lines = ["# Content tradeoffs / 内容取舍", "",
             "Each omission is tied to the audience/time constraint and retains a source locator. Appendix content is excluded from the timed main talk.", ""]
    for number, item in enumerate(plan.get("tradeoffs", []), 1):
        evidence = (item.get("evidence") or [{}])[0]
        locator = f"{evidence.get('source', 'case constraint')}"
        if evidence.get("line") is not None:
            locator += f" line {evidence['line']}"
        elif evidence.get("page") is not None:
            locator += f" p.{evidence['page']}"
        lines += [f"## T{number:02d}: {item.get('omitted')}", "", f"- Decision: {item.get('destination')}",
                  f"- Reason: {item.get('reason')}", f"- Basis: {locator}", ""]
    return "\n".join(lines)


def _write_plan_outputs(plan: dict[str, Any], out: Path) -> None:
    atomic_write_json(out / "audience.json", {"report_goal": plan.get("report_goal"), **plan.get("audience", {})})
    atomic_write_json(out / "outline.json", plan.get("slides", []))
    atomic_write_json(out / "pages.json", [{"page": number, "id": slide.get("id"), "layout": slide.get("role"),
                                            "slots": {"title": slide.get("title"),
                                                      "body": [slide.get("claim")] + [item for item in slide.get("on_slide", []) if item != slide.get("claim")]},
                                            "notes": slide.get("notes")} for number, slide in enumerate(plan.get("slides", []), 1)])
    atomic_write_json(out / "timing.json", plan.get("time_budget", {}))
    atomic_write_json(out / "qa.json", plan.get("qa", []))
    atomic_write_json(out / "tradeoffs.json", plan.get("tradeoffs", []))
    atomic_write_json(out / "change_log.json", plan.get("change_log", []))
    atomic_write_json(out / "uncertainty.json", plan.get("uncertainty", []))
    atomic_write_text(out / "notes.md", _notes_markdown(plan))
    atomic_write_text(out / "tradeoffs.md", _tradeoffs_markdown(plan))


def _final_result(context: dict[str, Any], plan: dict[str, Any], index: dict[str, Any], deck_info: dict[str, Any],
                  export_info: dict[str, Any], checks: list[dict[str, Any]], evidence: list[dict[str, Any]],
                  out: Path, elapsed: float) -> dict[str, Any]:
    missing = list(context.get("missing_information", []))
    missing.extend({"field": f"visual:{item['slide']}", "reason": item["reason"]} for item in deck_info.get("visual_warnings", []))
    artifacts = ["deck.pptx"] + (["deck.pdf"] if export_info.get("pdf") else []) + list(export_info.get("previews", []))
    artifacts += ["audience.json", "outline.json", "pages.json", "timing.json", "evidence_map.json", "qa.json",
                  "tradeoffs.md", "tradeoffs.json", "notes.md", "layout_map.json", "source_inventory.json", "render_report.json",
                  "preservation_report.json", "change_log.json", "uncertainty.json", "review_packet.json"]
    if (out / "narrative_review.md").is_file():
        artifacts.append("narrative_review.md")
    existing_exports = [name for name in artifacts if (out / name).is_file()]
    preliminary_status = "blocked" if missing and context.get("missing_information") else "incomplete"
    if not context.get("missing_information") and all(check.get("result") != "fail" for check in checks):
        preliminary_status = "complete"
    if context.get("parse", {}).get("status") == "failed":
        preliminary_status = "failed"
    standard = {
        "case_id": context.get("case_id") if is_nonempty(context.get("case_id")) else {"missing_information": {"field": "case_id", "reason": "Missing case identifier."}},
        "parse": context.get("parse"), "case_status": preliminary_status,
        "artifact": {"editable_source": "deck.pptx", "exports": existing_exports,
                     "preview": export_info.get("previews", [None])[0] if export_info.get("previews") else None,
                     "renderer": export_info.get("renderer"), "rendered_from_final_pptx": export_info.get("success") is True},
        "deck": "deck.pptx", "pdf": "deck.pdf" if export_info.get("pdf") else {"missing_information": {"field": "pdf", "reason": export_info.get("detail", "PDF unavailable")}},
        "preview": export_info.get("previews", [None])[0] if export_info.get("previews") else {"missing_information": {"field": "preview", "reason": export_info.get("detail", "Preview unavailable")}},
        "previews": export_info.get("previews", []), "evidence": evidence, "evidence_map": evidence,
        "sources": source_inventory(index)["documents"], "outline": plan.get("slides", []), "qa": plan.get("qa", []),
        "tradeoffs": plan.get("tradeoffs", []), "audience": plan.get("audience", {}), "time_budget": plan.get("time_budget", {}),
        "verification": checks, "missing_information": missing, "uncertainty": list(plan.get("uncertainty", [])) + index.get("warnings", []),
        "runtime_seconds": round(elapsed, 3), "planner": plan.get("planner"),
    }
    change_log = list(plan.get("change_log", []))
    preservation = deck_info.get("preservation", {})
    if context.get("starting_deck"):
        change_log.append({"file": "deck.pptx", "change": f"Preservative edit: {preservation.get('preserved_nonplaceholder_count', 0)} original non-placeholder shapes retained; original notes appended.",
                           "reason": "Adapt the actual starting deck without silently discarding scientific or design objects."})
        for removed in preservation.get("removed_slides", []):
            change_log.append({"file": "deck.pptx", "change": f"Removed trailing original slide {removed.get('slide_number')} ({removed.get('title') or 'untitled'}).",
                               "reason": removed.get("reason"), "source_slide_id": removed.get("slide_id"),
                               "text_summary": removed.get("text_summary"), "shape_count": removed.get("shape_count")})
    change_log += [{"file": "outline.json", "change": "Materialized the selected page sequence and evidence map.", "reason": "Audience/time constraints", "at": utc_now()},
                   {"file": "deck.pptx", "change": "Assembled editable slides and embedded notes.", "reason": "semantic_plan.json",
                    "sha256": sha256_file(out / "deck.pptx") if (out / "deck.pptx").is_file() else None},
                   {"file": "deck.pdf", "change": "Rendered the final PPTX and per-page previews." if export_info.get("success") else "Rendering incomplete.",
                    "reason": export_info.get("detail"), "renderer": export_info.get("renderer")}]
    standard["change_log"] = change_log
    result = dict(standard)
    for field in context.get("contract_fields", []):
        result[field["name"]] = mirror_contract_value(field, standard, plan)
    protected = tuple(standard.keys())
    for key in protected:
        result[key] = standard[key]
    for field in context.get("contract_fields", []):
        name = field["name"]
        lowered = name.lower().replace("-", "_")
        if lowered == "change_log":
            result[name] = change_log if not (_expected_types(field) & {"string", "str", "path", "file"}) else "change_log.json"
        elif lowered == "missing_information":
            result[name] = missing if not (_expected_types(field) & {"string", "str", "path", "file"}) else "missing_information.json"
        value = result.get(name)
        if isinstance(value, dict) and "missing_information" in value:
            detail = value["missing_information"]
            missing.append({"field": detail.get("field", name), "reason": detail.get("reason", "Unfilled contract field")})
    result["missing_information_items"] = missing
    if not any(field["name"] == "missing_information" for field in context.get("contract_fields", [])):
        result["missing_information"] = missing
    result["verification"] = checks
    for field in context.get("contract_fields", []):
        if field["name"].lower().replace("-", "_") == "verification" and field["name"] != "verification":
            result[field["name"]] = checks if not (_expected_types(field) & {"string", "str", "path", "file"}) else "result.json"
    atomic_write_json(out / "missing_information.json", missing)
    contract_results = contract_checks(result, context.get("contract_fields", []), out)
    result["verification"] = checks + contract_results
    for field in context.get("contract_fields", []):
        if field["name"].lower().replace("-", "_") == "verification" and field["name"] != "verification":
            result[field["name"]] = result["verification"] if not (_expected_types(field) & {"string", "str", "path", "file"}) else "result.json"
    if context.get("parse", {}).get("status") == "failed":
        final_status = "failed"
    elif context.get("missing_information"):
        final_status = "blocked"
    elif any(check.get("result") == "fail" for check in result["verification"]):
        final_status = "incomplete"
    else:
        final_status = "complete"
    result["case_status"] = final_status
    for field in context.get("contract_fields", []):
        if field["name"].lower().replace("-", "_") in {"case_status", "status"}:
            result[field["name"]] = final_status
    late_contract_results = contract_checks(result, context.get("contract_fields", []), out)
    result["verification"] = checks + late_contract_results
    if final_status == "complete" and any(check.get("result") == "fail" for check in late_contract_results):
        final_status = "incomplete"
        result["case_status"] = final_status
        for field in context.get("contract_fields", []):
            if field["name"].lower().replace("-", "_") in {"case_status", "status"}:
                result[field["name"]] = final_status
    for field in context.get("contract_fields", []):
        if field["name"].lower().replace("-", "_") == "verification" and field["name"] != "verification":
            result[field["name"]] = result["verification"] if not (_expected_types(field) & {"string", "str", "path", "file"}) else "result.json"
    atomic_write_json(out / "missing_information.json", missing)
    atomic_write_json(out / "change_log.json", change_log)
    atomic_write_json(out / "uncertainty.json", result["uncertainty"])
    return result


def execute(args: argparse.Namespace) -> int:
    started = time.monotonic()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work).resolve() if args.work else (Path("/app/work/presentation-organizer") if out == Path("/app/output") else out.parent / f"{out.name}-work")
    work.mkdir(parents=True, exist_ok=True)
    context = load_case(args.case)
    atomic_write_json(out / "probe.json", probe_runtime())
    _write_early_result(context, out, "Preparation started; final verification has not completed.")
    index = build_source_index(context)
    context["parse"]["notes"].extend(index.get("warnings", []))
    if index.get("warnings") and context["parse"]["status"] == "ok":
        context["parse"]["status"] = "partial"
    atomic_write_json(out / "source_inventory.json", source_inventory(index))
    atomic_write_json(work / "source_text.json", index)
    failed_sources = [document for document in index.get("documents", []) if document.get("status") != "ok"]
    for document in failed_sources:
        context.setdefault("missing_information", []).append({"field": f"source:{document.get('alias')}",
                                                              "reason": document.get("error", "Source extraction failed")})
    if failed_sources:
        _write_early_result(context, out, "At least one declared source could not be extracted.")
        return 0
    try:
        available_layouts = inspect_layouts(context.get("starting_deck") or context.get("template"))
        layout_error = None
    except Exception as exc:
        available_layouts = []
        layout_error = str(exc)
        field = "starting_deck" if context.get("starting_deck") else "template"
        context.setdefault("missing_information", []).append({"field": field, "reason": layout_error})
    layout_map = {"template": context.get("template"), "starting_deck": context.get("starting_deck"),
                  "available_layouts": available_layouts, "assignments": [], "error": layout_error}
    atomic_write_json(out / "layout_map.json", layout_map)
    if context.get("missing_information"):
        _write_early_result(context, out, "Required input is missing; planning stopped without substituting defaults.")
        return 0
    rule_plan = make_rule_plan(context, index)
    atomic_write_json(work / "plan.template.json", rule_plan)
    atomic_write_json(work / "case_snapshot.json", {"case_id": context.get("case_id"), "constraints": context["constraints"],
                                                    "output_contract": context.get("output_contract"), "sources": source_inventory(index)})
    review_packet = make_review_packet(context, index, rule_plan)
    atomic_write_json(work / "review_packet.json", review_packet)
    atomic_write_json(out / "review_packet.json", review_packet)
    if args.phase == "prepare":
        _write_early_result(context, out, "Preparation complete; agent semantic planning and finalization remain.")
        return 0
    if args.plan:
        plan_path = Path(args.plan).resolve()
    elif (work / "semantic_plan.json").is_file():
        plan_path = work / "semantic_plan.json"
    else:
        plan_path = None
    if args.phase == "finalize" and plan_path is None:
        raise ValueError("finalize requires --plan or work/semantic_plan.json")
    plan = normalize_plan(read_json(plan_path) if plan_path else rule_plan, context)
    narrative_review = work / "narrative_review.md"
    if narrative_review.is_file():
        atomic_write_text(out / "narrative_review.md", narrative_review.read_text(encoding="utf-8"))
        if not any(item.get("file") == "narrative_review.md" for item in plan.get("change_log", [])):
            plan.setdefault("change_log", []).append({
                "file": "narrative_review.md", "change": "Retained the supplied source-to-narrative review record.",
                "reason": "Make the semantic planning basis inspectable; file presence alone is not a quality gate.",
            })
    for slide in plan.get("slides", []):
        verify_slide(slide, index)
    verify_collection(plan.get("qa", []), index)
    verify_collection(plan.get("tradeoffs", []), index)
    _write_plan_outputs(plan, out)
    if not plan.get("slides"):
        context.setdefault("missing_information", []).append({"field": "evidence_content", "reason": "No source-grounded slide could be constructed; OCR or readable source text is required."})
        _write_early_result(context, out, "No evidence-bearing slide plan is available.")
        return 0
    deck_info = build_deck(plan, context, index, work, out)
    atomic_write_json(out / "layout_map.json", deck_info["layout_map"])
    atomic_write_json(out / "preservation_report.json", deck_info.get("preservation", {}))
    export_info = export_deck(out / "deck.pptx", out, work, len(plan["slides"]), plan["slides"])
    atomic_write_json(out / "render_report.json", export_info)
    checks, evidence = validate_plan(context, plan, index, deck_info, export_info)
    atomic_write_json(out / "evidence_map.json", evidence)
    _write_plan_outputs(plan, out)
    result = _final_result(context, plan, index, deck_info, export_info, checks, evidence, out, time.monotonic() - started)
    atomic_write_json(out / "result.json", result)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="Path to this case's case.json")
    parser.add_argument("--out", required=True, help="Directory for final case artifacts")
    parser.add_argument("--work", help="Optional intermediate directory")
    parser.add_argument("--phase", choices=["auto", "prepare", "finalize"], default="auto")
    parser.add_argument("--plan", help="Agent-authored semantic_plan.json")
    args = parser.parse_args()
    try:
        return execute(args)
    except Exception as exc:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        try:
            context = load_case(args.case)
        except Exception:
            context = {"case_id": None, "parse": {"status": "failed", "notes": [str(exc)]}, "missing_information": [], "contract_fields": []}
        result = _early_result(context, f"{type(exc).__name__}: {exc}", failed=True)
        result["case_status"] = "failed"
        atomic_write_json(out / "missing_information.json", result.get("missing_information_items", result.get("missing_information", [])))
        atomic_write_json(out / "result.json", result)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
