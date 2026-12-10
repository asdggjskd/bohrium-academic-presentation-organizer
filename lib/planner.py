"""Conservative extractive fallback; the Harness agent should improve this plan."""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .sources import iter_blocks
from .util import as_list, canonical_text, one_line, read_json


def _config() -> dict[str, Any]:
    try:
        return read_json(Path(__file__).resolve().parent.parent / "templates" / "audience_routes.json")
    except Exception:
        return {"routes": {}, "timing_weights": {}}

ROLE_LABELS = {
    "title": "Presentation scope", "problem": "Research problem", "background": "Necessary background",
    "method": "Method and design", "innovation": "Claimed innovation", "result": "Evidence and results",
    "limitation": "Limitations and boundaries", "next_steps": "Risks and next steps", "conclusion": "Take-home conclusion",
    "evidence": "Supporting evidence", "appendix": "Backup evidence",
}
ROLE_PATTERNS = {
    "method": r"method|approach|we propose|experiment|protocol|方法|实验|模型|算法",
    "innovation": r"novel|innovation|for the first time|创新|首次|提出",
    "result": r"result|accuracy|improv|significant|\d+(?:\.\d+)?%|结果|提高|显著|优于",
    "limitation": r"limitation|limited|however|future work|局限|限制|不足|未来",
    "next_steps": r"next step|future work|risk|progress|下一步|风险|进展",
    "problem": r"problem|challenge|question|gap|问题|挑战|研究缺口",
    "background": r"background|previous|prior work|背景|已有研究",
    "conclusion": r"conclusion|in summary|therefore|结论|综上",
}


def _role_for(text: str) -> str:
    scores = {role: len(re.findall(pattern, text, re.I)) for role, pattern in ROLE_PATTERNS.items()}
    role = max(scores, key=scores.get)
    return role if scores[role] else "evidence"


def _match_priority(role: str, text: str) -> float:
    score = float(len(re.findall(ROLE_PATTERNS.get(role, r"a^"), text, re.I)))
    if role == "method":
        score += 4 * bool(re.search(r"proposed|we propose|our method|experimental protocol|the method|本文|提出|实验", text, re.I))
        score -= 2 * bool(re.search(r"previous|prior work|已有|以往", text, re.I))
    elif role == "result":
        score += 2 * bool(re.search(r"\d|结果|显著", text, re.I))
    elif role == "problem":
        score += 2 * bool(re.search(r"research problem|research question|gap|研究问题|缺口", text, re.I))
    return score


def _main_roles(count: int, audience: str) -> list[str]:
    if count <= 0:
        return []
    base = ["title", "problem", "method", "result", "limitation", "conclusion"]
    if count == 1:
        return ["conclusion"]
    if count == 2:
        return ["problem", "result"]
    if count == 3:
        return ["problem", "method", "result"]
    if count == 4:
        return ["problem", "method", "result", "conclusion"]
    if count == 5:
        return ["title", "problem", "method", "result", "conclusion"]
    if count <= len(base):
        return base[:count]
    extra = _config().get("routes", {}).get(audience, {}).get("extra_roles") or ["background", "method", "result", "evidence"]
    roles = base[:-2]
    index = 0
    while len(roles) < count - 2:
        roles.append(extra[index % len(extra)])
        index += 1
    roles.extend(base[-2:])
    return roles[:count]


def _slide_counts(constraints: dict[str, Any], available: int) -> tuple[int, int, list[str]]:
    notes = []
    minutes = constraints.get("duration_minutes") or 10
    derived = max(6, min(12, round(minutes * 60 / 75)))
    count = constraints.get("slide_count")
    mode = constraints.get("slide_mode", "derived")
    scope = constraints.get("slide_scope", "total")
    if count is None:
        main = min(derived, available)
        appendix = min(2, max(0, available - main))
        notes.append(f"No fixed slide count was supplied; derived {main} main slides from the time budget.")
        return main, appendix, notes
    if mode == "exact" and scope == "main":
        main = count
        appendix = min(2, max(0, available - main))
    elif mode == "exact":
        appendix = 2 if count >= 8 else 0
        main = count - appendix
    elif scope == "main":
        main = min(count, derived)
        appendix = min(2, max(0, available - main))
    else:
        total = min(count, derived + 2)
        appendix = 2 if total >= 8 else 0
        main = total - appendix
    if available < main + appendix:
        notes.append("The source has too few extractable evidence blocks for the requested slide count; no text was invented.")
        appendix = max(0, min(appendix, available - main))
        main = min(main, available)
    return max(0, main), max(0, appendix), notes


def allocate_timing(plan: dict[str, Any], constraints: dict[str, Any]) -> dict[str, Any]:
    minutes = constraints.get("duration_minutes")
    target = int(round(minutes * 60)) if minutes else 0
    assumptions = []
    if constraints.get("includes_qa"):
        if constraints.get("qa_minutes") is not None:
            reserve = int(round(constraints["qa_minutes"] * 60))
        else:
            reserve = int(round(target * 0.2))
            assumptions.append("The task includes Q&A but gives no separate Q&A duration; 20% was reserved explicitly as a planning assumption.")
        target = max(0, target - reserve)
    else:
        reserve = 0
    main = [slide for slide in plan.get("slides", []) if slide.get("section", "main") == "main"]
    weights = _config().get("timing_weights") or {"title": 0.5, "method": 1.5, "result": 0.7}
    raw = [target * weights.get(slide.get("role"), 1.0) / max(1e-9, sum(weights.get(item.get("role"), 1.0) for item in main))
           for slide in main]
    seconds = [int(math.floor(value)) for value in raw]
    remainder = target - sum(seconds)
    order = sorted(range(len(main)), key=lambda i: raw[i] - seconds[i], reverse=True)
    for index in order[:remainder]:
        seconds[index] += 1
    for slide, value in zip(main, seconds):
        slide["seconds"] = value
    for slide in plan.get("slides", []):
        if slide.get("section") == "appendix":
            slide["seconds"] = 0
    budget = {"talk_target_seconds": target, "talk_allocated_seconds": sum(seconds),
              "total_case_duration_seconds": int(round(minutes * 60)) if minutes else None,
              "qa_reserved_seconds": reserve, "main_slide_count": len(main),
              "appendix_slide_count": len(plan.get("slides", [])) - len(main),
              "seconds_per_main_slide_average": round(sum(seconds) / len(main), 2) if main else None,
              "allocation_weights": weights, "assumptions": assumptions,
              "slide_count_constraint": {"mode": constraints.get("slide_mode"), "count": constraints.get("slide_count"),
                                         "scope": constraints.get("slide_scope")}}
    plan["time_budget"] = budget
    return budget


def make_rule_plan(context: dict[str, Any], index: dict[str, Any]) -> dict[str, Any]:
    constraints = context["constraints"]
    blocks = list(iter_blocks(index))
    # Prefer informative passages and de-duplicate normalized source text.
    unique = []
    seen = set()
    for block in blocks:
        if block["quote"] not in seen:
            unique.append(block)
            seen.add(block["quote"])
    blocks = unique
    main_count, appendix_count, planning_notes = _slide_counts(constraints, len(blocks))
    roles = _main_roles(main_count, constraints["audience_kind"])
    used: set[int] = set()
    slides = []
    audience = constraints["audience_kind"]
    for position, role in enumerate(roles, 1):
        preferred = [i for i, block in enumerate(blocks) if i not in used and
                     (re.search(ROLE_PATTERNS[role], block["text"], re.I) if role in ROLE_PATTERNS else False)]
        preferred.sort(key=lambda i: _match_priority(role, blocks[i]["text"]), reverse=True)
        fallback = [i for i, block in enumerate(blocks) if i not in used]
        if not (preferred or fallback):
            break
        chosen = (preferred or fallback)[0]
        used.add(chosen)
        block = blocks[chosen]
        claim = one_line(re.sub(r"^#+\s*", "", block["text"]), 220)
        slide = {
            "id": f"S{position:02d}", "section": "main", "role": role,
            "title": ROLE_LABELS[role], "claim": claim, "on_slide": [claim],
            "evidence_strength": "weak" if role == "limitation" and re.search(r"may|might|possible|可能", claim, re.I) else "moderate",
            "evidence": [{key: block[key] for key in ("source", "quote", "page", "line") if key in block}],
            "selection_reason": f"Extractive fallback for the {role} role in a {audience} route.",
            "visual": {"type": "none"}, "notes": {},
        }
        if role in {"method", "result"} and block["suffix"] == ".pdf":
            document = next(doc for doc in index["documents"] if doc["alias"] == block["source"])
            page = next((p for p in document["pages"] if p["page"] == block.get("page")), {})
            if page.get("images"):
                largest = max(page["images"], key=lambda image: abs((image["bbox"][2] - image["bbox"][0]) * (image["bbox"][3] - image["bbox"][1])))
                slide["visual"] = {"type": "source_crop", "source": block["source"], "page": block["page"],
                                   "bbox": largest["bbox"],
                                   "caption": f"Original image block from source page {block['page']}; the claim is mapped separately."}
            elif page.get("image_count"):
                slide["visual"] = {"type": "source_page", "source": block["source"], "page": block["page"],
                                   "caption": f"Original source page {block['page']} for visual inspection; the claim is mapped separately."}
        slides.append(slide)
    for position in range(appendix_count):
        remaining = [i for i in range(len(blocks)) if i not in used]
        if not remaining:
            break
        chosen = remaining[0]
        used.add(chosen)
        block = blocks[chosen]
        claim = one_line(block["text"], 220)
        slides.append({"id": f"A{position + 1:02d}", "section": "appendix", "role": "appendix",
                       "title": "Backup: " + _role_for(block["text"]).replace("_", " "), "claim": claim,
                       "on_slide": [claim], "evidence_strength": "moderate",
                       "evidence": [{key: block[key] for key in ("source", "quote", "page", "line") if key in block}],
                       "selection_reason": "Reserved for questions rather than added to the timed narrative.",
                       "visual": {"type": "none"}, "notes": {}})
    for position, slide in enumerate(slides):
        next_role = slides[position + 1]["role"] if position + 1 < len(slides) else "questions"
        slide["notes"] = {"transition": f"Next, connect this page to {next_role.replace('_', ' ')}.",
                          "emphasis": "Emphasize the stated evidence strength and keep the interpretation within the cited passage.",
                          "pause": "Pause after the central statement before giving the source locator.",
                          "delivery": f"Explain why this evidence matters to the {audience} audience without reading the slide."}
    audience_text = canonical_text(constraints.get("audience_raw")) or "Unspecified audience"
    route = _config().get("routes", {}).get(audience, {})
    prior = "Audience description from the case; terminology is limited to the selected claims."
    concerns = route.get("priority", "Problem motivation, essential method, core evidence, and limitations")
    plan = {
        "schema_version": "1",
        "planner": "rule_based",
        "report_goal": constraints["report_goal"],
        "language": constraints.get("language", "en"),
        "requested_font": constraints.get("requested_font"),
        "audience": {"kind": audience, "description": audience_text, "prior_knowledge": prior,
                     "concerns": [concerns], "anticipated_objections": ["Does each interpretation follow from the cited evidence?"],
                     "terminology_scope": "Define only terminology necessary for the selected claims."},
        "slides": slides,
        "tradeoffs": [],
        "qa": [],
        "contract_values": {},
        "change_log": [{"file": "semantic_plan.json", "change": "Created a conservative extractive fallback.", "reason": "No agent-authored plan was supplied."}],
        "uncertainty": ["The fallback is extractive and has not received agent-level scientific or narrative review."] + planning_notes,
    }
    allocate_timing(plan, constraints)
    for block in blocks[:12]:
        if any(block["quote"] == slide["evidence"][0]["quote"] for slide in slides if slide.get("evidence")):
            continue
        plan["tradeoffs"].append({"omitted": one_line(block["text"], 180),
                                  "reason": "Lower priority for this audience and time budget than the selected main-line evidence.",
                                  "destination": "omitted",
                                  "evidence": [{key: block[key] for key in ("source", "quote", "page", "line") if key in block}]})
        if len(plan["tradeoffs"]) >= 6:
            break
    categories = ["method rationale", "data support", "controls", "limitations", "interpretation", "reproducibility", "generalizability", "evidence strength"]
    usable = [slide for slide in slides if slide.get("evidence")]
    backups = [slide["id"] for slide in slides if slide.get("section") == "appendix"]
    for number in range(8 if usable else 0):
        slide = usable[number % len(usable)]
        plan["qa"].append({"id": f"Q{number + 1:02d}", "category": categories[number],
                           "question": f"What should be checked about {categories[number]} when interpreting {slide['id']}?",
                           "answer_points": [slide["claim"], "State the evidence strength and do not generalize beyond the cited passage."],
                           "support_slide_ids": [slide["id"]], "backup_slide_ids": backups[:1],
                           "evidence": slide["evidence"]})
    return plan


def normalize_plan(plan: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    plan.setdefault("schema_version", "1")
    plan.setdefault("planner", "agent")
    plan.setdefault("report_goal", context["constraints"]["report_goal"])
    plan.setdefault("language", context["constraints"].get("language", "en"))
    plan.setdefault("requested_font", context["constraints"].get("requested_font"))
    plan.setdefault("audience", {})
    plan["audience"].setdefault("kind", context["constraints"]["audience_kind"])
    plan["audience"].setdefault("description", canonical_text(context["constraints"].get("audience_raw")))
    for key in ("prior_knowledge", "concerns", "anticipated_objections", "terminology_scope"):
        plan["audience"].setdefault(key, "Not specified; see uncertainty." if key in {"prior_knowledge", "terminology_scope"} else [])
    plan.setdefault("slides", [])
    plan.setdefault("tradeoffs", [])
    plan.setdefault("qa", [])
    plan.setdefault("contract_values", {})
    plan.setdefault("change_log", [])
    plan.setdefault("uncertainty", [])
    for index, slide in enumerate(plan["slides"], 1):
        slide.setdefault("id", f"S{index:02d}")
        slide.setdefault("section", "main")
        slide.setdefault("role", "evidence")
        slide.setdefault("title", ROLE_LABELS.get(slide["role"], "Evidence"))
        slide.setdefault("on_slide", [slide.get("claim", "")])
        slide.setdefault("evidence_strength", "moderate")
        slide.setdefault("evidence", [])
        slide.setdefault("selection_reason", "Not supplied.")
        slide.setdefault("visual", {"type": "none"})
        slide.setdefault("notes", {})
    allocate_timing(plan, context["constraints"])
    return plan
