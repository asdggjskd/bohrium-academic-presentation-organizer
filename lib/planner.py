"""Source-grounded, audience-specific extractive presentation planning."""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .sources import iter_blocks
from .util import as_list, canonical_text, comparable_text, read_json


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
    "method": r"method|approach|we propose|experiment|protocol|procedure|configuration|方法|实验|模型|算法",
    "innovation": r"novel|innovation|for the first time|创新|首次|提出",
    "result": r"result|accuracy|improv|reduc|significant|\d+(?:\.\d+)?%|结果|提高|降低|显著|优于",
    "limitation": r"limitation|limited|however|does not establish|may not|局限|限制|不足",
    "next_steps": r"next step|future work|risk|progress|should repeat|下一步|风险|进展",
    "problem": r"problem|challenge|question|gap|问题|挑战|研究缺口",
    "background": r"background|previous|prior work|背景|已有研究",
    "conclusion": r"conclusion|in summary|therefore|结论|综上",
}
DESIGN_PATTERN = re.compile(
    r"control|baseline|compar(?:e|ed|ison)|protocol|randomi[sz]|cohort|sample|workload|seed|"
    r"same .*limit|identical|ablat|disabled|replicat|configuration|对照|基线|样本|随机|复现|实验设计", re.I)
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")
LABEL_PATTERN = re.compile(r"\b(Figure|Fig\.?|Table)\s*(\d+(?:\.\d+)*)([A-Za-z]?)\b", re.I)
NEGATED_REPLICATION_PATTERN = re.compile(
    r"\b(?:not|never|no|without|failed(?:\s+to)?|unsuccessful|discordant|did not|does not|has not|have not|lacks?|lacked|missing)\s+"
    r"(?:[A-Za-z,-]+\s+){0,6}replicat(?:ed|ions?)\b|"
    r"\breplicat(?:ed|ions?)\b\s+(?:[A-Za-z,-]+\s+){0,4}(?:not|never|failed|failure|absent|unavailable|unsuccessful|discordant)\b|"
    r"\bnon-replicat(?:ed|ions?)\b|未(?:能|经)?重复验证|没有重复验证|复现失败", re.I)
HEDGE_PATTERN = re.compile(
    r"\bpreliminary\b|\blimited\b|\bmay\b|\bmight\b|\bsuggest(?:s|ed|ive)?\b|"
    r"\bpossible\b|\buncertain\b|\bonly (?:the|this|one|a|an)\b|\bone workload\b|\bsingle (?:study|experiment|site|dataset)\b|"
    r"does not establish|does not demonstrate|not generali[sz]e|初步|有限|可能|提示|单一|尚不能", re.I)
STRONG_PATTERN = re.compile(
    r"replicat(?:ed|ion)|multiple independent|independent (?:cohorts|datasets|sites)|"
    r"consistent across (?:multiple|several)|robust across (?:multiple|several)|多中心|独立队列|重复验证", re.I)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "could", "did", "do", "does",
    "for", "from", "had", "has", "have", "how", "in", "into", "is", "it", "its", "may", "might", "must",
    "no", "not", "of", "on", "only", "or", "our", "should", "so", "than", "that", "the", "their", "then",
    "there", "these", "this", "those", "through", "to", "under", "use", "used", "using", "was", "we", "were",
    "what", "when", "where", "which", "while", "who", "will", "with", "without", "would", "figure", "fig",
    "table", "show", "shown", "shows", "study", "studies", "paper", "data", "method", "methods", "result",
    "results", "analysis", "approach", "proposed", "example", "synthetic", "supplied", "claim", "evidence",
    "research", "experiment", "experimental", "performance", "effect", "effects", "compared", "comparison",
}
QA_FOCUS = {
    "group_meeting": ["mechanism", "reproducibility", "controls", "data support", "next steps", "limitations",
                      "interpretation", "generalizability", "evidence strength"],
    "defense": ["mechanism", "controls", "data support", "interpretation", "limitations", "reproducibility",
                "evidence strength", "generalizability", "next steps"],
    "review": ["data support", "controls", "limitations", "evidence strength", "mechanism", "reproducibility",
               "generalizability", "interpretation", "next steps"],
    "general": ["interpretation", "mechanism", "data support", "limitations", "controls", "generalizability",
                "reproducibility", "evidence strength", "next steps"],
}
BACKUP_ROLES = {
    "mechanism": {"method", "innovation"}, "data support": {"result", "evidence"},
    "controls": {"method", "result", "evidence"}, "limitations": {"limitation", "result"},
    "interpretation": {"conclusion", "result", "evidence"}, "reproducibility": {"method", "next_steps", "evidence"},
    "generalizability": {"limitation", "next_steps", "result"}, "evidence strength": {"result", "evidence", "limitation"},
    "next steps": {"next_steps", "limitation", "method"},
}


def _role_for(text: str) -> str:
    scores = {role: len(re.findall(pattern, text, re.I)) for role, pattern in ROLE_PATTERNS.items()}
    if NUMBER_PATTERN.search(text) and re.search(r"reduc|improv|increase|decrease|from .+ to|accuracy|显著|提高|降低|优于", text, re.I):
        scores["result"] += 3
    if re.search(r"\blimitation\b|\blimited\b|does not establish|may not generali[sz]e|局限|不足|尚不能", text, re.I):
        scores["limitation"] += 2
    role = max(scores, key=scores.get)
    return role if scores[role] else "evidence"


def _match_priority(role: str, text: str) -> float:
    score = float(len(re.findall(ROLE_PATTERNS.get(role, r"a^"), text, re.I)))
    if role == "method":
        score += 4 * bool(re.search(r"proposed|we propose|our method|experimental protocol|the method|本文|提出|实验", text, re.I))
        score += 1.5 * bool(DESIGN_PATTERN.search(text))
        score -= 2 * bool(re.search(r"previous|prior work|已有|以往", text, re.I))
    elif role in {"result", "evidence"}:
        score += 2 * bool(NUMBER_PATTERN.search(text))
        score += 1.25 * bool(DESIGN_PATTERN.search(text))
    elif role == "problem":
        score += 2 * bool(re.search(r"research problem|research question|gap|研究问题|缺口", text, re.I))
    elif role == "limitation":
        score += 1.5 * bool(HEDGE_PATTERN.search(text))
    elif role == "next_steps":
        score += 1.5 * bool(re.search(r"should|must|repeat|future|next|应当|需要", text, re.I))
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


def allocate_timing(plan: dict[str, Any], constraints: dict[str, Any]) -> dict[str, Any]:
    total, target, reserve, assumptions = _time_targets(constraints)
    main = [slide for slide in plan.get("slides", []) if slide.get("section", "main") == "main"]
    audience = str(plan.get("audience", {}).get("kind") or constraints.get("audience_kind") or "general")
    config = _config()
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


def _evidence(block: dict[str, Any]) -> dict[str, Any]:
    return {key: block[key] for key in ("source", "source_id", "quote", "page", "line") if key in block}


def _claim_units(text: str) -> list[str]:
    cleaned = canonical_text(re.sub(r"^#+\s*", "", canonical_text(text)))
    if not cleaned:
        return []
    protected = re.sub(r"\bFig\.", "Fig<DOT>", cleaned, flags=re.I)
    sentences = re.split(r"(?<=[.!?。！？])\s+", protected)
    units: list[str] = []
    for sentence in sentences:
        sentence = canonical_text(sentence.replace("<DOT>", "."))
        if not sentence:
            continue
        clauses = [canonical_text(item) for item in re.split(r"\s*[;；]\s*", sentence) if canonical_text(item)]
        units.extend(clauses if len(clauses) > 1 else [sentence])
    return list(dict.fromkeys(units)) or [cleaned]


def _best_claim_unit(block: dict[str, Any], role: str, concise: bool = False) -> str:
    units = _claim_units(block.get("text", ""))
    if not units:
        return canonical_text(block.get("text", ""))
    def score(unit: str) -> tuple[float, float, int]:
        priority = _match_priority(role, unit) if role not in {"title", "appendix"} else 0.0
        priority += 0.8 * bool(NUMBER_PATTERN.search(unit)) + 0.8 * bool(DESIGN_PATTERN.search(unit))
        length_penalty = len(unit) / (180.0 if concise else 1200.0)
        too_long = 1 if concise and len(unit) > 320 else 0
        return priority - length_penalty, -abs(len(unit) - (150 if concise else 260)), -too_long
    return max(units, key=score)


def _content_tokens(text: Any) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}", canonical_text(text).lower())
    return {word for word in words if word not in STOPWORDS and not word.isdigit() and len(word) >= 3}


def _concern_relevance(text: str, concerns: list[str]) -> float:
    concern_text = " ".join(concerns)
    shared = _content_tokens(text) & _content_tokens(concern_text)
    score = float(min(4, len(shared)))
    for pattern, weight in ((r"control|baseline|对照", 1.5), (r"reproduc|seed|configuration|复现", 1.5),
                            (r"limit|generaliz|外推|局限", 1.25), (r"\d|numerical|variability|数值", 0.75)):
        if re.search(pattern, concern_text, re.I) and re.search(pattern, text, re.I):
            score += weight
    return score


def _global_candidate_score(block: dict[str, Any], audience: str, concerns: list[str]) -> float:
    text = block.get("text", "")
    role = _role_for(text)
    route = _config().get("routes", {}).get(audience, {})
    role_weight = route.get("timing_weights", {}).get(role, 1.0)
    try:
        role_weight = float(role_weight)
    except (TypeError, ValueError, OverflowError):
        role_weight = 1.0
    return (_match_priority(role, text) + 0.8 * bool(NUMBER_PATTERN.search(text)) +
            0.9 * bool(DESIGN_PATTERN.search(text)) + 0.35 * role_weight + _concern_relevance(text, concerns))


def _topic_words(text: str, limit: int = 5) -> str:
    tokens = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}", canonical_text(text)):
        lowered = token.lower()
        if lowered in STOPWORDS or lowered in {item.lower() for item in tokens}:
            continue
        tokens.append(token)
        if len(tokens) >= limit:
            break
    return " / ".join(tokens) or "the cited source passage"


def _fragment(text: str, limit: int = 90) -> str:
    cleaned = canonical_text(text).strip()
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit]
    boundary = max(cut.rfind(" "), cut.rfind("；"), cut.rfind(";"), cut.rfind("，"), cut.rfind(","))
    if boundary >= limit // 2:
        cut = cut[:boundary]
    return cut.strip(" ,;；，:")


def _slide_title(role: str, claim: str) -> str:
    label = ROLE_LABELS.get(role, "Evidence")
    if role == "title":
        return label
    fragment = _fragment(claim, 68).rstrip(".。")
    if len(claim) <= 78 or comparable_text(fragment) == comparable_text(claim):
        fragment = _topic_words(claim, 4)
    return f"{label} — {fragment}" if fragment else label


def _strength(text: str) -> tuple[str, str]:
    hedge = HEDGE_PATTERN.search(text)
    if hedge:
        cue = hedge.group(0)
        return "weak", (f"The sourced wording contains the preliminary/limited/hedged cue {cue!r}; the claim is therefore "
                        "presented as weak and bounded rather than as a settled effect.")
    negated_replication = NEGATED_REPLICATION_PATTERN.search(text)
    strong = STRONG_PATTERN.search(text)
    if strong and not negated_replication:
        return "strong", (f"The source explicitly reports converging or replicated evidence ({strong.group(0)!r}); "
                          "this upgrade requires that design cue and is never based on 'significant' alone.")
    if negated_replication:
        return "moderate", ("The direct passage negates or withholds replication; it cannot support a strong rating. "
                            "The fallback therefore retains a conservative moderate rating.")
    return "moderate", ("No preliminary, limited, hedged, or replicated/converging-evidence cue was detected; a single sourced "
                        "passage remains moderate by default, and 'significant' alone never upgrades it to strong.")


def _new_slide(slide_id: str, section: str, role: str, block: dict[str, Any], reason: str) -> dict[str, Any]:
    claim = _best_claim_unit(block, role)
    strength, basis = _strength(" ".join([claim, block.get("text", "")]))
    topic_role = _role_for(block.get("text", ""))
    return {
        "id": slide_id, "section": section, "role": role, "topic_role": topic_role,
        "title": _slide_title(role, claim), "claim": claim, "on_slide": [claim],
        "evidence_strength": strength, "strength_basis": basis, "evidence": [_evidence(block)],
        "selection_reason": reason, "visual": {"type": "none", "relevance": "Not evaluated yet."}, "notes": {},
    }


def _add_supporting_bullets(slides: list[dict[str, Any]], blocks: list[dict[str, Any]], used: set[int],
                            audience: str, concerns: list[str]) -> None:
    for slide in slides:
        role = slide.get("topic_role") if slide.get("section") == "appendix" else slide.get("role")
        if role in {"title", "appendix"}:
            continue
        candidates = []
        for index, block in enumerate(blocks):
            if index in used:
                continue
            text = block.get("text", "")
            actual = _role_for(text)
            if actual != role and _match_priority(str(role), text) <= 0:
                continue
            support = _best_claim_unit(block, str(role), concise=True)
            if comparable_text(support) == comparable_text(slide.get("claim")):
                continue
            shared = _content_tokens(support) & _content_tokens(slide.get("claim"))
            union = _content_tokens(support) | _content_tokens(slide.get("claim"))
            if union and len(shared) / len(union) > 0.85:
                continue
            score = _match_priority(str(role), text) + _concern_relevance(text, concerns)
            score += 0.6 * bool(NUMBER_PATTERN.search(text)) + 0.6 * bool(DESIGN_PATTERN.search(text))
            score -= max(0, len(support) - 240) / 200.0
            candidates.append((score, -index, index, block, support))
        if not candidates:
            continue
        _, _, index, block, support = max(candidates, key=lambda item: (item[0], item[1]))
        used.add(index)
        slide["on_slide"] = [slide["claim"], support]
        slide["evidence"].append(_evidence(block))
        combined = " ".join([slide["claim"], support] + [item.get("quote", "") for item in slide["evidence"]])
        slide["evidence_strength"], slide["strength_basis"] = _strength(combined)
        slide["selection_reason"] += " A separate same-role source block supplies the single supporting bullet and its evidence."


def _label_key(text: Any) -> str | None:
    match = LABEL_PATTERN.search(canonical_text(text))
    if not match:
        return None
    kind = "table" if match.group(1).lower() == "table" else "figure"
    return f"{kind}:{match.group(2)}{match.group(3).upper()}"


def _asset_records(index: dict[str, Any]) -> list[dict[str, Any]]:
    raw = index.get("assets", [])
    if isinstance(raw, dict):
        records = []
        for key, value in raw.items():
            if isinstance(value, dict):
                records.append(dict(value) | {"asset_id": value.get("asset_id", key)})
        return records
    return [asset for asset in as_list(raw) if isinstance(asset, dict)]


def _same_source(asset: dict[str, Any], evidence: dict[str, Any]) -> bool:
    source_id = evidence.get("source_id")
    if source_id is not None and asset.get("source_id") is not None:
        return str(source_id) == str(asset.get("source_id"))
    source = evidence.get("source")
    return source is None or str(source) == str(asset.get("source"))


def _visual_for_slide(slide: dict[str, Any], assets: list[dict[str, Any]]) -> tuple[dict[str, Any], str | None]:
    evidence = [item for item in as_list(slide.get("evidence")) if isinstance(item, dict)]
    if not evidence:
        return {"type": "none", "relevance": "No sourced evidence is available for visual matching."}, None
    references: list[tuple[str, dict[str, Any]]] = []
    for item in evidence:
        quote = str(item.get("quote", ""))
        for match in LABEL_PATTERN.finditer(quote):
            references.append((_label_key(match.group(0)) or "", item))
    primary = evidence[0]
    for match in LABEL_PATTERN.finditer(str(slide.get("claim", ""))):
        references.append((_label_key(match.group(0)) or "", primary))
    if references:
        explicit_matches: list[tuple[dict[str, Any], str]] = []
        ambiguous = False
        for key, reference in references:
            candidates = [asset for asset in assets if _label_key(asset.get("label") or asset.get("caption")) == key
                          and _same_source(asset, reference)]
            same_page = [asset for asset in candidates if reference.get("page") is not None
                         and str(asset.get("page")) == str(reference.get("page"))]
            if same_page:
                candidates = same_page
            if not candidates:
                ambiguous = True
                continue
            if len(candidates) > 1:
                ambiguous = True
                continue
            explicit_matches.append((candidates[0], key))
        unique = {str(asset.get("asset_id")): (asset, key) for asset, key in explicit_matches}
        if len(unique) == 1 and not ambiguous:
            asset, key = next(iter(unique.values()))
            visual_type = "source_crop" if asset.get("crop_available") is True else "source_page"
            visual = {"type": visual_type, "asset_id": asset.get("asset_id"), "source": asset.get("source"),
                      "page": asset.get("page"), "bbox": asset.get("bbox"), "caption": asset.get("caption"),
                      "label": asset.get("label"),
                      "relevance": f"Explicit {key.replace(':', ' ')} reference in the claim/evidence; exact asset label and source match."}
            return visual, None
        reason = (f"{slide['id']}: An explicit Figure/Fig./Table reference was ambiguous or had no exact same-source asset; "
                  "no substitute visual was selected.")
        return {"type": "none", "relevance": reason}, reason

    claim_tokens = _content_tokens(slide.get("claim", ""))
    candidates = []
    for asset in assets:
        if not _same_source(asset, primary):
            continue
        shared = claim_tokens & _content_tokens(asset.get("caption", ""))
        if len(shared) < 2 or not any(len(token) >= 5 for token in shared):
            continue
        score = len(shared) + sum(min(len(token), 12) for token in shared) / 100.0
        candidates.append((score, len(shared), asset, shared))
    if not candidates:
        reason = (f"{slide['id']}: No explicit Figure/Fig./Table label or reliable same-source caption/claim non-stopword "
                  "overlap matched an asset; visual remains none.")
        return {"type": "none", "relevance": reason}, reason
    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, _, asset, shared = candidates[0]
    if len(candidates) > 1 and candidates[1][0] >= best_score * 0.9:
        reason = f"{slide['id']}: Multiple caption matches were similarly relevant; no visual was chosen by arbitrary ranking."
        return {"type": "none", "relevance": reason}, reason
    if asset.get("crop_available") is not True:
        reason = (f"{slide['id']}: Caption overlap was relevant, but crop_available is false and there is no explicit label "
                  "reference; a source-page fallback was not used.")
        return {"type": "none", "relevance": reason}, reason
    visual = {"type": "source_crop", "asset_id": asset.get("asset_id"), "source": asset.get("source"),
              "page": asset.get("page"), "bbox": asset.get("bbox"), "caption": asset.get("caption"),
              "label": asset.get("label"),
              "relevance": "Reliable caption/claim non-stopword overlap: " + ", ".join(sorted(shared)) + "."}
    return visual, None


def _audience_profile(constraints: dict[str, Any]) -> dict[str, Any]:
    audience = str(constraints.get("audience_kind") or "general")
    raw = constraints.get("audience_raw")
    route = _config().get("routes", {}).get(audience, {})
    route_priority = route.get("priority", "Problem motivation, essential method, core evidence, and limitations")
    route_background = route.get("background", "Define only background needed for the selected claims")
    if isinstance(raw, dict):
        description_parts = []
        for key in ("type", "kind", "role", "description", "background"):
            value = canonical_text(raw.get(key))
            if value:
                description_parts.append(f"{key.replace('_', ' ')}: {value}")
        description = "; ".join(description_parts) or "Structured audience description supplied in the case"
        prior_value = raw.get("prior_knowledge", raw.get("knowledge", raw.get("expertise")))
        prior = canonical_text(prior_value) or route_background
        raw_concerns = raw.get("concerns", raw.get("priorities", raw.get("questions")))
        concerns = [canonical_text(item) for item in as_list(raw_concerns) if canonical_text(item)]
        if not concerns:
            concerns = [route_priority]
        objections = [canonical_text(item) for item in as_list(raw.get("anticipated_objections")) if canonical_text(item)]
        if not objections:
            objections = [f"Do the sourced claims adequately address the audience concern about {concern}?"
                          for concern in concerns[:4]]
        terminology = canonical_text(raw.get("terminology_scope"))
        if not terminology:
            terminology = f"{route_background}. Calibrate definitions to the stated prior knowledge: {prior}."
    else:
        description = canonical_text(raw) or "Unspecified audience"
        prior = route_background
        concerns = [route_priority]
        objections = ["Does each interpretation follow from the cited evidence and address the stated audience priorities?"]
        terminology = f"{route_background}. Define only terminology necessary for the selected claims."
    return {"kind": audience, "description": description, "prior_knowledge": prior,
            "concerns": concerns, "anticipated_objections": objections, "terminology_scope": terminology,
            "route_priority": route_priority, "route_background": route_background}


def _speaker_notes(slide: dict[str, Any], next_slide: dict[str, Any] | None, profile: dict[str, Any]) -> dict[str, str]:
    title = str(slide.get("title", ROLE_LABELS.get(slide.get("role"), "Evidence")))
    next_title = str(next_slide.get("title")) if next_slide else "audience questions and evidence boundaries"
    next_role = str(next_slide.get("role")) if next_slide else "questions"
    topic = _topic_words(str(slide.get("claim", "")))
    next_topic = _topic_words(str(next_slide.get("claim", ""))) if next_slide else "unresolved questions"
    concern = str(profile.get("concerns", ["evidence boundaries"])[0])
    source = (slide.get("evidence") or [{}])[0].get("source", "the cited source")
    return {
        "transition": (f"Close the {slide.get('role')} argument on “{title}” by naming the unresolved link from {topic} "
                       f"to {next_topic}; then open “{next_title}” as the {next_role} step rather than as an unrelated page."),
        "emphasis": (f"On “{title}”, distinguish what the source says about {topic} from inference, state the "
                     f"{slide.get('evidence_strength', 'moderate')} basis, and point to {source} when addressing {concern}."),
        "pause": (f"After the {slide.get('role')} comparison involving {topic}, pause before “{next_title}” so listeners can "
                  f"check the stated numerical/design detail or its absence; do not fill the pause with an unsupported explanation."),
        "delivery": (f"For {profile.get('kind')} listeners whose preparation is {profile.get('prior_knowledge')}, use the "
                     f"{slide.get('seconds', 0)} seconds to explain {topic} through their concern about {concern}, then hand off "
                     f"explicitly to “{next_title}”."),
    }


def _qa_prompt(category: str, title: str, topic: str) -> str:
    prompts = {
        "mechanism": "which mechanism links the stated design to the outcome, and which quoted observation actually tests that link rather than merely describing it?",
        "data support": "do the reported values, workload or population, and variability support the magnitude of this statement, and which necessary quantity is not reported?",
        "controls": "does the named comparison isolate the proposed factor, or could an unmeasured confounder or missing baseline explain the contrast?",
        "limitations": "which source-stated constraint most narrows this conclusion, and what stronger interpretation must therefore be withheld?",
        "interpretation": "is the interpretation separable from the observation, and what alternative reading remains compatible with the same quoted passage?",
        "reproducibility": "are the configuration, workload or dataset, seed, and evaluation steps specified well enough to reproduce this statement, and which detail remains unavailable?",
        "generalizability": "which population, workload, hardware, or setting lies outside this evidence, and what prospective test is needed before extrapolation?",
        "evidence strength": "do the design and wording justify the assigned evidence strength, and what additional comparison would be required for a stronger claim?",
        "next steps": "what is the smallest follow-up comparison that would resolve the main risk in this statement, and which decision should wait for that result?",
    }
    return f"For “{topic}” on “{title}”, {prompts[category]}"


def _qa_boundary(category: str, slide: dict[str, Any]) -> str:
    text = " ".join([str(slide.get("claim", ""))] + [str(item) for item in as_list(slide.get("on_slide"))])
    has_number = bool(NUMBER_PATTERN.search(text))
    has_control = bool(re.search(r"control|baseline|compar|disabled|对照|基线", text, re.I))
    boundaries = {
        "mechanism": "Answer only with the design or pathway explicitly quoted. If no perturbation or mediation test is quoted, label any further causal pathway as an untested hypothesis.",
        "data support": ("Use only the numerical values and their stated scope in the claim. Do not add sample size, variance, or significance unless those details are themselves quoted."
                         if has_number else "The selected passage supplies no numerical effect estimate; state that gap rather than inventing a value or uncertainty interval."),
        "controls": ("Credit the comparison or control explicitly named in the passage, but do not infer randomization, blinding, or additional baselines that are not quoted."
                     if has_control else "No explicit control is established by the selected claim; identify that as missing evidence rather than assuming an adequate baseline."),
        "limitations": "Keep the conclusion within the restriction stated in the claim; do not convert an illustrative, preliminary, or bounded observation into demonstrated effectiveness.",
        "interpretation": "Separate the sourced observation from its interpretation. An alternative explanation remains open unless the quoted design directly excludes it.",
        "reproducibility": "Report only configuration, workload, seed, and evaluation details present in the quotations; any absent code, environment, or protocol detail is not reported.",
        "generalizability": "Do not extrapolate beyond the population, workload, hardware, or setting named in the evidence; a broader claim requires a new sourced comparison.",
        "evidence strength": f"Retain the assigned {slide.get('evidence_strength', 'moderate')} rating because {slide.get('strength_basis', 'the selected evidence is bounded')} A significance word alone is not stronger evidence.",
        "next steps": "Treat the follow-up as a test of the stated boundary, not as an already achieved result; no outcome or timeline is inferred unless quoted.",
    }
    return boundaries[category]


def _backup_for_qa(category: str, slide: dict[str, Any], appendix: list[dict[str, Any]]) -> list[str]:
    ranked = []
    query_tokens = _content_tokens(" ".join([category, str(slide.get("claim", ""))] + [str(x) for x in as_list(slide.get("on_slide"))]))
    for backup in appendix:
        role = str(backup.get("topic_role") or _role_for(str(backup.get("claim", ""))))
        role_score = 3 if role in BACKUP_ROLES.get(category, set()) else 0
        backup_text = " ".join([str(backup.get("claim", ""))] + [str(x) for x in as_list(backup.get("on_slide"))])
        lexical = len(query_tokens & _content_tokens(backup_text))
        score = role_score + min(3, lexical)
        if score > 0:
            ranked.append((score, lexical, str(backup.get("id"))))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    if not ranked:
        return []
    best = ranked[0][0]
    return [item[2] for item in ranked if item[0] == best][:2]


def make_rule_plan(context: dict[str, Any], index: dict[str, Any]) -> dict[str, Any]:
    constraints = context["constraints"]
    blocks = list(iter_blocks(index))
    starting_ids = {document.get("source_id") for document in index.get("documents", [])
                    if document.get("source_role") == "starting_deck"}
    has_independent_material = any(document.get("status") == "ok" and document.get("source_role") != "starting_deck"
                                   for document in index.get("documents", []))
    if starting_ids and has_independent_material:
        blocks = [block for block in blocks if block.get("source_id") not in starting_ids]
    unique = []
    seen = set()
    for block in blocks:
        normalized = comparable_text(block.get("quote"))
        if normalized and normalized not in seen:
            unique.append(block)
            seen.add(normalized)
    blocks = unique
    audience = str(constraints["audience_kind"])
    profile = _audience_profile(constraints)
    route = _config().get("routes", {}).get(audience, {})
    planning_concerns = list(profile["concerns"]) + [str(route.get("priority", ""))]
    main_count, appendix_count, planning_notes = _slide_counts(constraints, len(blocks))
    requested_roles = _main_roles(main_count, audience)
    used: set[int] = set()
    slides: list[dict[str, Any]] = []
    for position, requested_role in enumerate(requested_roles, 1):
        remaining = [i for i in range(len(blocks)) if i not in used]
        if not remaining:
            break
        if requested_role == "title":
            preferred = [i for i in remaining if not NUMBER_PATTERN.search(blocks[i].get("text", ""))
                         and _role_for(blocks[i].get("text", "")) not in {"method", "result", "limitation", "conclusion", "next_steps"}]
            chosen = min(preferred or remaining)
            assigned_role = "title"
            reason = f"Selected as the opening scope passage for the {audience} route without relabeling a method or result as a title."
        else:
            preferred = [i for i in remaining if _match_priority(requested_role, blocks[i].get("text", "")) > 0]
            if preferred:
                chosen = max(preferred, key=lambda i: (_match_priority(requested_role, blocks[i]["text"]) +
                                                       _concern_relevance(blocks[i]["text"], planning_concerns) +
                                                       0.5 * bool(DESIGN_PATTERN.search(blocks[i]["text"])), -i))
                assigned_role = requested_role
                reason = f"Role-matched {requested_role} passage, prioritized for design/numerical cues and {audience} concerns."
            else:
                chosen = max(remaining, key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns), -i))
                assigned_role = _role_for(blocks[chosen].get("text", ""))
                reason = (f"No source passage matched requested role {requested_role}; retained the passage's detected {assigned_role} "
                          "role instead of attaching an arbitrary scientific label.")
        used.add(chosen)
        slides.append(_new_slide(f"S{position:02d}", "main", assigned_role, blocks[chosen], reason))
    for position in range(appendix_count):
        remaining = [i for i in range(len(blocks)) if i not in used]
        if not remaining:
            break
        chosen = max(remaining, key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns), -i))
        used.add(chosen)
        block = blocks[chosen]
        topic_role = _role_for(block.get("text", ""))
        slide = _new_slide(f"A{position + 1:02d}", "appendix", "appendix", block,
                           f"High-value {topic_role} material reserved for {audience} questions rather than the timed main narrative.")
        slide["title"] = "Backup: " + _slide_title(topic_role, slide["claim"])
        slides.append(slide)
    _add_supporting_bullets(slides, blocks, used, audience, planning_concerns)
    visual_uncertainties: list[str] = []
    assets = _asset_records(index)
    for slide in slides:
        visual, uncertainty = _visual_for_slide(slide, assets)
        slide["visual"] = visual
        if uncertainty:
            visual_uncertainties.append(uncertainty)
    plan = {
        "schema_version": "1", "planner": "rule_based", "report_goal": constraints["report_goal"],
        "language": constraints.get("language", "en"), "requested_font": constraints.get("requested_font"),
        "audience": profile, "slides": slides, "tradeoffs": [], "qa": [], "contract_values": {},
        "change_log": [{"file": "semantic_plan.json", "change": "Created a role-matched, evidence-bounded plan with exact timing and asset-aware visuals.",
                        "reason": "No agent-authored plan was supplied."}],
        "uncertainty": ["The fallback is extractive and has not received agent-level scientific or narrative review."] + planning_notes + visual_uncertainties,
    }
    allocate_timing(plan, constraints)
    main_quotes = {item.get("quote") for slide in slides if slide.get("section") == "main"
                   for item in slide.get("evidence", [])}
    appendix_quotes = {item.get("quote") for slide in slides if slide.get("section") == "appendix"
                       for item in slide.get("evidence", [])}
    audience_goal = "; ".join(profile["concerns"]) or str(route.get("priority", "the audience goal"))
    target = plan["time_budget"]["talk_target_seconds"]
    actual_main = len([slide for slide in slides if slide.get("section") == "main"])
    ranked = sorted(range(len(blocks)), key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns), -i), reverse=True)
    for rank, index_in_blocks in enumerate(ranked, 1):
        block = blocks[index_in_blocks]
        quote = block.get("quote")
        if quote in main_quotes:
            continue
        destination = "appendix" if quote in appendix_quotes else "omitted"
        topic_role = _role_for(block.get("text", ""))
        content = _best_claim_unit(block, topic_role)
        time_reason = (f"The net talk budget is {target} seconds across {actual_main} main slides; appendix pages carry zero seconds. "
                       + ("This candidate was demoted to backup so it remains available for questions without extending the main line."
                          if destination == "appendix" else
                          "This candidate ranked below the selected main-line and backup claims, so including it would displace higher-priority sourced content."))
        plan["tradeoffs"].append({
            "omitted": content, "destination": destination,
            "reason": f"After ranking all {len(blocks)} unique candidates for {audience}, this {topic_role} passage was {('demoted to appendix' if destination == 'appendix' else 'omitted')} to serve {audience_goal}.",
            "audience_goal": audience_goal, "time_reason": time_reason, "candidate_rank": rank,
            "candidate_role": topic_role, "evidence": [_evidence(block)],
        })
    usable = [slide for slide in slides if slide.get("evidence")]
    appendix = [slide for slide in slides if slide.get("section") == "appendix"]
    focus = list(QA_FOCUS.get(audience, QA_FOCUS["general"]))
    concern_text = " ".join(profile["concerns"]).lower()
    if re.search(r"control|对照", concern_text) and "controls" in focus:
        focus.insert(0, focus.pop(focus.index("controls")))
    if re.search(r"reproduc|复现", concern_text) and "reproducibility" in focus:
        focus.insert(0, focus.pop(focus.index("reproducibility")))
    if usable:
        for number in range(max(8, len(usable))):
            slide = usable[number % len(usable)]
            category = focus[number % len(focus)]
            topic = _fragment(slide["claim"], 100)
            answer_points = [slide["claim"]]
            if len(slide.get("on_slide", [])) > 1:
                answer_points.append(str(slide["on_slide"][1]))
            answer_points.append(_qa_boundary(category, slide))
            plan["qa"].append({"id": f"Q{number + 1:02d}", "category": category,
                               "question": _qa_prompt(category, str(slide["title"]), topic),
                               "answer_points": answer_points, "support_slide_ids": [slide["id"]],
                               "backup_slide_ids": _backup_for_qa(category, slide, appendix),
                               "evidence": slide["evidence"]})
    for position, slide in enumerate(slides):
        next_slide = slides[position + 1] if position + 1 < len(slides) else None
        slide["notes"] = _speaker_notes(slide, next_slide, profile)
    return plan


def normalize_plan(plan: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    plan.setdefault("schema_version", "1")
    plan.setdefault("planner", "agent")
    plan.setdefault("report_goal", context["constraints"]["report_goal"])
    plan.setdefault("language", context["constraints"].get("language", "en"))
    plan.setdefault("requested_font", context["constraints"].get("requested_font"))
    profile = _audience_profile(context["constraints"])
    plan.setdefault("audience", {})
    for key, value in profile.items():
        plan["audience"].setdefault(key, value)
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
        detected_strength, detected_basis = _strength(" ".join([str(slide.get("claim", ""))] +
                                                               [str(item) for item in as_list(slide.get("on_slide"))]))
        slide.setdefault("evidence_strength", detected_strength)
        slide.setdefault("strength_basis", detected_basis)
        slide.setdefault("evidence", [])
        slide.setdefault("selection_reason", "Not supplied.")
        slide.setdefault("visual", {"type": "none", "relevance": "No visual was supplied; no fallback asset was selected."})
        slide.setdefault("notes", {})
    allocate_timing(plan, context["constraints"])
    for position, slide in enumerate(plan["slides"]):
        next_slide = plan["slides"][position + 1] if position + 1 < len(plan["slides"]) else None
        defaults = _speaker_notes(slide, next_slide, plan["audience"])
        for key in ("transition", "emphasis", "pause", "delivery"):
            slide["notes"].setdefault(key, defaults[key])
    return plan
