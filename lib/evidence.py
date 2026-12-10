"""Exact, whitespace-tolerant evidence lookup against the original sources."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .util import as_list, canonical_text

STRENGTHS = {"strong", "moderate", "weak", "speculative"}
OVERCLAIM = re.compile(r"\b(?:prove[ns]?|proven|conclusively demonstrates?|definitively establishes?|certainly causes?)\b|证实|证明|确凿|必然导致|确定无疑", re.I)
NUMBER = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


def _documents(index: dict[str, Any]) -> list[dict[str, Any]]:
    return [document for document in index.get("documents", []) if document.get("status") == "ok"]


def resolve_document(index: dict[str, Any], reference: Any) -> dict[str, Any] | None:
    needle = str(reference or "")
    if not needle:
        return None
    lowered = needle.replace("\\", "/").lower()
    basename = Path(needle).name.lower()
    documents = _documents(index)
    exact = []
    for document in documents:
        aliases = {document.get("alias", "").lower(), document.get("path", "").replace("\\", "/").lower(),
                   document.get("source_id", "").lower()}
        if lowered in aliases:
            exact.append(document)
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    matches = [document for document in documents if basename and document.get("name", "").lower() == basename]
    return matches[0] if len(matches) == 1 else None


def _line_locator(text: str, quote: str) -> tuple[int | None, int | None]:
    lines = text.splitlines()
    target = canonical_text(quote)
    for number, line in enumerate(lines, 1):
        if target and target in canonical_text(line):
            return number, number
    normalized_lines = [canonical_text(line) for line in lines]
    for start in range(len(lines)):
        combined = ""
        for end in range(start, min(len(lines), start + 30)):
            combined = canonical_text(combined + " " + normalized_lines[end])
            if target in combined:
                return start + 1, end + 1
            if len(combined) > len(target) + 300:
                break
    return None, None


def verify_evidence(item: dict[str, Any], index: dict[str, Any]) -> dict[str, Any]:
    result = dict(item)
    quote = str(item.get("quote", ""))
    if len(canonical_text(quote)) < 4:
        result.update({"match": "fail", "detail": "A non-empty verbatim quote of at least four characters is required."})
        return result
    document = resolve_document(index, item.get("source", item.get("source_path")))
    if not document:
        result.update({"match": "fail", "detail": "Source is absent, unreadable, or ambiguous."})
        return result
    result["source"] = document["alias"]
    target = canonical_text(quote)
    pages = document.get("pages", [])
    requested_page = item.get("page")
    candidates = [page for page in pages if requested_page is None or str(page.get("page")) == str(requested_page)]
    matched = [page for page in candidates if target in canonical_text(page.get("text", ""))]
    if not matched:
        elsewhere = [page.get("page") for page in pages if target in canonical_text(page.get("text", ""))]
        detail = "Quote does not occur verbatim after whitespace normalization on the requested locator."
        if elsewhere:
            detail += f" It occurs on page(s) {elsewhere}."
        result.update({"match": "fail", "detail": detail})
        return result
    if len(matched) > 1 and requested_page is None:
        result.update({"match": "fail", "detail": "Quote matches multiple pages; an explicit page is required."})
        return result
    page = matched[0]
    result["page"] = page.get("page")
    if document.get("suffix") in {".md", ".txt", ".csv", ".json"}:
        start, end = _line_locator(page.get("text", ""), quote)
        if start is None:
            result.update({"match": "fail", "detail": "A source line range could not be resolved."})
            return result
        result["line"] = start
        result["line_end"] = end
    result.update({"match": "pass", "detail": "Exact quote found after whitespace/Unicode normalization.",
                   "source_sha256": document.get("sha256")})
    return result


def verify_slide(slide: dict[str, Any], index: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    errors = []
    evidence = [verify_evidence(item, index) for item in as_list(slide.get("evidence"))]
    slide["evidence"] = evidence
    if not evidence:
        errors.append(f"{slide.get('id', '?')}: no evidence")
    if any(item.get("match") != "pass" for item in evidence):
        errors.append(f"{slide.get('id', '?')}: evidence lookup failed")
    strength = str(slide.get("evidence_strength", "")).lower()
    if strength not in STRENGTHS:
        errors.append(f"{slide.get('id', '?')}: invalid evidence_strength")
    scientific_text = " ".join([str(slide.get("claim", ""))] + [str(item) for item in as_list(slide.get("on_slide"))])
    if strength in {"weak", "speculative"} and OVERCLAIM.search(scientific_text):
        errors.append(f"{slide.get('id', '?')}: weak/speculative evidence is phrased as a settled conclusion")
    quotes = " ".join(item.get("quote", "") for item in evidence if item.get("match") == "pass")
    quoted_numbers = NUMBER.findall(quotes)
    missing_numbers = []
    for token in NUMBER.findall(scientific_text):
        if token not in quoted_numbers:
            missing_numbers.append(token)
    if missing_numbers:
        errors.append(f"{slide.get('id', '?')}: scientific numbers absent from evidence quotes: {sorted(set(missing_numbers))}")
    return evidence, errors


def verify_collection(items: list[dict[str, Any]], index: dict[str, Any]) -> list[str]:
    errors = []
    for item in items:
        checked = [verify_evidence(evidence, index) for evidence in as_list(item.get("evidence"))]
        item["evidence"] = checked
        if not checked or any(evidence.get("match") != "pass" for evidence in checked):
            errors.append(f"{item.get('question', item.get('omitted', 'item'))}: evidence lookup failed")
    return errors
