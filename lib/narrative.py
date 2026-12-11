"""Evidence-scope wording and readable speaker notes; no planning state is kept here."""
from __future__ import annotations

import re
from typing import Any

from .util import as_list, canonical_text, comparable_text


def evidence_scope(claim: str, direct_text: str, role: str) -> str:
    text = " ".join([canonical_text(claim), canonical_text(direct_text)])
    synthetic = bool(re.search(r"synthetic (?:example|data|dataset|workload|benchmark|test)|supplied example|"
                               r"not a real study|合成(?:示例|数据|工作负载)", text, re.I))
    workload = bool(re.search(r"\bworkloads?\b|工作负载", text, re.I))
    single_workload = bool(re.search(r"\b(?:one|single) workload\b|单一工作负载", text, re.I))
    real_logs = bool(re.search(r"real (?:laboratory )?logs", text, re.I))
    production = bool(re.search(r"\bproduction\b", text, re.I))
    heterogeneous = bool(re.search(r"heterogeneous hardware", text, re.I))
    equivalent_nodes = bool(re.search(r"equivalent worker nodes", text, re.I))

    def explicitly_absent(concept: str) -> bool:
        negative = r"(?:does not|did not|not|never|without|no|untested|unavailable|not established|not demonstrated)"
        absence = r"(?:untested|not evaluated|not tested|not established|not demonstrated|absent|unavailable)"
        return bool(re.search(rf"\b{negative}\b[^.;]{{0,100}}{concept}|{concept}[^.;]{{0,100}}\b{absence}\b",
                              text, re.I))

    if role == "title":
        if synthetic:
            return "Synthetic organizer example only; not a real study."
        return "Only the presentation scope stated in the cited passage."
    if role == "next_steps":
        return "Proposed follow-up only; no follow-up outcome is reported."
    if heterogeneous:
        if explicitly_absent("heterogeneous hardware"):
            return "Heterogeneous hardware not evaluated in the cited conditions."
        return "Reported heterogeneous hardware and cluster conditions only."
    if equivalent_nodes:
        return "Equivalent worker nodes and stated conditions only; hardware diversity not assumed."
    if single_workload and real_logs:
        if explicitly_absent(r"real (?:laboratory )?logs"):
            return "Single workload; real laboratory log performance not established."
        return "Single workload using the reported real logs; other workloads untested."
    if synthetic and workload:
        return "Supplied synthetic workload only; broader generalization untested."
    if synthetic and role in {"result", "conclusion", "limitation", "evidence", "appendix"}:
        return "Supplied synthetic example data only; broader generalization untested."
    if single_workload:
        return "Single workload; broader generalization untested."
    if production and role in {"result", "conclusion", "limitation"}:
        if explicitly_absent("production"):
            return "Production effectiveness not demonstrated; only the cited non-production conditions apply."
        return "Reported production setting and conditions only; other production settings untested."
    if re.search(r"\bpatients?\b|\bparticipants?\b|\bcohort\b|\bpopulation\b|患者|受试者|队列", text, re.I):
        return "Reported population and conditions only; broader generalization untested."
    if role in {"result", "conclusion"}:
        if workload:
            return "Reported workload and conditions only; broader generalization untested."
        return "Reported conditions only; broader generalization untested."
    if role == "limitation":
        return "Only the source-stated boundary; broader generalization untested."
    if role == "method":
        return "Reported protocol and stated conditions only."
    return "Only the setting and conditions stated in the cited passage."


def speaker_notes(slide: dict[str, Any], next_slide: dict[str, Any] | None, profile: dict[str, Any],
                  topic_words: Any) -> dict[str, str]:
    role = str(slide.get("role", "evidence"))
    topic_role = str(slide.get("topic_role")) if role == "appendix" else role
    next_role = str(next_slide.get("role")) if next_slide else "questions"
    transitions = {
        ("title", "problem"): "With that scope established, I will define the scientific question and its constraints.",
        ("problem", "method"): "To answer that question, I next explain the mechanism and the comparison used to evaluate it.",
        ("method", "result"): "That design leads directly to the reported outcome, which I will read together with its comparison.",
        ("method", "method"): "The next page adds the protocol or reproducibility detail needed to interpret the mechanism.",
        ("result", "limitation"): "Before drawing a conclusion, I will identify the conditions that restrict this result.",
        ("result", "next_steps"): "The result also determines the next comparison required before a broader claim.",
        ("evidence", "limitation"): "I now turn from the supporting detail to the limits on its interpretation.",
        ("next_steps", "limitation"): "I will now make the underlying evidence boundaries explicit before returning to the conclusion.",
        ("limitation", "next_steps"): "These boundaries define the validation that is still required.",
        ("next_steps", "conclusion"): "With that validation still open, the conclusion must remain bounded.",
        ("limitation", "conclusion"): "The take-home message can now be stated at the strength these boundaries allow.",
    }
    if role == "conclusion" and next_slide is not None:
        transition = "That is the bounded take-home message; the remaining sourced detail is available if questions require it."
    elif next_slide is None:
        transition = "I will stop there and take questions within the evidence boundaries just described."
    else:
        transition = transitions.get((role, next_role),
                                    f"Next, I connect this {topic_role.replace('_', ' ')} step to the {next_role.replace('_', ' ')} step.")

    claim = canonical_text(slide.get("claim", ""))
    bullets = [canonical_text(item) for item in as_list(slide.get("on_slide")) if canonical_text(item)]
    support = [item for item in bullets if comparable_text(item) != comparable_text(claim)]
    introductions = {
        "title": "The opening establishes how the material should and should not be interpreted:",
        "problem": "The evaluation target includes both the desired outcome and its constraint:",
        "background": "Only the background needed for the later comparison is relevant here:",
        "method": "The key point is how the mechanism and evaluation design fit together:",
        "innovation": "The claimed contribution should be separated from its later empirical support:",
        "result": "Read the reported outcome first, then its comparison or related numerical detail:",
        "evidence": "This page supplies a specific piece of supporting evidence:",
        "limitation": "This is a restriction on interpretation, not a new effect estimate:",
        "next_steps": "This is a proposed validation step, not an achieved result:",
        "conclusion": "The defensible conclusion is deliberately narrower than deployment advice:",
        "appendix": "This backup detail is used only when it helps answer a specific question:",
    }
    emphasis = f"{introductions.get(topic_role, 'The sourced point is:')} {claim}"
    if support:
        emphasis += " The related evidence adds: " + " ".join(support)

    scope = canonical_text(slide.get("evidence_scope")) or "Only the conditions stated in the cited passage apply."
    strength = str(slide.get("evidence_strength", "moderate"))
    if topic_role in {"title", "problem", "method", "limitation", "next_steps"}:
        strength_line = "The rating documents the stated design or boundary; it is not a rating of effect replication."
    else:
        strength_line = {
            "weak": "The bounded wording must not be upgraded into a settled or general effect.",
            "strong": "The stronger rating rests on the reported converging or replicated evidence, not on significance wording alone.",
            "speculative": "This remains a hypothesis rather than an observed outcome.",
            "moderate": "The direct evidence supports a measured statement, not an unbounded generalization.",
        }.get(strength, "The direct evidence supports only the stated claim.")
    if topic_role == "result" and re.search(r"control|baseline|disabled|对照|基线", " ".join(support), re.I):
        pause_focus = "Before using a relative number, distinguish its initial value from the separate disabled-condition or baseline comparison."
    elif topic_role == "method":
        pause_focus = "A few stated design values do not by themselves amount to a complete configuration, seed, or executable protocol."
    elif topic_role == "next_steps":
        pause_focus = "Do not convert the proposed test into an observed outcome or a promised timeline."
    elif topic_role == "conclusion":
        pause_focus = "Do not turn this bounded interpretation into a recommendation beyond the cited setting."
    else:
        pause_focus = "Keep the interpretation within the population, workload, and conditions actually described."
    pause = f"{pause_focus} Evidence scope: {scope} {strength_line}"

    audience = str(profile.get("kind", "general"))
    concerns = [str(item).replace("_", " ") for item in (profile.get("concerns") or ["evidence boundaries"])]
    preferred = {
        "result": ("control", "numerical", "data", "effect"),
        "method": ("reproduc", "control", "method", "design"),
        "limitation": ("limitation", "general", "robust", "boundary"),
        "next_steps": ("reproduc", "limitation", "future", "risk"),
        "conclusion": ("limitation", "general", "evidence", "boundary"),
    }
    concern = next((item for item in concerns for cue in preferred.get(topic_role, ()) if cue in item.lower()), concerns[0])
    implications = {
        "title": "the audience can assess the study without confusing the presentation scope with an empirical result",
        "problem": "the method and result must be judged against both the outcome and the constraint stated here",
        "background": "this context is included only where it changes interpretation of the later evidence",
        "method": "the reproducibility and control implications depend on the actual design, not on the method label",
        "innovation": "the contribution claim remains separate from the strength of its validation",
        "result": "the decision-relevant evidence is the absolute comparison and its named control, not the relative headline alone",
        "evidence": "this detail answers a specific evidence need without changing the central claim",
        "limitation": "this boundary determines which recommendation or generalization must be withheld",
        "next_steps": "the follow-up is justified by a specific unresolved risk in the current evidence",
        "conclusion": "the take-home message stays consistent with the result and its limitations",
        "appendix": "the detail remains available for targeted questions without extending the timed narrative",
    }
    implication_key = "appendix" if role == "appendix" else topic_role
    implication = implications.get(implication_key, "the claim remains tied to its cited evidence")
    if topic_role == "method" and re.search(r"reproduc\w*|configuration|seed|复现|配置|随机种子", claim, re.I):
        implication = "a statement that configuration metadata is recorded must not be mistaken for the actual values or an executable protocol"
    delivery = f"For {audience.replace('_', ' ')} listeners concerned with {concern}, {implication}."
    return {"transition": transition, "emphasis": emphasis, "pause": pause, "delivery": delivery}
