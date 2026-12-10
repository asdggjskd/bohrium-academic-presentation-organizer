"""Editable PPTX assembly with native placeholders, notes, and sourced visuals."""
from __future__ import annotations

import hashlib
import math
import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.util import Inches, Pt

from .evidence import resolve_document
from .fonts import discover_font
from .util import as_list, canonical_text, comparable_text, safe_stem

DARK = RGBColor(24, 38, 56)
MUTED = RGBColor(82, 98, 115)
ACCENT = RGBColor(22, 104, 150)
WEAK = RGBColor(156, 86, 0)
FOOTER_TYPES = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER}
BODY_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE}
TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}


def inspect_layouts(path: str | None) -> list[dict[str, Any]]:
    if not path:
        return []
    presentation = Presentation(path)
    layouts = []
    for index, layout in enumerate(presentation.slide_layouts):
        placeholders = []
        for shape in layout.placeholders:
            placeholders.append({"idx": shape.placeholder_format.idx, "name": shape.name,
                                 "type": str(shape.placeholder_format.type),
                                 "left": shape.left, "top": shape.top, "width": shape.width, "height": shape.height})
        layouts.append({"index": index, "name": layout.name, "placeholders": placeholders})
    return layouts


def _theme_signature(path: str | None) -> str | None:
    if not path:
        return None
    digest = hashlib.sha256()
    with zipfile.ZipFile(path) as package:
        names = sorted(name for name in package.namelist() if name.startswith("ppt/theme/") or name.startswith("ppt/slideMasters/") or name.startswith("ppt/slideLayouts/"))
        for name in names:
            digest.update(name.encode("utf-8"))
            digest.update(package.read(name))
    return digest.hexdigest()


def _remove_slide(presentation: Presentation, index: int) -> None:
    slide_id = presentation.slides._sldIdLst[index]
    presentation.part.drop_rel(slide_id.rId)
    del presentation.slides._sldIdLst[index]


def _choose_layout(presentation: Presentation, role: str) -> Any:
    layouts = list(presentation.slide_layouts)
    if role == "title":
        for layout in layouts:
            if "title slide" in layout.name.lower():
                return layout
    for layout in layouts:
        if "title and content" in layout.name.lower():
            return layout
    for layout in layouts:
        if any(placeholder.placeholder_format.type in BODY_TYPES for placeholder in layout.placeholders):
            return layout
    return layouts[min(6, len(layouts) - 1)]


def _placeholder(slide: Any, types: set[Any]) -> Any | None:
    for shape in slide.placeholders:
        if shape.placeholder_format.type in types:
            return shape
    return None


def _shape_inventory(shapes: Any, parent_path: str = "") -> list[dict[str, Any]]:
    """Return lightweight, recursive shape snapshots without retaining binary blobs."""
    records = []
    for shape in shapes:
        try:
            shape_id = int(shape.shape_id)
        except Exception:
            shape_id = None
        path = f"{parent_path}/{shape_id}" if parent_path else str(shape_id)
        try:
            shape_type = str(shape.shape_type)
        except Exception:
            shape_type = type(shape).__name__
        try:
            is_placeholder = bool(shape.is_placeholder)
        except Exception:
            is_placeholder = False
        try:
            is_picture = shape.shape_type == MSO_SHAPE_TYPE.PICTURE
        except Exception:
            is_picture = False
        try:
            has_chart = bool(shape.has_chart)
        except Exception:
            has_chart = False
        try:
            has_table = bool(shape.has_table)
        except Exception:
            has_table = False
        try:
            is_group = shape.shape_type == MSO_SHAPE_TYPE.GROUP
        except Exception:
            is_group = False
        kind = ("picture" if is_picture else "chart" if has_chart else
                "table" if has_table else "group" if is_group else "other")
        record = {
            "shape_id": shape_id, "name": str(getattr(shape, "name", "")),
            "type": shape_type, "kind": kind, "path": path,
            "parent_path": parent_path or None, "is_top_level": not bool(parent_path),
            "is_placeholder": is_placeholder, "has_chart": has_chart, "has_table": has_table,
        }
        if is_placeholder:
            try:
                record["placeholder_type"] = str(shape.placeholder_format.type)
                record["placeholder_idx"] = int(shape.placeholder_format.idx)
            except Exception:
                pass
        for field in ("left", "top", "width", "height"):
            try:
                record[field] = int(getattr(shape, field))
            except Exception:
                record[field] = None
        try:
            if shape.has_text_frame:
                record["text_summary"] = canonical_text(shape.text)[:240]
        except Exception:
            pass
        if is_picture:
            try:
                record["image_sha256"] = hashlib.sha256(shape.image.blob).hexdigest()
            except Exception as exc:
                record["image_sha256"] = None
                record["snapshot_warning"] = f"Picture blob could not be hashed: {exc}"
        records.append(record)
        if is_group:
            try:
                records.extend(_shape_inventory(shape.shapes, path))
            except Exception as exc:
                record["snapshot_warning"] = f"Group children could not be inspected: {exc}"
    return records


def _shape_action(snapshot: dict[str, Any], action: str = "retained") -> dict[str, Any]:
    return {key: snapshot.get(key) for key in ("shape_id", "name", "type", "kind", "path")} | {"action": action}


def _removed_slide_record(slide: Any, slide_number: int, original_count: int, planned_count: int) -> dict[str, Any]:
    inventory = _shape_inventory(slide.shapes)
    title = _placeholder(slide, TITLE_TYPES)
    title_text = ""
    if title is not None:
        try:
            title_text = canonical_text(title.text)
        except Exception:
            pass
    texts = [record.get("text_summary", "") for record in inventory if record.get("text_summary")]
    text_summary = canonical_text(" ".join(texts))
    if len(text_summary) > 600:
        text_summary = text_summary[:597] + "..."
    return {
        "slide_number": slide_number, "slide_id": getattr(slide, "slide_id", None),
        "title": title_text, "text_summary": text_summary,
        "shape_count": sum(1 for record in inventory if record["is_top_level"]),
        "reason": (f"Starting deck has {original_count} slides but the plan requires {planned_count}; "
                   "removed this trailing slide beyond the plan. No earlier slide was removed."),
    }


def _set_run(run: Any, size: int, font: dict[str, Any], color: RGBColor = DARK, bold: bool = False) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    if font.get("path"):
        run.font.name = font["family"]


def _fit_size(text: str, width: int, height: int, start: int, minimum: int,
              paragraph_space_after: float = 0) -> tuple[int, bool]:
    """Estimate wrapped height for every explicit paragraph, not only the first claim."""
    import unicodedata

    width_pt = max(20, width / 12700 - 18)
    height_pt = max(20, height / 12700 - 14)
    paragraphs = str(text).split("\n")

    def weight(value: str) -> float:
        return sum(1.8 if unicodedata.east_asian_width(char) in {"W", "F"} else 1.0 for char in value)

    start = max(start, minimum)
    for size in range(start, minimum - 1, -1):
        required_height = 0.0
        for position, paragraph in enumerate(paragraphs):
            lines = max(1, math.ceil(weight(paragraph) * size * 0.52 / width_pt))
            required_height += lines * size * 1.23
            if position < len(paragraphs) - 1:
                required_height += paragraph_space_after
        if required_height <= height_pt:
            return size, False
    return minimum, True


def _write_title(shape: Any, text: str, font: dict[str, Any]) -> dict[str, Any]:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    size, overflow = _fit_size(text, shape.width, shape.height, 27, 16)
    run = frame.paragraphs[0].add_run()
    run.text = text
    _set_run(run, size, font, DARK, True)
    return {"title_font_pt": size, "title_estimated_overflow": overflow,
            "title_text_characters": len(text)}


def _write_text(shape: Any, slide: dict[str, Any], font: dict[str, Any], has_visual: bool) -> dict[str, Any]:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.08)
    frame.margin_right = Inches(0.08)
    frame.margin_top = Inches(0.06)
    frame.margin_bottom = Inches(0.05)
    # Geometry is managed by build_deck so retained body placeholders can be preserved.
    claim = str(slide.get("claim", ""))
    bullets = []
    seen = {comparable_text(claim)}
    for item in as_list(slide.get("on_slide")):
        text = canonical_text(item)
        if not text or comparable_text(text) in seen:
            continue
        seen.add(comparable_text(text))
        bullets.append(text)
    # This is the exact complete text to be rendered: claim plus every retained bullet.
    complete_text = "\n".join([claim] + ["• " + text for text in bullets])
    size, overflow = _fit_size(complete_text, shape.width, shape.height,
                               23 if not has_visual else 20, 12, paragraph_space_after=9)
    paragraph = frame.paragraphs[0]
    paragraph.text = ""
    from pptx.oxml.xmlchemy import OxmlElement
    properties = paragraph._p.get_or_add_pPr()
    properties.append(OxmlElement("a:buNone"))
    run = paragraph.add_run()
    run.text = claim
    _set_run(run, size, font, DARK, True)
    paragraph.space_after = Pt(12)
    for text in bullets:
        paragraph = frame.add_paragraph()
        properties = paragraph._p.get_or_add_pPr()
        properties.append(OxmlElement("a:buNone"))
        run = paragraph.add_run()
        run.text = "• " + text
        _set_run(run, size, font, DARK)
        paragraph.space_after = Pt(7)
    return {"claim_font_pt": size, "body_font_pt": size, "bullet_font_pt": size,
            "estimated_overflow": overflow, "body_estimated_overflow": overflow,
            "body_text_characters": len(complete_text), "body_bullet_count": len(bullets),
            "fit_includes_claim_and_all_bullets": True}


def _resolve_visual(visual: dict[str, Any] | None, index: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Resolve an asset only by exact asset_id; never substitute another visual."""
    resolved = dict(visual or {})
    if resolved.get("type", "none") in {"none", "text", "table"}:
        return resolved, None
    if "asset_id" not in resolved:
        return resolved, "A source visual requires an exact registered asset_id; no fallback image was selected."
    asset_id = resolved["asset_id"]
    if asset_id is None or not str(asset_id):
        return resolved, ("Visual asset_id is empty; exact lookup in index['assets'] was not possible, "
                          "so no visual was rendered and no fallback image was selected.")
    needle = str(asset_id)
    assets = index.get("assets")
    matches = []
    if isinstance(assets, dict):
        for key, asset in assets.items():
            if not isinstance(asset, dict):
                continue
            record_id = asset.get("asset_id", asset.get("id"))
            if str(key) == needle or (record_id is not None and str(record_id) == needle):
                matches.append(asset)
    elif isinstance(assets, (list, tuple)):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            record_id = asset.get("asset_id", asset.get("id"))
            if record_id is not None and str(record_id) == needle:
                matches.append(asset)
    if not matches:
        return resolved, (f"Visual asset_id {needle!r} was not found by exact lookup in index['assets']; "
                          "no visual was rendered and no fallback image was selected.")
    if len(matches) > 1:
        return resolved, (f"Visual asset_id {needle!r} has multiple exact matches in index['assets']; "
                          "the ambiguous asset was not rendered and no fallback image was selected.")
    asset = matches[0]
    for field in ("source", "page", "bbox", "caption"):
        if field in asset:
            resolved[field] = asset[field]
    if "type" in asset:
        resolved["type"] = asset["type"]
    elif resolved.get("type", "none") == "none":
        resolved["type"] = "source_crop" if asset.get("bbox") is not None else "source_page"
    return resolved, None


def _render_visual(slide: dict[str, Any], index: dict[str, Any], work: Path) -> tuple[Path | None, str | None]:
    visual = slide.get("visual") or {}
    if visual.get("type", "none") in {"none", "text", "table"}:
        return None, None
    document = resolve_document(index, visual.get("source"))
    if not document or document.get("suffix") != ".pdf":
        return None, "The requested visual source is not a readable PDF."
    import fitz

    try:
        with fitz.open(document["path"]) as pdf:
            page_number = int(visual.get("page", 0))
            if page_number < 1 or page_number > len(pdf):
                return None, "Visual page is outside the source PDF."
            page = pdf[page_number - 1]
            clip = None
            bbox = visual.get("bbox") if visual.get("type") == "source_crop" else None
            if bbox is not None:
                if not isinstance(bbox, list) or len(bbox) != 4:
                    return None, "Visual bbox must contain four numbers."
                values = [float(value) for value in bbox]
                if all(0 <= value <= 1 for value in values):
                    values = [values[0] * page.rect.width, values[1] * page.rect.height,
                              values[2] * page.rect.width, values[3] * page.rect.height]
                clip = fitz.Rect(*values) & page.rect
                if clip.is_empty:
                    return None, "Visual bbox does not intersect the source page."
            target = work / "visuals" / f"{safe_stem(slide.get('id'))}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            extent = clip if clip is not None else page.rect
            scale = max(1.7, min(3.0, 1400.0 / max(1.0, extent.width)))
            pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
            pixmap.save(target)
            return target, None
    except Exception as exc:
        return None, f"Source visual rendering failed: {exc}"


def _add_picture_contain(slide: Any, path: Path, left: int, top: int, width: int, height: int) -> None:
    from PIL import Image

    with Image.open(path) as image:
        image_width, image_height = image.size
    scale = min(width / image_width, height / image_height)
    actual_width = max(1, int(image_width * scale))
    actual_height = max(1, int(image_height * scale))
    slide.shapes.add_picture(str(path), int(left + (width - actual_width) / 2), int(top + (height - actual_height) / 2),
                             width=actual_width, height=actual_height)


def _write_notes(slide: Any, note_text: str, original_notes: str) -> str:
    """Append to existing notes paragraphs; never replace non-empty original notes."""
    frame = slide.notes_slide.notes_text_frame
    if original_notes:
        frame.add_paragraph().text = ""
        frame.add_paragraph().text = "--- APPENDED SCRIPT ---"
        for line in note_text.splitlines():
            frame.add_paragraph().text = line
        return "appended"
    frame.text = note_text
    return "written"


def _geometry(shape: Any) -> dict[str, int | None]:
    values = {}
    for field in ("left", "top", "width", "height"):
        try:
            values[field] = int(getattr(shape, field))
        except Exception:
            values[field] = None
    return values


def _valid_rect(rect: dict[str, Any]) -> bool:
    try:
        return all(rect.get(field) is not None for field in ("left", "top", "width", "height")) and \
            int(rect["width"]) > 0 and int(rect["height"]) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def _rect_intersection(rect_a: dict[str, Any], rect_b: dict[str, Any]) -> dict[str, Any]:
    """Return overlap in EMU, with ratios relative to each participant."""
    if not _valid_rect(rect_a) or not _valid_rect(rect_b):
        return {"overlap_area": 0, "overlap_ratio": 0.0,
                "overlap_ratio_new": 0.0, "overlap_ratio_protected": 0.0,
                "overlap_rect": None}
    a_left, a_top = int(rect_a["left"]), int(rect_a["top"])
    b_left, b_top = int(rect_b["left"]), int(rect_b["top"])
    a_right, a_bottom = a_left + int(rect_a["width"]), a_top + int(rect_a["height"])
    b_right, b_bottom = b_left + int(rect_b["width"]), b_top + int(rect_b["height"])
    left, top = max(a_left, b_left), max(a_top, b_top)
    right, bottom = min(a_right, b_right), min(a_bottom, b_bottom)
    overlap_width, overlap_height = max(0, right - left), max(0, bottom - top)
    area = int(overlap_width * overlap_height)
    area_a = int(rect_a["width"]) * int(rect_a["height"])
    area_b = int(rect_b["width"]) * int(rect_b["height"])
    ratio_a = area / area_a if area_a else 0.0
    ratio_b = area / area_b if area_b else 0.0
    overlap_rect = ({"left": left, "top": top, "width": overlap_width, "height": overlap_height}
                    if area else None)
    return {"overlap_area": area, "overlap_ratio": round(ratio_a, 8),
            "overlap_ratio_new": round(ratio_a, 8), "overlap_ratio_protected": round(ratio_b, 8),
            "overlap_rect": overlap_rect}


def _footer_like_name(shape: Any) -> bool:
    """Recognize standard footer/date/page-number names without excluding topical text."""
    name = canonical_text(getattr(shape, "name", "")).lower().replace("_", " ").replace("-", " ")
    for marker in ("footer", "date", "slide number", "slide num", "page number", "page num",
                   "页脚", "日期", "页码"):
        if name == marker or name.startswith(marker + " "):
            return True
    compact = name.replace(" ", "")
    for marker in ("slidenumber", "slidenum", "pagenumber", "pagenum"):
        if compact == marker or compact.startswith(marker + "placeholder"):
            return True
        suffix = compact[len(marker):] if compact.startswith(marker) else ""
        if suffix.isdigit():
            return True
    return False


def _protected_rects(slide: Any, slide_width: int, slide_height: int,
                     updating_ids: set[int]) -> list[dict[str, Any]]:
    """Protect retained top-level content, never placeholders or large background art."""
    protected = []
    page_rect = {"left": 0, "top": 0, "width": int(slide_width), "height": int(slide_height)}
    page_area = max(1, int(slide_width) * int(slide_height))
    for shape in slide.shapes:
        try:
            shape_id = int(shape.shape_id)
        except Exception:
            shape_id = None
        if shape_id is not None and shape_id in updating_ids:
            continue
        try:
            if shape.is_placeholder:
                continue
        except Exception:
            pass
        if _footer_like_name(shape):
            continue
        rect = _geometry(shape)
        if not _valid_rect(rect):
            continue
        coverage = _rect_intersection(rect, page_rect)["overlap_area"] / page_area
        if coverage > 0.8:
            continue
        try:
            shape_type = shape.shape_type
            is_picture = shape_type == MSO_SHAPE_TYPE.PICTURE
            is_group = shape_type == MSO_SHAPE_TYPE.GROUP
            is_textbox = shape_type == MSO_SHAPE_TYPE.TEXT_BOX
            has_chart = bool(shape.has_chart)
            has_table = bool(shape.has_table)
        except Exception:
            continue
        try:
            has_text = bool(is_textbox and getattr(shape, "has_text_frame", False) and
                            canonical_text(shape.text))
        except Exception:
            has_text = False
        if is_picture:
            kind = "picture"
        elif has_chart:
            kind = "chart"
        elif has_table:
            kind = "table"
        elif is_group:
            kind = "group"
        elif has_text:
            kind = "textbox"
        else:
            continue
        protected.append({"shape_id": shape_id, "name": str(getattr(shape, "name", "")),
                          "kind": kind, "rect": rect, "page_coverage": round(coverage, 8)})
    return protected


def _collision_check(slide_id: str, slide_number: int, new_object: str,
                     new_rect: dict[str, Any], protected: dict[str, Any]) -> dict[str, Any]:
    overlap = _rect_intersection(new_rect, protected["rect"])
    protected_name = protected.get("name") or f"shape {protected.get('shape_id')}"
    return {
        "slide": slide_id, "slide_number": slide_number,
        "object_a": new_object, "object_b": protected_name,
        "new_object": new_object, "protected_object": protected_name,
        "protected_object_id": protected.get("shape_id"),
        "protected_object_kind": protected.get("kind"),
        "new_object_rect": dict(new_rect), "protected_object_rect": dict(protected["rect"]),
        **overlap, "result": "collision" if overlap["overlap_area"] > 0 else "pass",
    }


def _collision_checks_for(slide_id: str, slide_number: int, new_object: str,
                          new_rect: dict[str, Any], protected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_collision_check(slide_id, slide_number, new_object, new_rect, item)
            for item in protected]


def _has_collision(checks: list[dict[str, Any]]) -> bool:
    return any(check["result"] == "collision" for check in checks)


def _no_protected_check(slide_id: str, slide_number: int) -> dict[str, Any]:
    return {"slide": slide_id, "slide_number": slide_number,
            "object_a": "new_and_updated_objects", "object_b": "protected_original_shapes",
            "new_object": "all", "protected_object": None,
            "overlap_area": 0, "overlap_ratio": 0.0,
            "overlap_ratio_new": 0.0, "overlap_ratio_protected": 0.0,
            "overlap_rect": None, "result": "pass",
            "reason": "No protected original top-level non-placeholder objects on this slide."}


def _narrow_body_rect(rect: dict[str, Any], protected: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Keep left/top/height and shrink only the right edge to clear protected content."""
    if not _valid_rect(rect):
        return None
    candidate = dict(rect)
    width_limit = int(rect["width"])
    left = int(rect["left"])
    for item in protected:
        other = item["rect"]
        if _rect_intersection(rect, other)["overlap_area"] <= 0:
            continue
        other_left = int(other["left"])
        if other_left < left:
            return None
        width_limit = min(width_limit, other_left - left)
    if width_limit <= 0 or width_limit >= int(rect["width"]):
        return None
    candidate["width"] = int(width_limit)
    # The nearest obstruction is not necessarily the only obstruction.
    for item in protected:
        if _rect_intersection(candidate, item["rect"])["overlap_area"] > 0:
            return None
    return candidate


def _auxiliary_placement(default_rect: dict[str, Any], protected: list[dict[str, Any]],
                         slide_width: int, slide_height: int,
                         reserved: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Find a safe new label/footer position; original objects are never moved."""
    default_rect = dict(default_rect)
    if not protected:
        return default_rect, [], True
    rect_width, rect_height = int(default_rect["width"]), int(default_rect["height"])
    left_values = [int(default_rect["left"]), int(slide_width * 0.065),
                   int(slide_width * 0.53), int(slide_width) - int(default_rect["left"]) - rect_width]
    top_values = [int(default_rect["top"]), int(slide_height * 0.015), int(slide_height * 0.12),
                  int(slide_height * 0.18), int(slide_height * 0.86), int(slide_height * 0.925),
                  int(slide_height * 0.98) - rect_height]
    candidates = [default_rect]
    for top in top_values:
        for left in left_values:
            candidate = {"left": int(left), "top": int(top), "width": rect_width, "height": rect_height}
            if left < 0 or top < 0 or left + rect_width > slide_width or top + rect_height > slide_height:
                continue
            if candidate not in candidates:
                candidates.append(candidate)
    fallback = None
    for candidate in candidates:
        # These temporary checks carry only geometry; caller adds the final slide/object metadata.
        collisions = [item for item in protected
                      if _rect_intersection(candidate, item["rect"])["overlap_area"] > 0]
        if collisions:
            continue
        if fallback is None:
            fallback = candidate
        if candidate == default_rect or not any(
                _rect_intersection(candidate, rect)["overlap_area"] > 0 for rect in reserved):
            return candidate, [], True
    if fallback is not None:
        return fallback, [], True
    return default_rect, [], False


def _short_evidence_scope(value: Any, limit: int = 72) -> str:
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(item) for item in value)
    elif isinstance(value, dict):
        value = value.get("text") or value.get("scope") or value.get("summary") or ""
    text = canonical_text(value)
    if len(text) <= limit:
        return text
    return text[:max(1, limit - 1)].rstrip() + "…"


def _verify_reopened_originals(retained_slides: list[dict[str, Any]], reopened: Presentation,
                               original_notes: dict[int, str]) -> dict[str, Any]:
    checks = []
    for entry in retained_slides:
        position = entry["slide_number"] - 1
        if position >= len(reopened.slides):
            entry["reopen"] = {"all_original_visuals_preserved": False,
                               "error": "Retained slide is absent after reopening."}
            continue
        current = _shape_inventory(reopened.slides[position].shapes)
        slide_checks = []
        for original in entry["shapes"]:
            kind = original.get("kind")
            if kind not in {"picture", "chart", "table"}:
                continue
            candidates = [shape for shape in current if shape.get("shape_id") == original.get("shape_id") and
                          shape.get("name") == original.get("name")]
            if not candidates:
                candidates = [shape for shape in current if shape.get("shape_id") == original.get("shape_id")]
            same_kind = [shape for shape in candidates if shape.get("kind") == kind]
            exists = bool(same_kind)
            sha256_match = None
            current_sha256 = None
            if kind == "picture":
                current_sha256 = same_kind[0].get("image_sha256") if same_kind else None
                if original.get("image_sha256") is not None:
                    sha256_match = current_sha256 == original.get("image_sha256")
            preserved = exists and sha256_match is not False
            check = {
                "slide": entry["slide"], "slide_number": entry["slide_number"],
                "shape_id": original.get("shape_id"), "name": original.get("name"),
                "type": original.get("type"), "kind": kind, "path": original.get("path"),
                "exists_after_reopen": exists, "original_image_sha256": original.get("image_sha256"),
                "reopened_image_sha256": current_sha256, "image_sha256_match": sha256_match,
                "preserved": preserved,
            }
            checks.append(check)
            slide_checks.append(check)
        entry["reopen"] = {
            "all_original_visuals_preserved": all(check["preserved"] for check in slide_checks),
            "visual_checks": slide_checks,
        }
        original = original_notes.get(position, "")
        if original:
            try:
                reopened_notes = reopened.slides[position].notes_slide.notes_text_frame.text or ""
                entry["notes"]["original_prefix_retained_after_reopen"] = reopened_notes.startswith(original)
            except Exception as exc:
                entry["notes"]["original_prefix_retained_after_reopen"] = False
                entry["notes"]["reopen_warning"] = str(exc)
    kind_counts = {kind: sum(1 for check in checks if check["kind"] == kind)
                   for kind in ("picture", "chart", "table")}
    retained_slides_ok = all(entry.get("reopen", {}).get("all_original_visuals_preserved", False)
                             for entry in retained_slides)
    all_preserved = retained_slides_ok and all(check["preserved"] for check in checks)
    return {
        "status": "pass" if all_preserved else "fail",
        "all_original_visuals_preserved": all_preserved,
        "pictures_preserved": all(check["preserved"] for check in checks if check["kind"] == "picture"),
        "charts_preserved": all(check["preserved"] for check in checks if check["kind"] == "chart"),
        "tables_preserved": all(check["preserved"] for check in checks if check["kind"] == "table"),
        "original_picture_count": kind_counts["picture"],
        "original_chart_count": kind_counts["chart"],
        "original_table_count": kind_counts["table"],
        "checks": checks,
    }


def build_deck(plan: dict[str, Any], context: dict[str, Any], index: dict[str, Any], work: Path, out: Path) -> dict[str, Any]:
    base = context.get("starting_deck") or context.get("template")
    presentation = Presentation(base) if base else Presentation()
    original_layouts = inspect_layouts(base)
    template_compatible = True
    if context.get("template") and context.get("starting_deck") and Path(context["template"]).resolve() != Path(context["starting_deck"]).resolve():
        template_layouts = inspect_layouts(context["template"])
        template_layout_names = {layout["name"] for layout in template_layouts}
        starting_layout_names = {layout["name"] for layout in original_layouts}
        template_presentation = Presentation(context["template"])
        same_geometry = (template_presentation.slide_width == presentation.slide_width and
                         template_presentation.slide_height == presentation.slide_height)
        template_compatible = (_theme_signature(context["template"]) == _theme_signature(context["starting_deck"]) and
                               template_layout_names.issubset(starting_layout_names) and same_geometry)

    has_starting_deck = bool(context.get("starting_deck"))
    original_slides = list(presentation.slides) if has_starting_deck else []
    original_slide_count = len(original_slides)
    planned_count = len(plan["slides"])
    retained_count = min(original_slide_count, planned_count)
    retained_slides = []
    removed_slides = []
    original_notes: dict[int, str] = {}
    for position, slide in enumerate(original_slides):
        if position >= retained_count:
            removed_slides.append(_removed_slide_record(slide, position + 1, original_slide_count, planned_count))
            continue
        snapshots = _shape_inventory(slide.shapes)
        try:
            notes_text = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            notes_text = ""
        original_notes[position] = notes_text
        retained_slides.append({
            "slide": plan["slides"][position].get("id", f"S{position + 1:02d}"),
            "slide_number": position + 1, "source_slide_id": getattr(slide, "slide_id", None),
            "snapshot": "before_edit", "shapes": snapshots,
            "shape_actions": [_shape_action(snapshot) for snapshot in snapshots],
            "added_shapes": [], "text_updates": [],
            "preserved_nonplaceholder_count": sum(1 for snapshot in snapshots if snapshot["is_top_level"] and
                                                   not snapshot["is_placeholder"]),
            "notes": {"original_characters": len(notes_text),
                      "original_sha256": hashlib.sha256(notes_text.encode("utf-8")).hexdigest(),
                      "action": "pending"},
        })

    # Only a template's example slides are disposable; no starting-deck slide is removed here.
    if base and not has_starting_deck:
        while len(presentation.slides):
            _remove_slide(presentation, 0)
    while len(presentation.slides) < planned_count:
        position = len(presentation.slides)
        role = str(plan["slides"][position].get("role", "evidence"))
        presentation.slides.add_slide(_choose_layout(presentation, role))
    # Starting-deck overflow can only be removed from the tail, and every removal was logged above.
    while len(presentation.slides) > planned_count:
        _remove_slide(presentation, len(presentation.slides) - 1)

    font = discover_font(plan.get("language", "en"), plan.get("requested_font"))
    assignments = []
    fit_checks = []
    visual_warnings = []
    collision_checks = []
    text_updates = []
    added_slides = []
    width, height = presentation.slide_width, presentation.slide_height
    for position, (slide_model, slide) in enumerate(zip(plan["slides"], presentation.slides)):
        retained = retained_slides[position] if position < retained_count else None
        original_top_level_ids = {snapshot["shape_id"] for snapshot in retained["shapes"]
                                  if snapshot["is_top_level"]} if retained else set()
        if not base:
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = RGBColor(250, 252, 254)
            band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, width, int(height * 0.025))
            band.fill.solid()
            band.fill.fore_color.rgb = ACCENT
            band.line.fill.background()

        # Capture protected originals before adding or rewriting any plan content.
        title = _placeholder(slide, TITLE_TYPES)
        if title is not None and not getattr(title, "has_text_frame", False):
            title = None
        body = _placeholder(slide, BODY_TYPES)
        if body is not None and not getattr(body, "has_text_frame", False):
            body = None
        updating_ids = {int(shape.shape_id) for shape in (title, body)
                        if shape is not None and getattr(shape, "shape_id", None) is not None}
        protected = _protected_rects(slide, width, height, updating_ids) if retained else []
        if not protected:
            collision_checks.append(_no_protected_check(slide_model["id"], position + 1))

        title_obstacles = list(protected)
        retained_body_rect = _geometry(body) if retained and body is not None else None
        if retained_body_rect is not None and _valid_rect(retained_body_rect):
            title_obstacles.append({"shape_id": getattr(body, "shape_id", None),
                                    "name": str(getattr(body, "name", "Retained body placeholder")) + " [body placeholder]",
                                    "kind": "body_placeholder", "rect": retained_body_rect,
                                    "page_coverage": None})
        title_was_placeholder = title is not None
        if title is None:
            default_title_rect = {"left": int(width * 0.055), "top": int(height * 0.065),
                                  "width": int(width * 0.89), "height": int(height * 0.105)}
            title_rect = dict(default_title_rect)
            title_checks = _collision_checks_for(slide_model["id"], position + 1, "new_title", title_rect, title_obstacles)
            if _has_collision(title_checks):
                unresolved_title_checks = title_checks
                alternatives = [
                    {"left": int(width * 0.055), "top": int(height * 0.18),
                     "width": int(width * 0.89), "height": int(height * 0.085)},
                    {"left": int(width * 0.055), "top": int(height * 0.005),
                     "width": int(width * 0.89), "height": int(height * 0.055)},
                ]
                for candidate in alternatives:
                    candidate_checks = _collision_checks_for(slide_model["id"], position + 1,
                                                             "new_title", candidate, title_obstacles)
                    if not _has_collision(candidate_checks):
                        title_rect = candidate
                        title_checks = candidate_checks
                        for check in title_checks:
                            check["action"] = "relocated_new_title_to_verified_free_region"
                        break
                else:
                    title_checks = unresolved_title_checks
                    for check in title_checks:
                        check["action"] = "unresolved_new_title_collision"
            collision_checks.extend(title_checks)
            title = slide.shapes.add_textbox(title_rect["left"], title_rect["top"],
                                             title_rect["width"], title_rect["height"])
        old_title = title.text if title_was_placeholder else ""
        old_title_geometry = _geometry(title)
        title_text = str(slide_model.get("title") or slide_model.get("role") or "Evidence")
        title_fit = _write_title(title, title_text, font)

        body_was_placeholder = body is not None
        if body is None:
            body = slide.shapes.add_textbox(int(width * 0.065), int(height * 0.25), int(width * 0.86), int(height * 0.54))
        old_body = body.text if body_was_placeholder else ""
        old_body_geometry = _geometry(body)
        resolved_visual, visual_warning = _resolve_visual(slide_model.get("visual"), index)
        resolved_slide_model = dict(slide_model) | {"visual": resolved_visual}
        visual_path = None
        visual_preflight = []
        picture_rect = {"left": int(width * 0.53), "top": int(height * 0.25),
                        "width": int(width * 0.41), "height": int(height * 0.57)}
        caption_rect = {"left": picture_rect["left"], "top": int(height * 0.835),
                        "width": picture_rect["width"], "height": int(height * 0.055)}
        if visual_warning:
            warning = {"slide": slide_model["id"], "reason": visual_warning}
            if resolved_visual.get("asset_id") is not None:
                warning["asset_id"] = resolved_visual.get("asset_id")
            visual_warnings.append(warning)
        else:
            requests_source_visual = resolved_visual.get("type", "none") not in {"none", "text", "table"}
            if requests_source_visual:
                visual_preflight = (
                    _collision_checks_for(slide_model["id"], position + 1, "new_picture", picture_rect, protected) +
                    _collision_checks_for(slide_model["id"], position + 1, "caption", caption_rect, protected))
                if _has_collision(visual_preflight):
                    conflict_names = sorted({check["protected_object"] for check in visual_preflight
                                             if check["result"] == "collision"})
                    for check in visual_preflight:
                        check["action"] = "skipped_source_visual_no_alternate_position"
                    collision_checks.extend(visual_preflight)
                    visual_preflight = []
                    visual_warning = ("Collision: source visual skipped before rendering because its planned picture/caption "
                                      "rectangle intersects protected original object(s): " + ", ".join(conflict_names) +
                                      ". No alternate position was used.")
                    warning = {"slide": slide_model["id"], "reason": visual_warning,
                               "collision": True, "skipped": True,
                               "protected_objects": conflict_names}
                    if resolved_visual.get("asset_id") is not None:
                        warning["asset_id"] = resolved_visual.get("asset_id")
                    visual_warnings.append(warning)
            if not visual_warning:
                visual_path, visual_warning = _render_visual(resolved_slide_model, index, work)
                if visual_warning:
                    warning = {"slide": slide_model["id"], "reason": visual_warning}
                    if resolved_visual.get("asset_id") is not None:
                        warning["asset_id"] = resolved_visual.get("asset_id")
                    visual_warnings.append(warning)
                    visual_preflight = []

        label_top = max(int(height * 0.18), int(title.top + title.height + height * 0.005))
        body_top = max(int(height * 0.25), int(label_top + height * 0.05))
        default_body_rect = {"left": int(width * 0.065), "top": body_top,
                             "width": int(width * 0.87),
                             "height": max(int(height * 0.2), int(height * 0.86) - body_top)}
        preserve_body_geometry = bool(retained and body_was_placeholder and _valid_rect(old_body_geometry))
        body_rect = dict(old_body_geometry) if preserve_body_geometry else dict(default_body_rect)
        if visual_path:
            body_rect["width"] = max(1, int(int(body_rect["width"]) * 0.53))
        initial_body_checks = _collision_checks_for(slide_model["id"], position + 1, "body", body_rect, protected)
        body_checks = initial_body_checks
        body_action = ("retained_original_geometry" if preserve_body_geometry and not visual_path else
                       "narrowed_for_source_visual" if visual_path else "default_geometry")
        if _has_collision(initial_body_checks):
            narrowed = _narrow_body_rect(body_rect, protected)
            if narrowed is not None:
                narrowed_checks = _collision_checks_for(slide_model["id"], position + 1, "body", narrowed, protected)
                initial_by_object = {(check["protected_object_id"], check["protected_object"]): check
                                     for check in initial_body_checks}
                for check in narrowed_checks:
                    initial = initial_by_object[(check["protected_object_id"], check["protected_object"])]
                    if initial["overlap_area"]:
                        check["initial_overlap_area"] = initial["overlap_area"]
                        check["initial_overlap_ratio"] = initial["overlap_ratio"]
                    check["action"] = "narrowed_body_to_avoid_protected_objects"
                body_rect = narrowed
                body_checks = narrowed_checks
                body_action = "narrowed_to_avoid_collision"
            else:
                for check in initial_body_checks:
                    check["action"] = "collision_unresolved_body_cannot_be_narrowed"
                body_action = "collision_unresolved"
        else:
            for check in body_checks:
                check["action"] = body_action
        collision_checks.extend(body_checks)
        if not preserve_body_geometry or any(body_rect[field] != old_body_geometry.get(field)
                                             for field in ("left", "top", "width", "height")):
            body.left = int(body_rect["left"])
            body.top = int(body_rect["top"])
            body.width = int(body_rect["width"])
            body.height = int(body_rect["height"])
        fit = _write_text(body, slide_model, font, visual_path is not None)
        fit.update(title_fit)
        fit["estimated_overflow"] = bool(fit["body_estimated_overflow"] or fit["title_estimated_overflow"])
        fit.update({"slide": slide_model["id"], "body_geometry": _geometry(body),
                    "body_geometry_preserved": preserve_body_geometry and _geometry(body) == old_body_geometry,
                    "body_collision_action": body_action, "protected_object_count": len(protected)})
        fit_checks.append(fit)

        if retained:
            for shape, field, old_text, new_text, old_geometry, was_placeholder in (
                    (title, "title", old_title, title.text, old_title_geometry, title_was_placeholder),
                    (body, "body", old_body, body.text, old_body_geometry, body_was_placeholder)):
                new_geometry = _geometry(shape)
                update = {"slide": slide_model["id"], "slide_number": position + 1,
                          "field": field, "shape_id": getattr(shape, "shape_id", None),
                          "shape_name": getattr(shape, "name", ""), "shape_type": str(shape.shape_type),
                          "action": "updated_placeholder" if was_placeholder else "added_textbox",
                          "old_text": old_text, "new_text": new_text,
                          "old_geometry": old_geometry, "new_geometry": new_geometry,
                          "geometry_preserved": old_geometry == new_geometry}
                retained["text_updates"].append(update)
                text_updates.append(update)
                action = "text_updated" if old_geometry == new_geometry else "text_and_geometry_updated"
                for shape_action in retained["shape_actions"]:
                    if shape_action["path"] == str(getattr(shape, "shape_id", None)):
                        shape_action["action"] = action
                        shape_action["field"] = field

        strength = str(slide_model.get("evidence_strength", "moderate"))
        evidence = slide_model.get("evidence", [])
        locators = []
        for item in evidence[:2]:
            locator = f"{item.get('source', '?')} p.{item.get('page')}" if item.get("page") is not None else f"{item.get('source', '?')} line {item.get('line', '?')}"
            if item.get("figure"):
                locator += f", {item['figure']}"
            locators.append(locator)
        scope_value = slide_model.get("evidence_scope")
        if scope_value is None:
            global_scope = plan.get("evidence_scope")
            if isinstance(global_scope, dict) and not any(key in global_scope for key in ("text", "scope", "summary")):
                scope_value = global_scope.get(slide_model["id"])
            else:
                scope_value = global_scope
        evidence_scope = _short_evidence_scope(scope_value)
        label_text = f"{slide_model['id']}  |  {slide_model.get('role', 'evidence').upper()}  |  EVIDENCE: {strength.upper()}"
        if evidence_scope:
            label_text += f"  |  SCOPE: {evidence_scope}"
        label_default = {"left": int(width * 0.065), "top": label_top,
                         "width": int(width * (0.87 if evidence_scope else 0.6)),
                         "height": int(height * 0.045)}
        reserved = [_geometry(title), _geometry(body)]
        if visual_path:
            reserved.extend([picture_rect, caption_rect])
        label_rect, _, label_safe = _auxiliary_placement(label_default, protected, width, height, reserved)
        label_default_checks = _collision_checks_for(slide_model["id"], position + 1, "label", label_default, protected)
        label = None
        if label_safe:
            label_checks = _collision_checks_for(slide_model["id"], position + 1, "label", label_rect, protected)
            initial_by_object = {(check["protected_object_id"], check["protected_object"]): check
                                 for check in label_default_checks}
            for check in label_checks:
                check["action"] = "placed" if label_rect == label_default else "relocated_new_label"
                initial = initial_by_object.get((check["protected_object_id"], check["protected_object"]))
                if initial and initial["overlap_area"]:
                    check["initial_overlap_area"] = initial["overlap_area"]
                    check["initial_overlap_ratio"] = initial["overlap_ratio"]
            collision_checks.extend(label_checks)
            label = slide.shapes.add_textbox(**label_rect)
            label_run = label.text_frame.paragraphs[0].add_run()
            label_run.text = label_text
            _set_run(label_run, 10, font, WEAK if strength in {"weak", "speculative"} else ACCENT, True)
        else:
            for check in label_default_checks:
                check["action"] = "skipped_label_no_collision_free_placement"
            collision_checks.extend(label_default_checks)

        footer_default = {"left": int(width * 0.065), "top": int(height * 0.925),
                          "width": int(width * 0.87), "height": int(height * 0.04)}
        footer_reserved = reserved + ([_geometry(label)] if label is not None else [])
        footer_rect, _, footer_safe = _auxiliary_placement(footer_default, protected, width, height, footer_reserved)
        footer_default_checks = _collision_checks_for(slide_model["id"], position + 1, "footer", footer_default, protected)
        footer = None
        if footer_safe:
            footer_checks = _collision_checks_for(slide_model["id"], position + 1, "footer", footer_rect, protected)
            initial_by_object = {(check["protected_object_id"], check["protected_object"]): check
                                 for check in footer_default_checks}
            for check in footer_checks:
                check["action"] = "placed" if footer_rect == footer_default else "relocated_new_footer"
                initial = initial_by_object.get((check["protected_object_id"], check["protected_object"]))
                if initial and initial["overlap_area"]:
                    check["initial_overlap_area"] = initial["overlap_area"]
                    check["initial_overlap_ratio"] = initial["overlap_ratio"]
            collision_checks.extend(footer_checks)
            footer = slide.shapes.add_textbox(**footer_rect)
            footer_run = footer.text_frame.paragraphs[0].add_run()
            footer_run.text = f"Source: {'; '.join(locators) or 'unresolved'}  |  {slide_model.get('seconds', 0)} s"
            _set_run(footer_run, 9, font, MUTED)
        else:
            for check in footer_default_checks:
                check["action"] = "skipped_footer_no_collision_free_placement"
            collision_checks.extend(footer_default_checks)

        if visual_path:
            _add_picture_contain(slide, visual_path, picture_rect["left"], picture_rect["top"],
                                 picture_rect["width"], picture_rect["height"])
            caption = slide.shapes.add_textbox(**caption_rect)
            caption_run = caption.text_frame.paragraphs[0].add_run()
            caption_text = resolved_visual.get("caption")
            caption_run.text = str(caption_text if caption_text is not None else "Original source visual; see evidence map.")
            _set_run(caption_run, 9, font, MUTED)
            for check in visual_preflight:
                check["action"] = "rendered" if check["new_object"] == "new_picture" else "rendered_caption"
            collision_checks.extend(visual_preflight)
        notes = slide_model.get("notes", {})
        note_text = "\n".join([
            f"TIME: {slide_model.get('seconds', 0)} seconds; section={slide_model.get('section', 'main')}",
            f"TRANSITION: {notes.get('transition', '')}", f"EMPHASIS: {notes.get('emphasis', '')}",
            f"PAUSE: {notes.get('pause', '')}", f"DELIVERY: {notes.get('delivery', '')}",
            "EVIDENCE: " + "; ".join(locators),
        ])
        try:
            notes_status = _write_notes(slide, note_text, original_notes.get(position, ""))
        except Exception as exc:
            notes_status = f"failed: {exc}"
        if retained:
            retained["notes"].update({"action": notes_status, "appended_characters": len(note_text)})
        assignments.append({"slide": slide_model["id"], "slide_number": position + 1,
                            "role": slide_model.get("role", "evidence"),
                            "origin": "retained" if retained else "added",
                            "layout": slide.slide_layout.name, "title_placeholder": title.is_placeholder,
                            "body_placeholder": body.is_placeholder, "notes": notes_status})
        if not retained:
            added_slides.append({"slide": slide_model["id"], "slide_number": position + 1,
                                 "role": slide_model.get("role", "evidence"), "layout": slide.slide_layout.name})
        if retained:
            current_shapes = _shape_inventory(slide.shapes)
            for snapshot in current_shapes:
                if snapshot["is_top_level"] and snapshot["shape_id"] not in original_top_level_ids:
                    action = _shape_action(snapshot, "added")
                    action["reason"] = "New plan content; no original non-placeholder shape was removed."
                    retained["added_shapes"].append(action)
                    retained["shape_actions"].append(action)

    target = out / "deck.pptx"
    presentation.save(target)
    reopened = Presentation(str(target))
    reopen_verification = _verify_reopened_originals(retained_slides, reopened, original_notes)
    preservation = {
        "mode": "preservative_edit" if has_starting_deck else "new_deck",
        "starting_slide_count": original_slide_count, "planned_slide_count": planned_count,
        "retained_slide_count": len(retained_slides), "retained_slides": retained_slides,
        "text_updates": text_updates, "removed_slides": removed_slides, "added_slides": added_slides,
        "preserved_nonplaceholder_count": sum(entry["preserved_nonplaceholder_count"] for entry in retained_slides),
        "reopen": reopen_verification,
    }
    return {"deck": str(target), "slide_width": width, "slide_height": height,
            "base_deck": base,
            "template_used": bool(context.get("template")) and (base == context.get("template") or template_compatible),
            "template_compatible_with_start": template_compatible,
            "starting_deck_used": has_starting_deck, "font": font,
            "layout_map": {"available_layouts": original_layouts, "assignments": assignments},
            "fit_checks": fit_checks, "visual_warnings": visual_warnings,
            "collision_checks": collision_checks,
            "collision_count": sum(1 for check in collision_checks if check.get("result") == "collision"),
            "reopened_slide_count": len(reopened.slides),
            "notes_nonempty": [bool(canonical_text(slide.notes_slide.notes_text_frame.text)) for slide in reopened.slides],
            "preservation": preservation}
