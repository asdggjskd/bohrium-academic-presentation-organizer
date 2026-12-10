"""Extract source text while retaining physical page or line locations."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from .util import canonical_text, read_json, safe_stem


def _alias(path: Path, root: Path, used: set[str]) -> str:
    try:
        base = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        base = path.name
    alias = base
    number = 2
    while alias in used:
        alias = f"{Path(base).stem}-{number}{Path(base).suffix}"
        number += 1
    used.add(alias)
    return alias


def _pdf(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    import fitz

    pages = []
    warnings = []
    with fitz.open(path) as document:
        metadata = {k: v for k, v in (document.metadata or {}).items() if v}
        for index, page in enumerate(document):
            text = page.get_text("text", sort=True)
            raw = page.get_text("dict", sort=True)
            images = [{"bbox": list(block.get("bbox", [])), "pixel_width": block.get("width"),
                       "pixel_height": block.get("height")} for block in raw.get("blocks", []) if block.get("type") == 1]
            captions = []
            import re
            for block in raw.get("blocks", []):
                if block.get("type") != 0:
                    continue
                block_text = " ".join("".join(span.get("text", "") for span in line.get("spans", [])) for line in block.get("lines", []))
                if re.match(r"\s*(?:Figure|Fig\.|Table)\s*\d+", block_text, re.I):
                    captions.append({"bbox": list(block.get("bbox", [])), "text": canonical_text(block_text)})
            pages.append({"page": index + 1, "text": text, "width": page.rect.width, "height": page.rect.height,
                          "image_count": len(page.get_images(full=True)), "images": images, "captions": captions})
        if not any(canonical_text(page["text"]) for page in pages):
            warnings.append("No extractable PDF text; OCR is required before scientific claims can be verified.")
    return pages, metadata, warnings


def _pptx(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    from pptx import Presentation

    presentation = Presentation(str(path))
    pages = []
    for index, slide in enumerate(presentation.slides):
        shape_text = []
        for shape_index, shape in enumerate(slide.shapes):
            if hasattr(shape, "text") and canonical_text(shape.text):
                shape_text.append(f"[shape {shape_index}] {shape.text}")
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except Exception:
            notes = ""
        pages.append({"page": index + 1, "text": "\n".join(shape_text), "notes": notes})
    return pages, {"slide_width": presentation.slide_width, "slide_height": presentation.slide_height}, []


def _text(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    metadata: dict[str, Any] = {"line_count": len(text.splitlines())}
    if path.suffix.lower() == ".csv":
        try:
            rows = list(csv.reader(io.StringIO(text)))
            metadata["columns"] = rows[0] if rows else []
            metadata["row_count"] = max(0, len(rows) - 1)
        except csv.Error as exc:
            raise ValueError(f"Invalid CSV source: {exc}") from exc
    elif path.suffix.lower() == ".json":
        try:
            value = json.loads(text)
            metadata["json_root_type"] = type(value).__name__
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON source: {exc}") from exc
    return [{"page": 1, "text": text}], metadata, []


def build_source_index(context: dict[str, Any]) -> dict[str, Any]:
    root = Path(context["input_root"])
    used: set[str] = set()
    documents = []
    warnings = []
    paths = [Path(item) for item in context["sources"]]
    if context.get("starting_deck") and all(path.resolve() != Path(context["starting_deck"]).resolve() for path in paths):
        paths.append(Path(context["starting_deck"]))
    for source_id, path in enumerate(paths, 1):
        alias = _alias(path, root, used)
        record: dict[str, Any] = {"source_id": f"D{source_id:02d}", "alias": alias, "path": str(path),
                                  "name": path.name, "suffix": path.suffix.lower(), "sha256": None}
        try:
            import hashlib
            record["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.suffix.lower() == ".pdf":
                pages, metadata, notices = _pdf(path)
            elif path.suffix.lower() == ".pptx":
                pages, metadata, notices = _pptx(path)
            else:
                pages, metadata, notices = _text(path)
            record.update({"pages": pages, "metadata": metadata, "status": "ok"})
            warnings.extend(f"{alias}: {notice}" for notice in notices)
        except Exception as exc:
            record.update({"pages": [], "metadata": {}, "status": "failed", "error": str(exc)})
            warnings.append(f"{alias}: extraction failed: {exc}")
        documents.append(record)
    return {"documents": documents, "warnings": warnings}


def source_inventory(index: dict[str, Any]) -> dict[str, Any]:
    return {"documents": [{key: value for key, value in document.items() if key != "pages"} |
                          {"page_count": len(document.get("pages", [])),
                           "text_characters": sum(len(page.get("text", "")) for page in document.get("pages", []))}
                          for document in index["documents"]],
            "warnings": index["warnings"]}


def iter_blocks(index: dict[str, Any]):
    """Yield source-grounded, normalized display text plus its original locator."""
    import re

    for document in index["documents"]:
        if document.get("status") != "ok":
            continue
        for page in document.get("pages", []):
            text = page.get("text", "")
            chunks = re.split(r"\n\s*\n|(?<=[.!?。！？])\s+", text)
            for chunk in chunks:
                cleaned = canonical_text(chunk)
                if len(cleaned) < 25 or len(cleaned) > 700:
                    continue
                if document["suffix"] in {".md", ".txt", ".csv", ".json"}:
                    raw_lines = text.splitlines()
                    line_number = next((i for i, line in enumerate(raw_lines, 1)
                                        if canonical_text(line) and canonical_text(line) in cleaned), 1)
                    locator = {"line": line_number}
                else:
                    locator = {"page": page["page"]}
                yield {"source": document["alias"], "quote": cleaned, "text": cleaned, **locator,
                       "source_id": document["source_id"], "suffix": document["suffix"]}
