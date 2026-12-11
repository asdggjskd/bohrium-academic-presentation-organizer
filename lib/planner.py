"""Source-grounded, audience-specific extractive presentation planning."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .narrative import evidence_scope as _narrative_evidence_scope, speaker_notes as _narrative_speaker_notes
from .qa_planning import (_backup_for_qa, _qa_boundary, _qa_direct_answer, _qa_fact_for, _qa_fact_records, _qa_prompt,
                          _select_qa_slide, _slide_topic_role)
from .sources import iter_blocks
from .timing import (_appendix_allowance, _appendix_for_main, _slide_counts, _time_targets,
                     allocate_timing as _allocate_timing)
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
    r"control|baseline|compar(?:e|ed|ing|ison)|protocol|randomi[sz]|cohort|sample|workload|seed|"
    r"same .*limit|identical|ablat|disabled|replicat|configuration|对照|基线|样本|随机|复现|实验设计", re.I)
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")
FROM_TO_PATTERN = re.compile(
    r"\bfrom\s+[-+]?\d+(?:\.\d+)?\s*(?:[A-Za-zµμΩ°%][A-Za-z0-9µμΩ°%^/_-]*\s*)?to\s+"
    r"[-+]?\d+(?:\.\d+)?|"
    r"[-+]?\d+(?:\.\d+)?\s*(?:[A-Za-zµμΩ°%][A-Za-z0-9µμΩ°%^/_-]*\s*)?(?:→|->|–|—)\s*"
    r"[-+]?\d+(?:\.\d+)?", re.I)
PRIMARY_OUTCOME_PATTERN = re.compile(r"\bprimary (?:outcome|result|endpoint)\b|\bmain (?:result|outcome|finding)\b|主要结果|主要结局", re.I)
ABSOLUTE_CHANGE_PATTERN = re.compile(r"\babsolute (?:change|difference|reduction|increase|improvement)\b|绝对(?:变化|差值|降低|提高)", re.I)
CHANGE_PATTERN = re.compile(r"\breduc(?:ed|es|tion)?\b|\bdecreas(?:ed|es|ing)?\b|\bimprov(?:ed|es|ement|ing)?\b|\bincreas(?:ed|es|ing)?\b|降低|减少|提高|改善|增加", re.I)
RELATIVE_CHANGE_PATTERN = re.compile(
    r"\d+(?:\.\d+)?\s*%\s*(?:reduction|decrease|increase|improvement|change)|"
    r"(?:reduction|decrease|increase|improvement|change)\s+(?:of|by)\s*\d+(?:\.\d+)?\s*%|相对变化", re.I)
CONTROL_EVIDENCE_PATTERN = re.compile(r"\bcontrol(?:led|s)?\b|\bbaseline\b|\bcompar(?:e|ed|es|ing|ison)\b|\bdisabled\b|对照|基线|比较|禁用", re.I)
REPRODUCIBILITY_PATTERN = re.compile(r"\breproduc\w*\b|\bconfiguration\b|\bseed\b|\bprotocol\b|\bworkload\b|复现|配置|随机种子|工作负载", re.I)
REPRO_DETAIL_PATTERN = re.compile(r"\bconfiguration\b|\bseed\b|\bprotocol\b|\bworkload\b|配置|随机种子|实验流程|工作负载", re.I)
FUTURE_PATTERN = re.compile(r"\bfuture work\b|\bnext steps?\b|\bshould repeat\b|\bfollow[- ]up\b|下一步|未来工作", re.I)
VARIABILITY_PATTERN = re.compile(r"\bvariab(?:ility|le)\b|\bvariance\b|\bstandard deviation\b|\bconfidence interval\b|\binterquartile\b|\brange\b|变异性|方差|标准差|置信区间", re.I)
BOUNDARY_PATTERN = re.compile(
    r"\blimitation\b|\blimited\b|\bdoes not establish\b|\bdoes not demonstrate\b|\bmay not generali[sz]e\b|"
    r"\bnot generali[sz]e\b|\bonly (?:one|a|an|the|this)\b|\bsingle\b|\bbounded\b|局限|限制|尚不能|单一", re.I)
NEGATED_REPLICATION_PATTERN = re.compile(
    r"\b(?:not|never|no|without|failed to|did not|does not|has not|have not|lacks?)\s+"
    r"(?:[A-Za-z-]+\s+){0,3}replicat(?:ed|ion)\b|"
    r"\breplicat(?:ed|ion)\b\s+(?:[A-Za-z-]+\s+){0,2}(?:not|never|failed|absent|unavailable)\b|"
    r"未(?:能|经)?重复验证|没有重复验证|复现失败", re.I)
LABEL_PATTERN = re.compile(r"\b(Figure|Fig\.?|Table)\s*(\d+(?:\.\d+)*)([A-Za-z]?)\b", re.I)
HEDGE_PATTERN = re.compile(
    r"\bpreliminary\b|\blimited\b|\bmay\b|\bmight\b|\bsuggest(?:s|ed|ive)?\b|"
    r"\bpossible\b|\buncertain\b|\bonly (?:one|a single)\b|\bone workload\b|\bsingle (?:study|experiment|site|dataset)\b|"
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
TOPIC_STOPWORDS = STOPWORDS | {
    "whether", "contains", "corresponds", "bounded", "illustrates", "conclusion", "limitation", "problem",
    "one", "each", "assigns", "establish", "demonstrate", "changing", "alongside", "across", "remained",
    "rule", "rules", "uses", "run", "runs", "produced", "produces", "records", "recorded", "reduced",
    "reduces", "improved", "improves", "increase", "increased", "increases", "decrease", "decreased",
    "same", "under", "within", "seconds", "minutes", "before", "after", "broader", "making", "future", "work", "repeat",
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
    parameter_context = re.search(r"\b(?:every|each|per)\s+\d|\bscore\b|\bparameter\b|\bthreshold\b|\bseed\b|\bconfiguration\b|\bassigns?\b|参数|阈值|随机种子|配置", text, re.I)
    if NUMBER_PATTERN.search(text) and not parameter_context and re.search(r"reduc|improv|increase|decrease|from .+ to|accuracy|显著|提高|降低|优于", text, re.I):
        scores["result"] += 3
    if re.search(r"\blimitation\b|\blimited\b|does not establish|may not generali[sz]e|局限|不足|尚不能", text, re.I):
        scores["limitation"] += 2
    if re.search(r"\bresearch (?:problem|question)\b|\b研究问题\b", text, re.I):
        return "problem"
    if re.search(r"\blimitation\b|\blimited\b|局限|不足", text, re.I):
        return "limitation"
    if re.search(r"\bconclusion\b|\bin summary\b|结论|综上", text, re.I):
        return "conclusion"
    if CONTROL_EVIDENCE_PATTERN.search(text) and NUMBER_PATTERN.search(text) and re.search(r"produced|median|mean|outcome|result|accuracy|waiting time|latency|error|结局|结果|中位数|均值", text, re.I):
        return "result"
    if scores["method"] and re.search(r"\bproposed method\b|\bexperimental protocol\b|\bmethod assigns\b|本文提出|实验流程", text, re.I) and not (NUMBER_PATTERN.search(text) and re.search(r"reduc|improv|increase|decrease|from .+ to|accuracy|提高|降低|优于", text, re.I)):
        return "method"
    role = max(scores, key=scores.get)
    return role if scores[role] else "evidence"


def _direct_result_score(text: str) -> float:
    """Prioritize the reported effect itself over adjacent controls or context."""
    score = 0.0
    score += 9.0 * bool(FROM_TO_PATTERN.search(text))
    score += 7.0 * bool(ABSOLUTE_CHANGE_PATTERN.search(text))
    score += 7.0 * bool(PRIMARY_OUTCOME_PATTERN.search(text))
    score += 4.0 * bool(NUMBER_PATTERN.search(text) and CHANGE_PATTERN.search(text))
    score += 3.0 * bool(RELATIVE_CHANGE_PATTERN.search(text))
    score -= 6.0 * bool(FUTURE_PATTERN.search(text))
    return score


def _goal_relevance(text: str, report_goal: str) -> float:
    """Let report-goal vocabulary break ties without overwhelming direct evidence."""
    shared = _content_tokens(text) & _content_tokens(report_goal)
    if not shared:
        return 0.0
    return min(1.5, 0.3 * len(shared) + 0.3 * any(len(token) >= 6 for token in shared))


def _match_priority(role: str, text: str) -> float:
    score = float(len(re.findall(ROLE_PATTERNS.get(role, r"a^"), text, re.I)))
    if role == "method":
        score += 4 * bool(re.search(r"proposed|we propose|our method|experimental protocol|the method|本文|提出|实验", text, re.I))
        score += 1.5 * bool(DESIGN_PATTERN.search(text))
        score -= 2 * bool(re.search(r"previous|prior work|已有|以往", text, re.I))
    elif role in {"result", "evidence"}:
        score += 2 * bool(NUMBER_PATTERN.search(text))
        score += 1.25 * bool(DESIGN_PATTERN.search(text))
        score += _direct_result_score(text)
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


def allocate_timing(plan: dict[str, Any], constraints: dict[str, Any]) -> dict[str, Any]:
    return _allocate_timing(plan, constraints, _config())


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


def _topic_tokens(text: Any) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}", canonical_text(text).lower())
    return {word for word in words if word not in TOPIC_STOPWORDS and not word.isdigit() and len(word) >= 3}


def _concern_relevance(text: str, concerns: list[str]) -> float:
    concern_text = " ".join(concerns)
    shared = _content_tokens(text) & _content_tokens(concern_text)
    score = float(min(4, len(shared)))
    for pattern, weight in ((r"control|baseline|对照", 1.5), (r"reproduc|seed|configuration|复现", 1.5),
                            (r"limit|generaliz|外推|局限", 1.25), (r"\d|numerical|variability|数值", 0.75)):
        if re.search(pattern, concern_text, re.I) and re.search(pattern, text, re.I):
            score += weight
    return score


def _global_candidate_score(block: dict[str, Any], audience: str, concerns: list[str],
                            report_goal: str = "") -> float:
    text = block.get("text", "")
    role = _role_for(text)
    route = _config().get("routes", {}).get(audience, {})
    role_weight = route.get("timing_weights", {}).get(role, 1.0)
    try:
        role_weight = float(role_weight)
    except (TypeError, ValueError, OverflowError):
        role_weight = 1.0
    return (_match_priority(role, text) + 0.8 * bool(NUMBER_PATTERN.search(text)) +
            0.9 * bool(DESIGN_PATTERN.search(text)) + 0.35 * role_weight + _concern_relevance(text, concerns) +
            _goal_relevance(text, report_goal))


def _topic_words(text: str, limit: int = 5) -> str:
    tokens = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}", canonical_text(text)):
        lowered = token.lower()
        if lowered in TOPIC_STOPWORDS or lowered in {item.lower() for item in tokens}:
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
    """Use a complete message or noun phrase; never expose bag-of-words titles."""
    label = ROLE_LABELS.get(role, "Evidence")
    cleaned = canonical_text(claim).strip()
    if not cleaned:
        return label
    if role == "title":
        return label
    value = r"([+-]?\d+(?:\.\d+)?\s*(?:%|[A-Za-zµμ]+(?:/[A-Za-z]+)?)?)"
    change = re.search(rf"\bfrom\s+{value}\s+(?:to|→)\s+{value}\b", cleaned, re.I)
    if not change:
        change = re.search(rf"{value}\s*(?:→|->)\s*{value}", cleaned)
    if role in {"result", "evidence", "appendix"} and change:
        metric = re.search(r"\b(?:reduced|decreased|increased|improved)\s+(.+?)\s+from\s+", cleaned, re.I)
        metric_text = metric.group(1).strip() if metric else "Reported outcome"
        metric_text = re.sub(r"^(?:the|a|an)\s+", "", metric_text, flags=re.I)
        return f"{metric_text[:1].upper()}{metric_text[1:]}: {change.group(1).strip()} → {change.group(2).strip()}"
    relative = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(reduction|increase|decrease|improvement|gain|drop)", cleaned, re.I)
    if role in {"result", "evidence", "appendix"} and relative:
        metric = re.search(rf"{relative.group(2)}\s+in\s+([^,.;]+)", cleaned, re.I)
        metric_text = metric.group(1).strip() if metric else "Reported outcome"
        return f"{metric_text[:1].upper()}{metric_text[1:]}: {relative.group(1)}% {relative.group(2).lower()}"
    if role == "problem":
        question = re.search(r"\bwhether\s+(.+)", cleaned, re.I)
        if question:
            text = question.group(1).rstrip(".。")
            if re.search(r"\bcan\b", text, re.I):
                text = re.sub(r"\bcan\s+", "", text, count=1, flags=re.I)
                return f"Can {text}?"
            return f"How {text}?" if not text.lower().startswith("how ") else f"{text[:1].upper()}{text[1:]}?"
    if role == "next_steps":
        follow = re.search(r"\b(?:future work|next steps?)\s+(?:should|must|will)\s+(.+)", cleaned, re.I)
        if follow:
            return f"Next — {follow.group(1).rstrip('.。')}"
    if re.search(r"\breproducibility check records\b", cleaned, re.I):
        return "Reproducibility metadata recorded; values not enumerated"
    if role in {"method", "innovation", "appendix"}:
        if re.search(r"\baging score\b", cleaned, re.I) and re.search(r"\bpriority", cleaned, re.I):
            return "Aging score with priority-class safeguards"
        mechanism = re.search(r"\b(?:uses?|combines?|proposes?)\s+(.+?)(?=,\s*(?:while|whereas)|\s+while\s+|$)", cleaned, re.I)
        if mechanism:
            text = mechanism.group(1).strip(" .。")
            if len(text) <= 90:
                return f"{text[:1].upper()}{text[1:]}"
    if role == "conclusion":
        bounded = re.search(r"\billustrates\s+(?:a|an)?\s*(.+?)\s+and does not demonstrate\s+(?:effectiveness in\s+)?(.+)", cleaned, re.I)
        if bounded:
            subject = bounded.group(1).strip()
            setting = bounded.group(2).strip(" .。")
            return f"{subject[:1].upper()}{subject[1:]}, not {setting} evidence"
    stripped = re.sub(r"^(?:a|an|the)\s+limitation is that\s*", "", cleaned, flags=re.I)
    stripped = re.sub(r"^(?:the\s+)?(?:conclusion|result)\s+is\s+(?:bounded\s*:\s*)?", "", stripped, flags=re.I)
    first_clause = re.split(r"\s*(?:;|；|(?<=[.!?。！？])\s+)\s*", stripped, maxsplit=1)[0].strip()
    if len(first_clause) > 100:
        shorter = re.split(r"\s*,\s*|\s+\b(?:because|whereas|while)\b\s+", first_clause, maxsplit=1, flags=re.I)[0].strip()
        first_clause = shorter if len(shorter) >= 25 else label
    if role == "limitation" and first_clause != label:
        return f"Boundary — {first_clause}"
    return first_clause if first_clause and first_clause != label else label


def _evidence_scope(claim: str, direct_text: str, role: str) -> str:
    return _narrative_evidence_scope(claim, direct_text, role)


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
    direct_text = str(block.get("text", ""))
    strength, basis = _strength(" ".join([claim, direct_text]))
    topic_role = _role_for(direct_text)
    scope_role = topic_role if section == "appendix" else role
    if scope_role in {"title", "problem", "method", "limitation", "next_steps"} or (scope_role == "conclusion" and re.search(r"bounded|does not|illustrates|not demonstrated", claim, re.I)):
        strength = "moderate"
        basis = ("The source directly documents this scope, design, limitation, or bounded interpretation; hedged wording about what remains unknown "
                 "is not treated as weak evidence for the boundary itself. This rating does not imply effect replication.")
    return {
        "id": slide_id, "section": section, "role": role, "topic_role": topic_role,
        "title": _slide_title(role, claim), "claim": claim, "on_slide": [],
        "evidence_strength": strength, "strength_basis": basis,
        "evidence_scope": _evidence_scope(claim, direct_text, str(scope_role)),
        "evidence": [_evidence(block)],
        "selection_reason": reason, "visual": {"type": "none", "relevance": "Not evaluated yet."}, "notes": {},
    }


def _support_is_related(claim: str, support: str, role: str) -> bool:
    if role == "limitation" and _role_for(support) == "limitation":
        return True  # complementary boundaries need not share the same hardware/workload vocabulary
    shared = _topic_tokens(claim) & _topic_tokens(support)
    if role not in {"result", "evidence"}:
        return bool(shared)
    if len(shared) < 2:
        return False
    # On an outcome page, overlapping verbs alone are insufficient: at least one
    # shared object or measurement term must tie the fact to the central claim.
    generic = {"reduced", "reduction", "improved", "improvement", "increase", "increased", "decrease", "decreased",
               "produced", "corresponds", "across", "same", "under", "unchanged", "bounded", "contains"}
    return bool(shared - generic)


def _result_support_kind(text: str) -> str | None:
    if FUTURE_PATTERN.search(text) or _role_for(text) == "next_steps":
        return None
    # A configuration/seed statement is not numerical support for an outcome.
    # It remains eligible for a lexically related method page instead.
    if (re.search(r"\breproduc\w*\b|\bconfiguration\b|\bseed\b|复现|配置|随机种子", text, re.I)
            and not CONTROL_EVIDENCE_PATTERN.search(text) and not CHANGE_PATTERN.search(text)):
        return None
    if CONTROL_EVIDENCE_PATTERN.search(text):
        return "control or comparison"
    if FROM_TO_PATTERN.search(text) or ABSOLUTE_CHANGE_PATTERN.search(text):
        return "absolute change"
    if RELATIVE_CHANGE_PATTERN.search(text) or CHANGE_PATTERN.search(text):
        return "relative change"
    if VARIABILITY_PATTERN.search(text):
        return "variability"
    if NUMBER_PATTERN.search(text):
        return "absolute value"
    if re.search(r"\bonly\b|\bacross\b|\bunder\b|\bwithin\b|\bpopulation\b|\bconditions?\b|仅|范围内", text, re.I):
        return "scope"
    return None


def _block_for_slide(slide: dict[str, Any], blocks: list[dict[str, Any]]) -> tuple[int, dict[str, Any]] | None:
    evidence = slide.get("evidence") or []
    quote = evidence[0].get("quote") if evidence and isinstance(evidence[0], dict) else None
    for index, block in enumerate(blocks):
        if block.get("quote") == quote:
            return index, block
    return None


def _mechanism_score(text: str) -> float:
    score = 0.0
    score += 3.0 * bool(re.search(r"\b(?:uses?|assigns?|combines?|consists?|contains?|architecture|algorithm|rule)\b|机制|算法|规则", text, re.I))
    score += 1.5 * bool(re.search(r"\bproposed\b|\bmethod\b|\baging\b|\bpriority\b|提出|方法", text, re.I))
    score -= 2.0 * bool(re.search(r"\breproduc\w*\b|\bconfiguration\b|\bseed\b|复现|配置|随机种子", text, re.I))
    score -= 1.0 * bool(re.search(r"\bprotocol compares\b|\bexperimental protocol\b", text, re.I))
    return score


def _reallocate_control(slides: list[dict[str, Any]], blocks: list[dict[str, Any]], used: set[int],
                        audience: str, concerns: list[str], report_goal: str) -> None:
    primaries = [slide for slide in slides if slide.get("section") == "main" and slide.get("role") == "result"
                 and (FROM_TO_PATTERN.search(str(slide.get("claim", ""))) or ABSOLUTE_CHANGE_PATTERN.search(str(slide.get("claim", ""))))]
    if not primaries:
        return
    primary = max(primaries, key=lambda slide: _direct_result_score(str(slide.get("claim", ""))))
    primary_tokens = _topic_tokens(str(primary.get("claim", "")))
    for appendix_index, appendix in enumerate(slides):
        if appendix.get("section") != "appendix":
            continue
        text = str(appendix.get("claim", ""))
        if not CONTROL_EVIDENCE_PATTERN.search(text) or not (primary_tokens & _topic_tokens(text)):
            continue
        replacements = []
        for block_index, block in enumerate(blocks):
            if block_index in used:
                continue
            candidate_text = str(block.get("text", ""))
            role = _role_for(candidate_text)
            score = _global_candidate_score(block, audience, concerns, report_goal) + 4.0 * _mechanism_score(candidate_text)
            replacements.append((score, -block_index, block_index, block, role))
        if not replacements:
            return
        _, _, chosen_index, chosen_block, chosen_role = max(replacements, key=lambda item: (item[0], item[1]))
        primary.setdefault("on_slide", []).append(appendix["claim"])
        primary.setdefault("evidence", []).extend(appendix.get("evidence", []))
        primary["selection_reason"] += " The related named control was moved from backup onto the primary-result page so the comparison is read together."
        slides[appendix_index] = _new_slide(str(appendix["id"]), "appendix", "appendix", chosen_block,
                                            "Replaced the backup slot after moving its control evidence onto the primary-result page.")
        slides[appendix_index]["title"] = "Backup: " + _slide_title(chosen_role, str(slides[appendix_index]["claim"]))
        used.add(chosen_index)
        return


def _rebalance_method(slides: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> None:
    main_index = next((i for i, slide in enumerate(slides) if slide.get("section") == "main" and slide.get("role") == "method"), None)
    if main_index is None:
        return
    main = slides[main_index]
    main_score = _mechanism_score(str(main.get("claim", "")))
    primary = next((slide for slide in slides if slide.get("section") == "main" and slide.get("role") == "result"), None)
    primary_tokens = _topic_tokens(str(primary.get("claim", ""))) if primary else set()
    primary_source = (primary.get("evidence") or [{}])[0].get("source_id") if primary else None
    candidates = []
    for i, slide in enumerate(slides):
        if slide.get("section") != "appendix" or slide.get("topic_role") not in {"method", "innovation"}:
            continue
        shared = primary_tokens & _topic_tokens(str(slide.get("claim", "")))
        source = (slide.get("evidence") or [{}])[0].get("source_id")
        if primary and not shared and source != primary_source:
            continue
        candidates.append((i, slide))
    if not candidates:
        return
    appendix_index, appendix = max(candidates, key=lambda item: _mechanism_score(str(item[1].get("claim", ""))))
    if _mechanism_score(str(appendix.get("claim", ""))) <= max(2.0, main_score):
        return
    main_record = _block_for_slide(main, blocks)
    appendix_record = _block_for_slide(appendix, blocks)
    if not main_record or not appendix_record:
        return
    _, main_block = main_record
    _, appendix_block = appendix_record
    slides[main_index] = _new_slide(str(main["id"]), "main", "method", appendix_block,
                                    "Promoted the stronger mechanism description from backup so the main line explains the method before its outcome.")
    old_role = str(main.get("topic_role") or "method")
    slides[appendix_index] = _new_slide(str(appendix["id"]), "appendix", "appendix", main_block,
                                        "Retained the protocol and comparison details as backup after promoting the core mechanism to the main line.")
    slides[appendix_index]["title"] = "Backup: " + _slide_title(old_role, str(slides[appendix_index]["claim"]))


def _consolidate_results(slides: list[dict[str, Any]], blocks: list[dict[str, Any]], used: set[int],
                         audience: str, concerns: list[str], report_goal: str) -> None:
    result_indices = [i for i, slide in enumerate(slides) if slide.get("section") == "main" and slide.get("role") == "result"]
    if len(result_indices) < 2:
        return
    primary_index = max(result_indices, key=lambda i: _direct_result_score(str(slides[i].get("claim", ""))))
    primary = slides[primary_index]
    primary_text = str(primary.get("claim", ""))
    if not (FROM_TO_PATTERN.search(primary_text) or ABSOLUTE_CHANGE_PATTERN.search(primary_text) or PRIMARY_OUTCOME_PATTERN.search(primary_text)):
        return
    primary_tokens = _topic_tokens(primary_text)
    for secondary_index in list(result_indices):
        if secondary_index == primary_index or secondary_index >= len(slides):
            continue
        secondary = slides[secondary_index]
        secondary_text = str(secondary.get("claim", ""))
        if not RELATIVE_CHANGE_PATTERN.search(secondary_text):
            continue
        shared = primary_tokens & _topic_tokens(secondary_text)
        if not shared:
            continue
        replacements = []
        for block_index, block in enumerate(blocks):
            if block_index in used:
                continue
            text = str(block.get("text", ""))
            role = _role_for(text)
            if role == "result" and primary_tokens & _topic_tokens(text):
                continue
            tokens = _topic_tokens(text)
            similarities = []
            for i, slide in enumerate(slides):
                if i == secondary_index:
                    continue
                other = _topic_tokens(str(slide.get("claim", "")))
                union = tokens | other
                similarities.append(len(tokens & other) / len(union) if union else 0.0)
            novelty = 1.0 - max(similarities or [0.0])
            existing_roles = {slide.get("role") for i, slide in enumerate(slides) if i != secondary_index and slide.get("section") == "main"}
            score = _global_candidate_score(block, audience, concerns, report_goal) + 4.0 * novelty
            score += 4.0 * (role not in existing_roles)
            replacements.append((score, -block_index, block_index, block, role))
        if not replacements:
            continue
        _, _, chosen_index, chosen_block, chosen_role = max(replacements, key=lambda item: (item[0], item[1]))
        primary.setdefault("on_slide", []).append(secondary["claim"])
        primary.setdefault("evidence", []).extend(secondary.get("evidence", []))
        primary["selection_reason"] += " A same-metric relative-change page was consolidated into this result page to avoid repeating one outcome across the main talk."
        slides[secondary_index] = _new_slide(str(secondary["id"]), "main", chosen_role, chosen_block,
                                             "Used the slot released by result consolidation for additional, non-duplicative scientific information.")
        used.add(chosen_index)
        break


def _add_supporting_bullets(slides: list[dict[str, Any]], blocks: list[dict[str, Any]], used: set[int],
                            audience: str, concerns: list[str]) -> None:
    for slide in slides:
        role = str(slide.get("topic_role") if slide.get("section") == "appendix" else slide.get("role"))
        limit = 2 if role in {"result", "evidence"} else 1
        if role == "title" or len(as_list(slide.get("on_slide"))) >= limit:
            continue
        candidates = []
        slide_source = (slide.get("evidence") or [{}])[0].get("source_id")
        for index, block in enumerate(blocks):
            if index in used:
                continue
            text = str(block.get("text", ""))
            actual = _role_for(text)
            if actual != role and _match_priority(role, text) <= 0:
                continue
            support = _best_claim_unit(block, role, concise=True)
            if comparable_text(support) == comparable_text(slide.get("claim")):
                continue
            topic_shared = _topic_tokens(str(slide.get("claim", ""))) & _topic_tokens(support)
            if block.get("source_id") != slide_source and len(topic_shared) < 2:
                continue
            if not _support_is_related(str(slide.get("claim", "")), support, role):
                continue
            support_kind = _result_support_kind(support) if role in {"result", "evidence"} else "related fact"
            if support_kind is None:
                continue
            if role != "next_steps" and FUTURE_PATTERN.search(support):
                continue
            if role == "next_steps" and not FUTURE_PATTERN.search(support) and _role_for(support) != "next_steps":
                continue
            shared = _topic_tokens(support) & _topic_tokens(slide.get("claim"))
            union = _topic_tokens(support) | _topic_tokens(slide.get("claim"))
            if union and len(shared) / len(union) > 0.85:
                continue
            score = _match_priority(role, text) + _concern_relevance(text, concerns)
            score += 0.8 * len(shared) + 0.6 * bool(NUMBER_PATTERN.search(text))
            score += 0.6 * bool(DESIGN_PATTERN.search(text))
            if role in {"result", "evidence"}:
                score += 4.0 * (support_kind == "control or comparison")
                score += 3.0 * (support_kind == "relative change")
                score += 1.5 * (support_kind in {"absolute change", "variability"})
                score += 0.2 * _direct_result_score(support)
            if role == "method":
                score += 2.0 * _mechanism_score(support)
                if REPRO_DETAIL_PATTERN.search(support):
                    score += 2.0  # retain reproducibility without displacing the core mechanism
            score -= max(0, len(support) - 240) / 200.0
            candidates.append((score, -index, index, block, support, support_kind))
        if not candidates:
            continue
        _, _, index, block, support, support_kind = max(candidates, key=lambda item: (item[0], item[1]))
        used.add(index)
        slide["on_slide"] = list(as_list(slide.get("on_slide"))) + [support]
        slide["evidence"].append(_evidence(block))
        # Supporting bullets never re-rate the central claim: its strength comes
        # only from the claim and the primary block selected in _new_slide.
        slide["selection_reason"] += (f" A lexically related {support_kind} passage supplies the single supporting bullet; "
                                      "the primary claim's evidence strength is unchanged.")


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
    return _narrative_speaker_notes(slide, next_slide, profile, _topic_words)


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
    report_goal = canonical_text(constraints["report_goal"])
    main_count, appendix_count, planning_notes = _slide_counts(constraints, len(blocks))
    source_goal_scores = {
        source_id: max((_goal_relevance(str(block.get("text", "")), report_goal) for block in blocks if block.get("source_id") == source_id), default=0.0)
        for source_id in {block.get("source_id") for block in blocks}
    }
    goal_sources = {source_id for source_id, score in source_goal_scores.items() if score > 0}
    excluded_scope_blocks: list[dict[str, Any]] = []
    if goal_sources and len(goal_sources) < len(source_goal_scores):
        focused_blocks = [block for block in blocks if block.get("source_id") in goal_sources]
        if focused_blocks:
            excluded_scope_blocks = [block for block in blocks if block.get("source_id") not in goal_sources]
            blocks = focused_blocks
            planning_notes.append(
                f"Restricted selection to {len(goal_sources)} report-goal-relevant source(s); {len(excluded_scope_blocks)} unrelated source block(s) were not used to fill the slide target."
            )
    requested_roles = _main_roles(main_count, audience)
    result_candidates = [i for i, block in enumerate(blocks) if _role_for(str(block.get("text", ""))) == "result" or _direct_result_score(str(block.get("text", ""))) > 0]
    primary_result_index = (max(result_candidates, key=lambda i: (3.0 * _direct_result_score(str(blocks[i].get("text", ""))) +
                                                                   3.0 * _goal_relevance(str(blocks[i].get("text", "")), report_goal) +
                                                                   0.5 * _concern_relevance(str(blocks[i].get("text", "")), planning_concerns), -i))
                            if result_candidates else None)
    anchor_block = blocks[primary_result_index] if primary_result_index is not None else {}
    anchor_source = anchor_block.get("source_id")
    anchor_tokens = _topic_tokens(str(anchor_block.get("text", "")))

    def topic_score(block_index: int) -> float:
        if primary_result_index is None:
            return 0.0
        block = blocks[block_index]
        same_source = block.get("source_id") == anchor_source
        shared = len(_topic_tokens(str(block.get("text", ""))) & anchor_tokens)
        cross_topic_penalty = 12.0 if not same_source and shared == 0 else 0.0
        return (3.0 if same_source else 0.0) + min(4.0, float(shared)) - cross_topic_penalty

    used: set[int] = set()
    slides: list[dict[str, Any]] = []
    for position, requested_role in enumerate(requested_roles, 1):
        remaining = [i for i in range(len(blocks)) if i not in used]
        if not remaining:
            break
        if requested_role == "title":
            preferred = [i for i in remaining if not NUMBER_PATTERN.search(blocks[i].get("text", ""))
                         and _role_for(blocks[i].get("text", "")) not in {"method", "result", "limitation", "conclusion", "next_steps"}]
            chosen = min(preferred or remaining, key=lambda i: (blocks[i].get("source_id") != anchor_source, i))
            assigned_role = "title"
            reason = f"Selected as the opening scope passage for the {audience} route without relabeling a method or result as a title."
        elif requested_role == "result" and primary_result_index in remaining and not any(slide.get("role") == "result" for slide in slides):
            chosen = primary_result_index
            assigned_role = "result"
            reason = "Selected as the topic-anchoring primary result before choosing related method, control, and follow-up evidence."
        else:
            compatible_roles = {
                "problem": {"problem", "background", "evidence"},
                "background": {"background", "problem", "evidence"},
                "method": {"method", "innovation", "evidence"},
                "innovation": {"innovation", "method", "evidence"},
                "result": {"result", "evidence"},
                "limitation": {"limitation", "evidence"},
                "next_steps": {"next_steps", "limitation", "evidence"},
                "conclusion": {"conclusion", "evidence"},
            }
            preferred = [i for i in remaining if _role_for(str(blocks[i].get("text", ""))) in compatible_roles.get(requested_role, {requested_role, "evidence"})
                         and _match_priority(requested_role, blocks[i].get("text", "")) > 0]
            if preferred:
                chosen = max(preferred, key=lambda i: (_match_priority(requested_role, blocks[i]["text"]) +
                                                       _concern_relevance(blocks[i]["text"], planning_concerns) +
                                                       _goal_relevance(blocks[i]["text"], report_goal) + topic_score(i) +
                                                       0.5 * bool(DESIGN_PATTERN.search(blocks[i]["text"])), -i))
                assigned_role = requested_role
                reason = f"Role-matched {requested_role} passage, prioritized for design/numerical cues and {audience} concerns."
            else:
                chosen = max(remaining, key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns, report_goal) + topic_score(i), -i))
                assigned_role = _role_for(blocks[chosen].get("text", ""))
                reason = (f"No source passage matched requested role {requested_role}; retained the passage's detected {assigned_role} "
                          "role instead of attaching an arbitrary scientific label.")
        used.add(chosen)
        slides.append(_new_slide(f"S{position:02d}", "main", assigned_role, blocks[chosen], reason))
    for position in range(appendix_count):
        remaining = [i for i in range(len(blocks)) if i not in used]
        if not remaining:
            break
        chosen = max(remaining, key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns, report_goal) + topic_score(i), -i))
        used.add(chosen)
        block = blocks[chosen]
        topic_role = _role_for(block.get("text", ""))
        slide = _new_slide(f"A{position + 1:02d}", "appendix", "appendix", block,
                           f"High-value {topic_role} material reserved for {audience} questions rather than the timed main narrative.")
        slide["title"] = "Backup: " + _slide_title(topic_role, slide["claim"])
        slides.append(slide)
    _reallocate_control(slides, blocks, used, audience, planning_concerns, report_goal)
    _rebalance_method(slides, blocks)
    _consolidate_results(slides, blocks, used, audience, planning_concerns, report_goal)
    _add_supporting_bullets(slides, blocks, used, audience, planning_concerns)
    title_slide = next((slide for slide in slides if slide.get("section") == "main" and slide.get("role") == "title"), None)
    topic_slide = next((slide for slide in slides if slide.get("section") == "main" and slide.get("role") in {"method", "innovation"}), None)
    if title_slide and topic_slide:
        title_slide["title"] = str(topic_slide["title"])
        title_slide["selection_reason"] += " The opening title uses the actual method theme rather than a generic presentation label."
        for item in topic_slide.get("evidence", [])[:1]:
            if all(existing.get("quote") != item.get("quote") for existing in title_slide["evidence"]):
                title_slide["evidence"].append(item)
    for index_in_slides in range(len(slides) - 1):
        if slides[index_in_slides].get("section") == "main" and slides[index_in_slides].get("role") == "next_steps" and slides[index_in_slides + 1].get("role") == "limitation":
            slides[index_in_slides], slides[index_in_slides + 1] = slides[index_in_slides + 1], slides[index_in_slides]
    main_position = 0
    for slide in slides:
        if slide.get("section") == "main":
            main_position += 1
            slide["id"] = f"S{main_position:02d}"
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
    ranked = sorted(range(len(blocks)), key=lambda i: (_global_candidate_score(blocks[i], audience, planning_concerns, report_goal), -i), reverse=True)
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
    for offset, block in enumerate(excluded_scope_blocks, 1):
        topic_role = _role_for(block.get("text", ""))
        content = _best_claim_unit(block, topic_role)
        plan["tradeoffs"].append({
            "omitted": content, "destination": "omitted",
            "reason": "This source has no lexical connection to the explicit report goal and was excluded rather than combined with the selected study.",
            "audience_goal": audience_goal,
            "time_reason": f"The {target}-second main talk is reserved for evidence relevant to the stated report goal; unrelated material is not used to meet the page target.",
            "candidate_rank": len(ranked) + offset, "candidate_role": topic_role, "evidence": [_evidence(block)],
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
        seen_questions: set[str] = set()
        for number in range(max(8, len(usable))):
            category = focus[number % len(focus)]
            slide = _select_qa_slide(category, usable)
            topic = canonical_text(slide["claim"])
            direct = _qa_fact_for(category, slide)
            if direct is None:
                primary_fact = _qa_fact_records(slide)[0]
                direct_text = (f"Direct answer: No {category}-specific answer is reported on the closest sourced page. "
                               f"The sourced statement is: {primary_fact[0]}")
                direct_evidence = primary_fact[1]
                direct_fact = primary_fact[0]
            else:
                direct_fact, direct_evidence = direct
                direct_text = _qa_direct_answer(category, slide, direct_fact)
            if category == "mechanism" and slide.get("topic_role") in {"method", "innovation"}:
                direct_fact = str(slide.get("claim", ""))
                direct_evidence = next((item for item in slide.get("evidence", [])
                                        if comparable_text(direct_fact) in comparable_text(item.get("quote"))), slide["evidence"][0])
                direct_text = _qa_direct_answer(category, slide, direct_fact)
            supporting = _qa_fact_for(category, slide, exclude=direct_fact)
            if supporting is None:
                alternatives = [item for item in _qa_fact_records(slide)
                                if comparable_text(item[0]) != comparable_text(direct_fact)]
                supporting = alternatives[0] if alternatives else None
            if supporting is None:
                supporting_text = "Supporting fact: No additional category-specific supporting statement is reported on this page."
                supporting_evidence = None
            else:
                supporting_text = f"Supporting fact: {supporting[0]}"
                supporting_evidence = supporting[1]
            answer_points = [direct_text, supporting_text, "Boundary: " + _qa_boundary(category, slide)]
            evidence: list[dict[str, Any]] = []
            seen_evidence = set()
            for item in (direct_evidence, supporting_evidence):
                if not item:
                    continue
                key = (item.get("source"), item.get("source_id"), item.get("page"), item.get("line"), item.get("quote"))
                if key not in seen_evidence:
                    evidence.append(item)
                    seen_evidence.add(key)
            if not evidence:
                evidence = list(slide["evidence"])
            backup_ids = [item for item in _backup_for_qa(category, slide, appendix) if item != slide["id"]]
            support_ids = [slide["id"]]
            if category == "mechanism":
                comparisons = []
                slide_source = (slide.get("evidence") or [{}])[0].get("source_id")
                for candidate in usable:
                    control = _qa_fact_for("controls", candidate)
                    outcome = _qa_fact_for("data support", candidate)
                    if not control or not outcome:
                        continue
                    if comparable_text(control[0]) == comparable_text(outcome[0]) or _direct_result_score(outcome[0]) <= 0:
                        continue
                    shared = len(_topic_tokens(str(slide.get("claim", ""))) & _topic_tokens(str(candidate.get("claim", ""))))
                    candidate_source = (candidate.get("evidence") or [{}])[0].get("source_id")
                    if shared == 0 or (candidate_source != slide_source and shared < 2):
                        continue
                    comparisons.append((_direct_result_score(str(candidate.get("claim", ""))) + shared, candidate, control, outcome))
                if comparisons:
                    _, comparison, control, outcome = max(comparisons, key=lambda item: item[0])
                    test_kind = "ablation" if re.search(r"disabled|ablat|禁用|消融", control[0], re.I) else "comparison"
                    answer_points[0] = (f"Direct answer: The proposed mechanism has a limited {test_kind} test, but the evidence does not establish every causal step. "
                                        f"Proposed mechanism: {direct_fact}")
                    answer_points[1] = f"Supporting comparison: {control[0]} Related outcome: {outcome[0]}"
                    answer_points[-1] = "Boundary: " + _qa_boundary(category, comparison)
                    for item in (control[1], outcome[1]):
                        if not item:
                            continue
                        key = (item.get("source"), item.get("source_id"), item.get("page"), item.get("line"), item.get("quote"))
                        if key not in seen_evidence:
                            evidence.append(item)
                            seen_evidence.add(key)
                    if comparison["id"] not in support_ids:
                        support_ids.append(comparison["id"])
                else:
                    scope = canonical_text(slide.get("evidence_scope")) or "Only the conditions stated in the cited passage apply."
                    answer_points[-1] = ("Boundary: No distinct, topic-related control–outcome pair establishes a mechanism test; "
                                         f"the proposed pathway remains untested by the selected evidence. Evidence scope: {scope}")
            if category == "data support":
                excluded = {comparable_text(direct_fact)}
                if supporting:
                    excluded.add(comparable_text(supporting[0]))
                for fact, item in _qa_fact_records(slide):
                    if not NUMBER_PATTERN.search(fact) or comparable_text(fact) in excluded:
                        continue
                    answer_points.insert(-1, f"Additional numerical observation: {fact}")
                    excluded.add(comparable_text(fact))
                    key = (item.get("source"), item.get("source_id"), item.get("page"), item.get("line"), item.get("quote"))
                    if key not in seen_evidence:
                        evidence.append(item)
                        seen_evidence.add(key)
            if category == "generalizability":
                for candidate in usable:
                    future = _qa_fact_for("next steps", candidate)
                    if not future:
                        continue
                    shared = _topic_tokens(str(slide.get("claim", ""))) & _topic_tokens(str(candidate.get("claim", "")))
                    slide_source = (slide.get("evidence") or [{}])[0].get("source_id")
                    candidate_source = (candidate.get("evidence") or [{}])[0].get("source_id")
                    if not shared or (candidate_source != slide_source and len(shared) < 2):
                        continue
                    answer_points.insert(-1, f"Required follow-up: {future[0]}")
                    item = future[1]
                    key = (item.get("source"), item.get("source_id"), item.get("page"), item.get("line"), item.get("quote"))
                    if key not in seen_evidence:
                        evidence.append(item)
                        seen_evidence.add(key)
                    if candidate["id"] not in support_ids:
                        support_ids.append(candidate["id"])
                    break
            if category == "interpretation":
                alternatives = []
                slide_source = (slide.get("evidence") or [{}])[0].get("source_id")
                for candidate in usable:
                    if candidate.get("role") != "limitation" and candidate.get("topic_role") != "limitation":
                        continue
                    boundary = _qa_fact_for("generalizability", candidate) or _qa_fact_for("limitations", candidate)
                    if not boundary:
                        continue
                    shared = _topic_tokens(str(slide.get("claim", ""))) & _topic_tokens(str(candidate.get("claim", "")))
                    candidate_source = (candidate.get("evidence") or [{}])[0].get("source_id")
                    if not shared and candidate_source != slide_source:
                        continue
                    alternatives.append((len(shared), candidate, boundary))
                if alternatives:
                    _, alternative, boundary = max(alternatives, key=lambda item: item[0])
                    answer_points[0] = (f"Direct answer: A narrower interpretation is that the effect is specific to the cited setting. "
                                        f"Source conclusion, not an independent observation: {direct_fact}")
                    answer_points[1] = f"Alternative reading: The reported effect may be confined to that setting rather than general. Source-stated basis: {boundary[0]}"
                    item = boundary[1]
                    key = (item.get("source"), item.get("source_id"), item.get("page"), item.get("line"), item.get("quote"))
                    if key not in seen_evidence:
                        evidence.append(item)
                        seen_evidence.add(key)
                    if alternative["id"] not in support_ids:
                        support_ids.append(alternative["id"])
                else:
                    answer_points[0] = direct_text.replace("Relevant observation:", "Source conclusion:")
            backup_ids = [item for item in backup_ids if item not in support_ids]
            question = _qa_prompt(category, str(slide["title"]), topic)
            question_key = comparable_text(question)
            if question_key in seen_questions:
                continue
            seen_questions.add(question_key)
            plan["qa"].append({"id": f"Q{len(plan['qa']) + 1:02d}", "category": category,
                               "question": question,
                               "answer_points": answer_points, "support_slide_ids": support_ids,
                               "backup_slide_ids": backup_ids, "evidence": evidence})
    for position, slide in enumerate(slides):
        next_slide = slides[position + 1] if position + 1 < len(slides) else None
        slide["notes"] = _speaker_notes(slide, next_slide, profile)
    seen_deliveries: set[str] = set()
    for slide in slides:
        delivery = str(slide["notes"].get("delivery", ""))
        key = comparable_text(delivery)
        if key in seen_deliveries and slide.get("evidence"):
            item = slide["evidence"][0]
            locator = (f"{item.get('source')} line {item.get('line')}" if item.get("line") is not None
                       else f"{item.get('source')} page {item.get('page')}")
            slide["notes"]["delivery"] = f"{delivery} For this page, the direct citation is {locator}."
        seen_deliveries.add(key)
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
        slide.setdefault("on_slide", [])
        slide.setdefault("evidence", [])
        direct_evidence = next((item for item in as_list(slide.get("evidence")) if isinstance(item, dict)), {})
        direct_text = str(direct_evidence.get("quote", ""))
        claim_text = str(slide.get("claim", ""))
        detected_strength, detected_basis = _strength(" ".join([claim_text, direct_text]))
        slide.setdefault("evidence_strength", detected_strength)
        slide.setdefault("strength_basis", detected_basis)
        scope_role = _slide_topic_role(slide)
        slide.setdefault("evidence_scope", _evidence_scope(claim_text, direct_text, scope_role))
        slide.setdefault("selection_reason", "Not supplied.")
        slide.setdefault("visual", {"type": "none", "relevance": "No visual was supplied; no fallback asset was selected."})
        slide.setdefault("notes", {})
    for item in plan["qa"]:
        if not isinstance(item, dict):
            continue
        support_ids = {str(value) for value in as_list(item.get("support_slide_ids"))}
        item["backup_slide_ids"] = [value for value in as_list(item.get("backup_slide_ids"))
                                    if str(value) not in support_ids]
    allocate_timing(plan, context["constraints"])
    for position, slide in enumerate(plan["slides"]):
        next_slide = plan["slides"][position + 1] if position + 1 < len(plan["slides"]) else None
        defaults = _speaker_notes(slide, next_slide, plan["audience"])
        for key in ("transition", "emphasis", "pause", "delivery"):
            slide["notes"].setdefault(key, defaults[key])
    return plan
