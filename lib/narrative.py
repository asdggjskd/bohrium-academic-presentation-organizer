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
    next_role = str(next_slide.get("role")) if next_slide else "questions"
    next_topic = topic_words(str(next_slide.get("claim", "")), 3) if next_slide else "questions within the stated boundaries"
    transitions = {
        ("title", "problem"): "Next, I define the research problem that gives this scope its purpose.",
        ("problem", "method"): "Next, I explain the design used to address that problem.",
        ("method", "result"): "Next, I compare that design with the reported outcome.",
        ("result", "result"): "The next result adds a directly related numerical comparison or scope statement.",
        ("result", "limitation"): "Next, I identify where this result stops.",
        ("limitation", "conclusion"): "The conclusion keeps the take-home message inside that boundary.",
    }
    transition = transitions.get((role, next_role), f"Next, I turn to {next_topic} and keep it linked to this page's claim.")
    if next_slide is None:
        transition = "This completes the sourced sequence; the remaining discussion stays within these evidence boundaries."
    claim = canonical_text(slide.get("claim", ""))
    bullets = [canonical_text(item) for item in as_list(slide.get("on_slide")) if canonical_text(item)]
    support = next((item for item in bullets if comparable_text(item) != comparable_text(claim)), "")
    emphasis = claim
    if support:
        emphasis += f" The directly related comparison or detail is: {support}"
    scope = canonical_text(slide.get("evidence_scope")) or "Only the conditions stated in the cited passage apply."
    strength = str(slide.get("evidence_strength", "moderate"))
    strength_line = {
        "weak": "The wording is bounded, so I do not present this as a settled effect.",
        "strong": "The direct passage reports replicated or converging evidence.",
        "speculative": "This remains a hypothesis rather than an observed result.",
        "moderate": "The direct passage supports a measured claim, not an unbounded generalization.",
    }.get(strength, "The direct passage supports only the stated claim.")
    concern = str((profile.get("concerns") or ["evidence boundaries"])[0])
    audience_kind = str(profile.get("kind", "general"))
    implications = {
        "title": "The presentation stays within this scope; the next page defines the scientific question.",
        "problem": "This is the question that the method and reported result must answer.",
        "method": "The protocol and configuration determine whether the comparison is interpretable and reproducible.",
        "result": "Compare the reported effect with its named control or baseline; broader effectiveness remains open.",
        "limitation": "This boundary restricts the conclusion and identifies what remains untested.",
        "conclusion": "The take-home message remains bounded by the stated evidence scope.",
        "appendix": "This detail is available for questions and does not add time to the main narrative.",
        "next_steps": "This is a proposed test, not an achieved result.",
    }
    implication = implications.get(role, f"This page addresses the audience concern about {concern} without extending the source claim.")
    return {
        "transition": transition,
        "emphasis": emphasis,
        "pause": f"The evidence scope is {scope} {strength_line}",
        "delivery": f"For {audience_kind} listeners, on “{slide.get('title', role)}”: {implication}",
    }
