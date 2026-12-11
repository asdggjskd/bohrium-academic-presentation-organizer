"""Self-contained QA selection and answer helpers used by the semantic planner."""
from __future__ import annotations

import re
from typing import Any

from .util import as_list, canonical_text, comparable_text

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
REPRO_DETAIL_PATTERN = re.compile(r"\bconfiguration\b|\bseed\b|\bprotocol\b|\bworkload\b|配置|随机种子|实验流程|工作负载", re.I)
FUTURE_PATTERN = re.compile(r"\bfuture work\b|\bnext steps?\b|\bshould repeat\b|\bfollow[- ]up\b|下一步|未来工作", re.I)
VARIABILITY_PATTERN = re.compile(r"\bvariab(?:ility|le)\b|\bvariance\b|\bstandard deviation\b|\bconfidence interval\b|\binterquartile\b|\brange\b|变异性|方差|标准差|置信区间", re.I)
BOUNDARY_PATTERN = re.compile(
    r"\blimitation\b|\blimited\b|\bdoes not establish\b|\bdoes not demonstrate\b|\bmay not generali[sz]e\b|"
    r"\bnot generali[sz]e\b|\bonly (?:one|a|an|the|this)\b|\bsingle\b|\bbounded\b|局限|限制|尚不能|单一", re.I)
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


def _direct_result_score(text: str) -> float:
    score = 0.0
    score += 9.0 * bool(FROM_TO_PATTERN.search(text))
    score += 7.0 * bool(ABSOLUTE_CHANGE_PATTERN.search(text))
    score += 7.0 * bool(PRIMARY_OUTCOME_PATTERN.search(text))
    score += 4.0 * bool(NUMBER_PATTERN.search(text) and CHANGE_PATTERN.search(text))
    score += 3.0 * bool(RELATIVE_CHANGE_PATTERN.search(text))
    score -= 6.0 * bool(FUTURE_PATTERN.search(text))
    return score


def _content_tokens(text: Any) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}", canonical_text(text).lower())
    return {word for word in words if word not in STOPWORDS and not word.isdigit() and len(word) >= 3}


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


def _slide_topic_role(slide: dict[str, Any]) -> str:
    return str(slide.get("topic_role") or slide.get("role") or "evidence")


def _slide_evidence_text(slide: dict[str, Any]) -> str:
    return " ".join([str(slide.get("claim", ""))] + [str(item) for item in as_list(slide.get("on_slide"))] +
                    [str(item.get("quote", "")) for item in as_list(slide.get("evidence")) if isinstance(item, dict)])


def _qa_category_score(category: str, slide: dict[str, Any]) -> float:
    """Return -1 for incompatible support, rather than relabeling a page by Q&A order."""
    if not slide.get("evidence"):
        return -1.0
    role = _slide_topic_role(slide)
    text = _slide_evidence_text(slide)
    if role == "title" and category in {"controls", "reproducibility", "data support"}:
        return -1.0
    if category == "controls":
        if not CONTROL_EVIDENCE_PATTERN.search(text):
            return -1.0
        score = {"method": 8.0, "result": 8.0, "evidence": 3.0}.get(role, 0.0)
        score += 4.0 * bool(re.search(r"\bcontrol(?:led|s)?\b|\bdisabled\b|对照|禁用", text, re.I))
        score += 2.0 * bool(re.search(r"\bbaseline\b|\bcompar", text, re.I))
        return score
    if category == "reproducibility":
        score = {"method": 6.0, "evidence": 3.0, "result": 2.0, "next_steps": 0.5}.get(role, 0.0)
        details = len(re.findall(REPRO_DETAIL_PATTERN, text))
        score += min(8.0, 2.0 * details)
        score += 2.0 * bool(re.search(r"\breproduc\w*\b|复现", text, re.I))
        return score
    if category in {"limitations", "generalizability"}:
        if role != "limitation" and not BOUNDARY_PATTERN.search(text):
            return -1.0
        score = 10.0 if role == "limitation" else (4.0 if role == "conclusion" else 1.0)
        score += 2.0 * bool(BOUNDARY_PATTERN.search(text))
        if category == "generalizability":
            score += 4.0 * bool(re.search(
                r"generali[sz]|\bpopulation\b|\bhardware\b|\bworkloads?\b|\breal (?:laboratory )?logs\b|\bproduction\b|外推|真实", text, re.I))
        return score
    if category == "data support":
        score = {"result": 7.0, "evidence": 4.0, "method": 1.0, "limitation": 0.5}.get(role, 0.0)
        score += 6.0 * bool(NUMBER_PATTERN.search(text))
        score += 0.25 * _direct_result_score(text)
        score += 1.5 * bool(VARIABILITY_PATTERN.search(text))
        return score
    if category == "mechanism":
        score = {"method": 7.0, "innovation": 6.0, "result": 2.5, "evidence": 2.0}.get(role, 0.0)
        score += 3.0 * bool(re.search(r"mechanism|because|aging|rule|assign|pathway|perturb|mediat|机制|因为", text, re.I))
        return score
    if category == "interpretation":
        if role not in {"conclusion", "result", "evidence", "limitation"} and not BOUNDARY_PATTERN.search(text):
            return -1.0
        return {"conclusion": 8.0, "result": 5.0, "evidence": 3.0, "limitation": 2.0}.get(role, 0.0)
    if category == "evidence strength":
        if role not in {"result", "evidence", "limitation", "conclusion"} and not (HEDGE_PATTERN.search(text) or STRONG_PATTERN.search(text)):
            return -1.0
        return ({"result": 6.0, "evidence": 5.0, "limitation": 4.0, "conclusion": 2.0}.get(role, 0.0) +
                1.0 * bool(HEDGE_PATTERN.search(text) or STRONG_PATTERN.search(text)))
    if category == "next steps":
        score = {"next_steps": 10.0, "limitation": 3.0, "method": 1.0}.get(role, 0.0)
        score += 4.0 * bool(FUTURE_PATTERN.search(text))
        return score
    return 0.0


def _select_qa_slide(category: str, usable: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = [(index, slide, _qa_category_score(category, slide)) for index, slide in enumerate(usable)]
    if category == "reproducibility":
        detailed = [item for item in candidates if REPRO_DETAIL_PATTERN.search(_slide_evidence_text(item[1]))]
        if detailed:
            candidates = detailed
    compatible = [item for item in candidates if item[2] >= 0]
    if compatible:
        return max(compatible, key=lambda item: (item[2], -item[0]))[1]
    # If the source has no compatible answer, retain the required Q&A count but
    # use the closest evidence page and state the gap explicitly in Direct answer.
    fallbacks = [item for item in candidates if not (_slide_topic_role(item[1]) == "title" and
                 category in {"controls", "reproducibility", "data support"})]
    if not fallbacks:
        fallbacks = candidates
    return max(fallbacks, key=lambda item: (item[2], -item[0]))[1]


def _qa_fact_records(slide: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    evidence = [item for item in as_list(slide.get("evidence")) if isinstance(item, dict)]
    facts: list[tuple[str, dict[str, Any]]] = []
    texts = [str(item) for item in as_list(slide.get("on_slide"))]
    if not any(comparable_text(item) == comparable_text(slide.get("claim", "")) for item in texts):
        texts.insert(0, str(slide.get("claim", "")))
    if not texts:
        texts = [str(slide.get("claim", ""))]
    seen: set[str] = set()
    for index, text in enumerate(texts):
        cleaned = canonical_text(text)
        key = comparable_text(cleaned)
        if not cleaned or key in seen:
            continue
        seen.add(key)
        source = evidence[index] if index < len(evidence) else (evidence[0] if evidence else {})
        facts.append((cleaned, source))
    return facts


def _qa_fact_for(category: str, slide: dict[str, Any], exclude: str = "") -> tuple[str, dict[str, Any]] | None:
    excluded = comparable_text(exclude)
    candidates = []
    for index, (text, evidence) in enumerate(_qa_fact_records(slide)):
        if excluded and comparable_text(text) == excluded:
            continue
        score = 0.0
        eligible = True
        if category == "controls":
            eligible = bool(CONTROL_EVIDENCE_PATTERN.search(text))
            score = 5.0 * bool(re.search(r"control|disabled|对照|禁用", text, re.I)) + 2.0 * bool(re.search(r"baseline|compar", text, re.I))
        elif category == "reproducibility":
            eligible = bool(REPRO_DETAIL_PATTERN.search(text))
            score = 3.0 * bool(re.search(r"configuration|seed|配置|随机种子", text, re.I)) + bool(re.search(r"protocol|workload", text, re.I))
        elif category == "data support":
            eligible = bool(NUMBER_PATTERN.search(text))
            score = 0.3 * _direct_result_score(text) + len(NUMBER_PATTERN.findall(text)) + 2.0 * bool(VARIABILITY_PATTERN.search(text))
        elif category in {"limitations", "generalizability"}:
            eligible = bool(BOUNDARY_PATTERN.search(text))
            score = 2.0 * bool(re.search(r"does not|may not|only|single|bounded|尚不能|单一", text, re.I))
            if category == "generalizability":
                score += 3.0 * bool(re.search(r"generali[sz]|hardware|workload|real .*logs|production|population", text, re.I))
        elif category == "mechanism":
            eligible = _slide_topic_role(slide) in {"method", "innovation", "result", "evidence"}
            score = 4.0 * bool(re.search(r"mechanism|because|aging|rule|assign|pathway|perturb|mediat", text, re.I)) + bool(DESIGN_PATTERN.search(text))
        elif category == "next steps":
            eligible = bool(FUTURE_PATTERN.search(text)) or _slide_topic_role(slide) == "next_steps"
        if eligible:
            candidates.append((score, -index, text, evidence))
    if not candidates:
        return None
    _, _, text, evidence = max(candidates, key=lambda item: (item[0], item[1]))
    return text, evidence


def _qa_boundary(category: str, slide: dict[str, Any]) -> str:
    text = _slide_evidence_text(slide)
    has_number = bool(NUMBER_PATTERN.search(text))
    has_control = bool(CONTROL_EVIDENCE_PATTERN.search(text))
    scope = canonical_text(slide.get("evidence_scope")) or "Only the conditions stated in the cited passage apply."
    boundaries = {
        "mechanism": ("The named comparison or disabled condition provides a limited test of the proposed mechanism, but it does not establish every causal step or generalization."
                      if has_control else "Only the quoted design or pathway is supported; without a quoted perturbation or mediation test, any further causal pathway remains untested."),
        "data support": ("Only the quoted values and their stated scope support the answer; unquoted sample size, variability, and significance remain unreported."
                         if has_number else "No numerical effect estimate is reported in the selected passage, so no value or uncertainty interval can be supplied."),
        "controls": ("Only the named comparison or disabled condition is supported; randomization, blinding, and additional baselines are not established by this passage."
                     if has_control else "No explicit control, baseline, comparison, or disabled condition is established by the selected passage."),
        "limitations": "The conclusion remains inside the source-stated restriction; an illustrative or bounded observation is not demonstrated effectiveness.",
        "interpretation": "The sourced observation is separated from interpretation; an alternative explanation remains open unless the quoted design excludes it.",
        "reproducibility": "Only quoted configuration, seed, protocol, workload, and evaluation details are available; other implementation details remain unreported here.",
        "generalizability": "The answer does not extend beyond the quoted population, workload, hardware, or setting; broader generalization requires new evidence.",
        "evidence strength": f"The direct claim retains its {slide.get('evidence_strength', 'moderate')} rating; a significance word or an unrelated supporting bullet cannot upgrade it.",
        "next steps": "A proposed follow-up is not an achieved result; no outcome or timeline is inferred without a quotation.",
    }
    return f"{boundaries[category]} Evidence scope: {scope}"


def _qa_direct_answer(category: str, slide: dict[str, Any], fact: str) -> str:
    """Answer the question first, then anchor the judgement in the sourced fact."""
    if category == "controls":
        judgement = ("The named comparison gives limited support for isolating the proposed factor, but full factor isolation is not established by this passage."
                     if CONTROL_EVIDENCE_PATTERN.search(fact) else "The selected passage does not establish an adequate named control.")
    elif category == "data support":
        judgement = "The quoted values support only the stated comparison; sample size, run-level variability, or uncertainty cannot be inferred when they are not quoted."
    elif category == "reproducibility":
        actual_values = bool(re.search(r"\bseed\s*[:=]\s*\w+|\bconfiguration\s*[:=]|\b(?:learning rate|batch size|threshold)\s*[:=]", fact, re.I))
        if re.search(r"\brecords?\b|\breproducibility check\b", fact, re.I) and not actual_values:
            judgement = "Not fully. The passage says reproducibility items are recorded, but it does not supply their actual values or a complete executable protocol."
        elif actual_values:
            judgement = "Partly. Specific configuration values are quoted, but independent execution and evaluation are not thereby demonstrated."
        else:
            judgement = "Only the quoted protocol or configuration detail is available; the material does not establish complete reproducibility by itself."
    elif category == "limitations":
        judgement = "The principal source-stated boundary is the following; a stronger effectiveness claim must be withheld."
    elif category == "generalizability":
        judgement = "The evidence does not support extrapolation beyond the stated population, workload, hardware, or setting."
    elif category == "interpretation":
        judgement = "A narrower, setting-specific reading remains compatible with the observation; a general effect is not established."
    elif category == "evidence strength":
        strength = str(slide.get("evidence_strength", "moderate"))
        if strength == "moderate":
            judgement = "The moderate rating is justified by direct sourced evidence without quoted independent replication; repeated comparisons and variability reporting would be needed for stronger support."
        elif strength == "strong":
            judgement = "The strong rating depends on the quoted converging or replicated design evidence, not on significance wording."
        elif strength == "weak":
            judgement = "The claim is weak as an effect claim because the source bounds its support; the boundary itself should not be overstated."
        else:
            judgement = "The statement remains speculative until direct outcome evidence is supplied."
    elif category == "mechanism":
        judgement = "The source describes a proposed mechanism; the answer must distinguish that description from any direct perturbation or comparison evidence."
    elif category == "next steps":
        judgement = "The smallest justified follow-up is the source-stated comparison; no outcome or timeline is yet established."
    else:
        judgement = "The answer is limited to the following sourced statement."
    return f"Direct answer: {judgement} Relevant observation: {fact}"


def _backup_for_qa(category: str, slide: dict[str, Any], appendix: list[dict[str, Any]]) -> list[str]:
    ranked = []
    current_id = str(slide.get("id"))
    query_tokens = _content_tokens(" ".join([category, str(slide.get("claim", ""))] + [str(x) for x in as_list(slide.get("on_slide"))]))
    for backup in appendix:
        backup_id = str(backup.get("id"))
        if not backup_id or backup_id == current_id:
            continue
        compatibility = _qa_category_score(category, backup)
        if compatibility < 0:
            continue
        backup_text = _slide_evidence_text(backup)
        if category == "controls" and not CONTROL_EVIDENCE_PATTERN.search(backup_text):
            continue
        if category == "reproducibility" and not REPRO_DETAIL_PATTERN.search(backup_text):
            continue
        if category == "data support" and not NUMBER_PATTERN.search(backup_text):
            continue
        lexical = len(query_tokens & _content_tokens(backup_text))
        score = compatibility + min(3, lexical)
        ranked.append((score, lexical, backup_id))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    if not ranked:
        return []
    best = ranked[0][0]
    return [item[2] for item in ranked if item[0] == best and item[2] != current_id][:2]
