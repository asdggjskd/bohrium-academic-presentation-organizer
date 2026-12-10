"""Read the organizer's case without assuming frozen field names."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .util import as_list, canonical_text, is_nonempty, read_json, walk_items

SOURCE_SUFFIXES = {".pdf", ".pptx", ".md", ".txt", ".csv", ".json"}
CONTRACT_KEYS = {"output_contract", "output-contract", "outputcontract", "contract", "contracts"}
AUDIENCE_KEYS = {"audience", "target_audience", "listeners", "listener", "targetaudience"}
DURATION_KEYS = {"duration_minutes", "time_minutes", "minutes", "talk_minutes", "presentation_minutes", "duration_hours", "duration", "time_limit"}
SLIDE_KEYS = {"slide_count", "slides_count", "n_slides", "num_slides", "page_count", "max_slides", "slide_limit", "slides"}


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _find_contract(value: Any) -> Any:
    if not isinstance(value, dict):
        return None
    for key, item in value.items():
        if _key(str(key)) in CONTRACT_KEYS:
            return item
    for item in value.values():
        if isinstance(item, dict):
            found = _find_contract(item)
            if found is not None:
                return found
    return None


def _field(name: str, definition: Any = None) -> dict[str, Any]:
    expected = "any"
    required = True
    description = ""
    hint = None
    if isinstance(definition, str):
        hint = definition
        if definition.lower() in {"string", "str", "path", "file", "number", "integer", "boolean", "object", "array", "list"}:
            expected = definition.lower()
        else:
            description = definition
    elif isinstance(definition, dict):
        raw_type = definition.get("type", definition.get("value_type", "any"))
        expected = "|".join(str(item).lower() for item in raw_type) if isinstance(raw_type, list) else str(raw_type)
        required = bool(definition.get("required", True))
        description = str(definition.get("description", definition.get("desc", "")))
        hint = definition.get("filename", definition.get("path", definition.get("default")))
    return {"name": name, "type": expected, "required": required, "description": description, "hint": hint}


def contract_fields(contract: Any) -> list[dict[str, Any]]:
    if contract is None:
        return []
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(_field(item))
            elif isinstance(item, dict):
                name = next((item[k] for k in ("name", "key", "field", "id") if item.get(k)), None)
                if name:
                    fields.append(_field(str(name), item))
        return fields
    if isinstance(contract, str):
        names = re.findall(r"`([A-Za-z_][A-Za-z0-9_-]*)`", contract)
        return [_field(name) for name in dict.fromkeys(names)]
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        required_names = set(as_list(contract.get("required")))
        return [dict(_field(str(name), definition), required=(str(name) in required_names or not required_names))
                for name, definition in contract["properties"].items()]
    for container in ("fields", "outputs", "required_outputs"):
        if container in contract:
            return contract_fields(contract[container])
    return [_field(str(name), definition) for name, definition in contract.items()]


def _search_values(case: dict[str, Any], names: set[str]) -> list[tuple[tuple[str, ...], Any]]:
    matches = []
    def visit(value: Any, path: tuple[str, ...] = ()) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                child = path + (str(key),)
                if _key(str(key)) in names:
                    matches.append((child, item))
                visit(item, child)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                visit(item, path + (str(index),))
    visit(case)
    return matches


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    return float(match.group()) if match else None


def _duration_minutes(value: Any, path: tuple[str, ...] = ()) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number * 60 if path and _key(path[-1]) == "duration_hours" else number
    text = str(value or "").strip().lower()
    match = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(hours?|hrs?|小时|minutes?|mins?|分钟|分)?", text)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2) or ""
    if unit in {"hour", "hours", "hr", "hrs", "小时"}:
        number *= 60
    return number


def _boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in {0, 1}:
        return bool(value)
    text = str(value or "").strip().lower()
    if text in {"true", "yes", "1", "included", "是", "包含", "计入"}:
        return True
    if text in {"false", "no", "0", "excluded", "否", "不包含", "不计入"}:
        return False
    return None


def _detect_audience(raw: Any, task_text: str) -> tuple[Any, str]:
    audience = raw
    if not is_nonempty(audience):
        lines = [line.strip(" -#") for line in task_text.splitlines() if re.search(r"audience|听众|组会|答辩|评审", line, re.I)]
        audience = "; ".join(lines[:3])
    # Once the case supplies an audience, generic task prose must not override it.
    text = canonical_text(audience).lower()
    if isinstance(audience, dict):
        explicit = canonical_text(audience.get("type", audience.get("kind", audience.get("role")))).lower()
        if re.search(r"group meeting|lab meeting|组会|课题组成员|合作者", explicit):
            return audience, "group_meeting"
        if re.search(r"defen[cs]e|答辩|学位", explicit):
            return audience, "defense"
        if re.search(r"\breview\b|reviewers?|review panel|evaluators?|评审|审稿|基金", explicit):
            return audience, "review"
        if explicit in {"general", "general audience", "普通听众", "通用"}:
            return audience, "general"
    if re.search(r"group meeting|lab meeting|组会|课题组成员|合作者", text):
        kind = "group_meeting"
    elif re.search(r"defen[cs]e|答辩|学位", text):
        kind = "defense"
    elif re.search(r"\breview\b|reviewers?|review panel|evaluators?|评审|审稿|基金", text):
        kind = "review"
    else:
        kind = "general"
    return audience, kind


def _constraint_rank(item: tuple[tuple[str, ...], Any], preferred: tuple[str, ...]) -> tuple[int, int, int, str]:
    path, _ = item
    leaf = _key(path[-1]) if path else ""
    keys = {_key(part) for part in path}
    source_penalty = 1 if keys & {"source", "sources", "source_material", "paper", "document", "metadata"} else 0
    preference = preferred.index(leaf) if leaf in preferred else len(preferred)
    return source_penalty, preference, len(path), ".".join(path)


def _parse_constraints(case: dict[str, Any], task_text: str) -> dict[str, Any]:
    audience_values = sorted(_search_values(case, AUDIENCE_KEYS),
                             key=lambda item: _constraint_rank(item, ("audience", "target_audience", "listeners")))
    audience, audience_kind = _detect_audience(audience_values[0][1] if audience_values else None, task_text)
    duration_values = sorted(_search_values(case, DURATION_KEYS),
                             key=lambda item: _constraint_rank(item, ("duration_minutes", "talk_minutes", "presentation_minutes",
                                                                      "time_minutes", "duration_hours", "duration", "time_limit", "minutes")))
    minutes = next((n for path, value in duration_values if (n := _duration_minutes(value, path)) is not None and 0 < n <= 600), None)
    if minutes is None:
        matches = list(re.finditer(r"[-+]?\d+(?:\.\d+)?\s*(?:hours?|hrs?|小时|minutes?|mins?|分钟)(?![A-Za-z])", task_text, re.I))
        if matches:
            preferred = [m for m in matches if re.search(r"talk|presentation|报告|汇报|演讲", task_text[max(0, m.start()-60):m.end()+20], re.I)]
            candidate = _duration_minutes((preferred or matches)[0].group())
            if candidate is not None and 0 < candidate <= 600:
                minutes = candidate
    slide_values = sorted(_search_values(case, SLIDE_KEYS),
                          key=lambda item: _constraint_rank(item, ("slide_count", "slides_count", "n_slides", "num_slides",
                                                                  "max_slides", "slide_limit", "slides", "page_count")))
    slide_count = None
    slide_path: tuple[str, ...] = ()
    for path, value in slide_values:
        if isinstance(value, (list, dict)):
            continue
        number = _number(value)
        if number is not None and 1 <= number <= 100:
            slide_count, slide_path = int(number), path
            break
    task_slide_match = None
    if slide_count is None:
        task_slide_match = re.search(r"(\d+)\s*(?:slides?|pages?|页)", task_text, re.I)
        if task_slide_match:
            slide_count = int(task_slide_match.group(1))
    mode = "derived"
    if slide_count is not None:
        key_text = " ".join(slide_path).lower()
        nearby = task_slide_match.string[max(0, task_slide_match.start()-60):task_slide_match.end()+30] if task_slide_match else key_text
        mode = "max" if re.search(r"max|up to|no more than|at most|最多|不超过|上限", nearby, re.I) else "exact"
    scope = "main" if re.search(r"excluding (?:the )?(?:appendix|backup)|appendix (?:is |isn't )?not counted|backup slides? (?:are )?not counted|不含(?:附录|备用)|(?:附录|备用页).*不计", task_text, re.I) else "total"
    qa_minutes = None
    qa_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|分钟)[^\n]{0,25}(?:q&a|questions?|答疑|问答)|(?:q&a|questions?|答疑|问答)[^\n]{0,25}(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|分钟)", task_text, re.I)
    if qa_match:
        qa_minutes = float(next(group for group in qa_match.groups() if group))
    excludes_qa = bool(re.search(r"(?:q&a|questions?|答疑|问答)[^\n]{0,30}(?:is |are )?not included|(?:not included|not including|excluding|without)[^\n]{0,30}(?:q&a|questions?|答疑|问答)|不含(?:问答|答疑)|(?:问答|答疑).*不计入", task_text, re.I))
    includes_qa = False if excludes_qa else bool(re.search(r"(?:including|includes?|含|包含)[^\n]{0,25}(?:q&a|questions?|答疑|问答)|(?:q&a|答疑|问答)[^\n]{0,25}(?:included|包含在内|计入)", task_text, re.I))
    mode_values = _search_values(case, {"slide_mode", "slide_count_mode"})
    if mode_values and str(mode_values[0][1]).lower() in {"exact", "max", "derived"}:
        mode = str(mode_values[0][1]).lower()
    scope_values = _search_values(case, {"slide_scope", "slide_count_scope"})
    if scope_values and str(scope_values[0][1]).lower() in {"main", "total"}:
        scope = str(scope_values[0][1]).lower()
    qa_values = _search_values(case, {"qa_minutes", "question_minutes", "q_a_minutes"})
    if qa_values and (_duration_minutes(qa_values[0][1]) is not None) and _duration_minutes(qa_values[0][1]) >= 0:
        qa_minutes = _duration_minutes(qa_values[0][1])
    included_values = _search_values(case, {"includes_qa", "duration_includes_qa"})
    if included_values and _boolean(included_values[0][1]) is not None:
        includes_qa = _boolean(included_values[0][1])
    language_values = _search_values(case, {"language", "output_language", "locale"})
    language = str(language_values[0][1]) if language_values else "en"
    font_values = _search_values(case, {"font", "font_family", "required_font"})
    requested_font = str(font_values[0][1]) if font_values else None
    goal_values = sorted(_search_values(case, {"report_goal", "presentation_goal", "objective", "goal", "purpose"}),
                         key=lambda item: _constraint_rank(item, ("report_goal", "presentation_goal", "objective", "goal", "purpose")))
    goal = goal_values[0][1] if goal_values else "Organize the supplied research into an audience-specific, evidence-bounded presentation."
    return {
        "audience_raw": audience,
        "audience_kind": audience_kind,
        "report_goal": goal,
        "duration_minutes": minutes,
        "slide_count": slide_count,
        "slide_mode": mode,
        "slide_scope": scope,
        "includes_qa": includes_qa,
        "qa_minutes": qa_minutes,
        "language": language,
        "requested_font": requested_font,
    }


def _resolve_file(raw: str, roots: list[Path]) -> Path | None:
    if not raw or re.match(r"^[a-z]+://", raw, re.I):
        return None
    candidate = Path(raw)
    candidates = [candidate] if candidate.is_absolute() else [root / candidate for root in roots]
    for item in candidates:
        try:
            if item.is_file() and item.suffix.lower() in SOURCE_SUFFIXES:
                return item.resolve()
        except OSError:
            continue
    return None


def _discover(case: dict[str, Any], case_path: Path) -> tuple[list[Path], Path | None, Path | None, list[dict[str, str]]]:
    roots = [case_path.parent]
    input_root = Path("/input")
    if input_root.is_dir() and input_root.resolve() not in roots:
        roots.append(input_root.resolve())
    explicit: list[tuple[tuple[str, ...], Path]] = []
    unresolved: list[dict[str, str]] = []
    for path, value in walk_items(case):
        if isinstance(value, str) and Path(value).suffix.lower() in SOURCE_SUFFIXES:
            resolved = _resolve_file(value, roots)
            if resolved:
                explicit.append((path, resolved))
            elif path and not any(_key(part) in CONTRACT_KEYS for part in path):
                key_name = " ".join(path) + " " + " ".join(_key(part) for part in path)
                if re.search(r"template|master|starting|start_deck|input_deck|deck_to_edit|source_deck|sources?|source_material|source_pdf|paper|模板|母版|起始", key_name, re.I):
                    unresolved.append({"field": ".".join(path), "reason": f"Declared input file does not exist or is unreadable: {value}"})
    files = {path for _, path in explicit}
    declared_paths = {path for _, path in explicit}
    declared_science = {path for keys, path in explicit
                        if not re.search(r"template|master|starting|start_deck|input_deck|deck_to_edit|source_deck|模板|母版|起始",
                                         " ".join(keys), re.I) and not any(_key(part) in CONTRACT_KEYS for part in keys)}
    for root in roots:
        if root.is_dir():
            for item in root.rglob("*"):
                try:
                    if not item.is_file() or item.suffix.lower() not in SOURCE_SUFFIXES or item.name in {case_path.name, "case.json", "task.md"}:
                        continue
                    resolved = item.resolve()
                    # Explicit scientific declarations define the evidence scope. Do not
                    # silently promote README/instructions or unrelated text to research evidence.
                    if declared_science and resolved not in declared_paths:
                        continue
                    if item.name.lower().startswith("readme") and resolved not in declared_science:
                        continue
                    files.add(resolved)
                except OSError:
                    continue
    template = next((path for keys, path in explicit if re.search(r"template|master|模板|母版", " ".join(keys), re.I) and path.suffix.lower() == ".pptx"), None)
    starting = next((path for keys, path in explicit if re.search(r"starting|start_deck|input_deck|deck_to_edit|source_deck|起始|原始.*deck", " ".join(keys), re.I) and path.suffix.lower() == ".pptx"), None)
    if template in files:
        files.remove(template)
    ordered = sorted(files, key=lambda p: (p.suffix.lower() != ".pdf", str(p).lower()))
    return ordered, template, starting, unresolved


def load_case(case_path: Path | str) -> dict[str, Any]:
    path = Path(case_path).resolve()
    parse = {"status": "ok", "notes": []}
    missing: list[dict[str, str]] = []
    try:
        case = read_json(path)
        if not isinstance(case, dict):
            raise ValueError("case.json root must be an object")
    except Exception as exc:
        case = {}
        parse = {"status": "failed", "notes": [f"case.json: {exc}"]}
        missing.append({"field": "case.json", "reason": str(exc)})
    task_path = path.with_name("task.md")
    try:
        task_text = task_path.read_text(encoding="utf-8-sig") if task_path.is_file() else ""
    except Exception as exc:
        task_text = ""
        parse["notes"].append(f"task.md: {exc}")
    case_id = case.get("case_id", case.get("id"))
    if not is_nonempty(case_id):
        missing.append({"field": "case_id", "reason": "No case_id or id was supplied."})
    contract = _find_contract(case)
    fields = contract_fields(contract)
    constraints = _parse_constraints(case, task_text)
    sources, template, starting, unresolved = _discover(case, path)
    missing.extend(unresolved)
    if not sources and not starting:
        missing.append({"field": "source_material", "reason": "No readable PDF, PPTX, Markdown, text, CSV, or JSON source was found."})
    if not is_nonempty(constraints["audience_raw"]):
        missing.append({"field": "audience", "reason": "Audience is absent from both case.json and task.md."})
    if constraints["duration_minutes"] is None:
        missing.append({"field": "duration_minutes", "reason": "Presentation duration is absent or not parseable."})
    for field_path, value in _search_values(case, SLIDE_KEYS):
        if not isinstance(value, (list, dict)) and _number(value) is not None and not 1 <= _number(value) <= 100:
            missing.append({"field": ".".join(field_path), "reason": f"Slide count is outside the supported positive range: {value}"})
    if parse["status"] == "ok" and parse["notes"]:
        parse["status"] = "partial"
    return {
        "case_path": str(path),
        "input_root": str(path.parent),
        "case": case,
        "case_id": case_id,
        "task_text": task_text,
        "output_contract": contract,
        "contract_fields": fields,
        "constraints": constraints,
        "sources": [str(p) for p in sources],
        "template": str(template) if template else None,
        "starting_deck": str(starting) if starting else None,
        "parse": parse,
        "missing_information": missing,
    }
