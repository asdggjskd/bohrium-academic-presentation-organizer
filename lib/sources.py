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


def _caption_identity(text: str) -> tuple[str, str] | None:
    """Return a machine-readable kind and a normalized display label."""
    import re

    match = re.match(r"\s*(Figure|Fig\.|Table)\s*(\d+(?:\.\d+)*)([A-Za-z]?)", text, re.I)
    if not match:
        return None
    kind = "table" if match.group(1).lower() == "table" else "figure"
    label = f"{kind.capitalize()} {match.group(2)}{match.group(3).upper()}"
    return kind, label


def _asset_bbox(value: Any) -> tuple[float, float, float, float] | None:
    import math

    try:
        if len(value) != 4:
            return None
        bbox = tuple(float(item) for item in value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(item) for item in bbox):
        return None
    x0, y0, x1, y1 = bbox
    if x1 <= x0 or y1 <= y0:
        return None
    return bbox


def _match_caption_image(caption_bbox: Any, images: list[dict[str, Any]],
                         page_width: float, page_height: float) -> tuple[list[float], dict[str, Any]] | None:
    """Match by displayed geometry; image area is only used to reject decorations."""
    caption = _asset_bbox(caption_bbox)
    if caption is None or page_width <= 0 or page_height <= 0:
        return None
    cap_x0, cap_y0, cap_x1, cap_y1 = caption
    caption_width = cap_x1 - cap_x0
    candidates = []
    # Low displayed-size limits remove logos, rules, and icons without assuming
    # that the largest image on a page is the one belonging to the caption.
    min_width = page_width * 0.12
    min_height = page_height * 0.05
    min_area = page_width * page_height * 0.008
    max_gap = page_height * 0.08
    tolerance = max(1.0, page_height * 0.002)
    for image_index, image in enumerate(images):
        image_box = _asset_bbox(image.get("bbox"))
        if image_box is None:
            continue
        image_x0, image_y0, image_x1, image_y1 = image_box
        image_width = image_x1 - image_x0
        image_height = image_y1 - image_y0
        if (image_width < min_width or image_height < min_height
                or image_width * image_height < min_area):
            continue

        overlap_width = min(cap_x1, image_x1) - max(cap_x0, image_x0)
        if overlap_width <= 0:
            continue
        horizontal_overlap = overlap_width / min(caption_width, image_width)
        if horizontal_overlap < 0.25:
            continue

        if image_y1 <= cap_y0 + tolerance:  # image above caption
            gap = cap_y0 - image_y1
        elif image_y0 >= cap_y1 - tolerance:  # image below caption
            gap = image_y0 - cap_y1
        else:
            continue
        if gap < -tolerance or gap > max_gap:
            continue
        gap = max(0.0, gap)
        center_offset = abs((cap_x0 + cap_x1) - (image_x0 + image_x1)) / 2
        # Proximity is primary; overlap and alignment break ties. Pixel/display
        # area never selects a match, which avoids the "largest image" failure.
        rank = (gap, -horizontal_overlap, center_offset, image_index)
        candidates.append((rank, image_box, image))
    if not candidates:
        return None
    ordered = sorted(candidates, key=lambda candidate: candidate[0])
    if len(ordered) > 1:
        best = ordered[0][0]
        for other, _, _ in ordered[1:]:
            if (abs(best[0] - other[0]) <= tolerance and abs(best[1] - other[1]) <= 0.05
                    and abs(best[2] - other[2]) <= page_width * 0.01):
                return None  # Equally plausible panels are not arbitrarily cropped as one figure.
    _, image_box, image = ordered[0]
    return list(image_box), image


def _pdf_assets(document: dict[str, Any], pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assets = []
    used_asset_ids: set[str] = set()
    import re

    for page in pages:
        try:
            page_width = float(page.get("width", 0))
            page_height = float(page.get("height", 0))
        except (TypeError, ValueError, OverflowError):
            page_width = page_height = 0.0
        page_number = int(page["page"])
        for caption in page.get("captions", []):
            caption_text = canonical_text(caption.get("text", ""))
            identity = _caption_identity(caption_text)
            if identity is None:
                continue
            kind, label = identity
            slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
            base_asset_id = f"{document['source_id']}-p{page_number:04d}-{slug}"
            asset_id = base_asset_id
            duplicate_number = 2
            while asset_id in used_asset_ids:
                asset_id = f"{base_asset_id}-{duplicate_number}"
                duplicate_number += 1
            used_asset_ids.add(asset_id)
            match = _match_caption_image(caption.get("bbox"), page.get("images", []),
                                         page_width, page_height)
            asset = {
                "asset_id": asset_id,
                "source": document["alias"],
                "source_id": document["source_id"],
                "page": page_number,
                "kind": kind,
                "label": label,
                "caption": caption_text,
                "bbox": None,
                "pixel_width": None,
                "pixel_height": None,
                "crop_available": False,
            }
            if match is not None:
                image_box, image = match
                asset.update({"bbox": image_box,
                              "pixel_width": image.get("pixel_width"),
                              "pixel_height": image.get("pixel_height"),
                              "crop_available": True})
            assets.append(asset)
    return assets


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
    assets = []
    warnings = []
    paths = [Path(item) for item in context["sources"]]
    starting_deck = context.get("starting_deck")
    starting_deck_path = Path(starting_deck).resolve() if starting_deck else None
    # Keep the caller's source order. A starting deck is never promoted over
    # papers; it is only appended when the caller did not already include it.
    if starting_deck_path and all(path.resolve() != starting_deck_path for path in paths):
        paths.append(Path(starting_deck))
    for source_id, path in enumerate(paths, 1):
        alias = _alias(path, root, used)
        source_role = ("starting_deck" if starting_deck_path and path.resolve() == starting_deck_path
                       else "source_material")
        record: dict[str, Any] = {"source_id": f"D{source_id:02d}", "alias": alias, "path": str(path),
                                  "name": path.name, "suffix": path.suffix.lower(), "sha256": None,
                                  "source_role": source_role}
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
            if record["suffix"] == ".pdf":
                assets.extend(_pdf_assets(record, pages))
            warnings.extend(f"{alias}: {notice}" for notice in notices)
        except Exception as exc:
            record.update({"pages": [], "metadata": {}, "status": "failed", "error": str(exc)})
            warnings.append(f"{alias}: extraction failed: {exc}")
        documents.append(record)
    return {"documents": documents, "assets": assets, "warnings": warnings}


def source_inventory(index: dict[str, Any]) -> dict[str, Any]:
    assets = index.get("assets", [])
    return {"documents": [{key: value for key, value in document.items() if key != "pages"} |
                          {"page_count": len(document.get("pages", [])),
                           "text_characters": sum(len(page.get("text", "")) for page in document.get("pages", [])),
                           "asset_count": sum(asset.get("source_id") == document.get("source_id")
                                              for asset in assets)}
                          for document in index["documents"]],
            "assets": assets,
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
