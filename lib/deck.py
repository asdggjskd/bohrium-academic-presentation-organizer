"""Editable PPTX assembly with native placeholders, notes, and sourced visuals."""
from __future__ import annotations

import hashlib
import math
import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE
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


def _clear_slide(slide: Any) -> None:
    for shape in list(slide.shapes):
        if shape.is_placeholder and shape.placeholder_format.type in FOOTER_TYPES:
            continue
        if shape.is_placeholder and shape.placeholder_format.type in BODY_TYPES | TITLE_TYPES:
            if shape.has_text_frame:
                shape.text_frame.clear()
            continue
        shape._element.getparent().remove(shape._element)


def _placeholder(slide: Any, types: set[Any]) -> Any | None:
    for shape in slide.placeholders:
        if shape.placeholder_format.type in types:
            return shape
    return None


def _set_run(run: Any, size: int, font: dict[str, Any], color: RGBColor = DARK, bold: bool = False) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    if font.get("path"):
        run.font.name = font["family"]


def _fit_size(text: str, width: int, height: int, start: int, minimum: int) -> tuple[int, bool]:
    import unicodedata

    width_pt = max(20, width / 12700 - 18)
    height_pt = max(20, height / 12700 - 14)
    weight = sum(1.8 if unicodedata.east_asian_width(char) in {"W", "F"} else 1.0 for char in text)
    for size in range(start, max(minimum - 1, start - 4), -1):
        lines = max(1, math.ceil(weight * size * 0.52 / width_pt))
        if lines * size * 1.23 <= height_pt:
            return size, False
    return max(minimum, start - 4), True


def _write_text(shape: Any, slide: dict[str, Any], font: dict[str, Any], has_visual: bool) -> dict[str, Any]:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.08)
    frame.margin_right = Inches(0.08)
    frame.margin_top = Inches(0.06)
    frame.margin_bottom = Inches(0.05)
    if has_visual:
        shape.width = int(shape.width * 0.53)
    claim = str(slide.get("claim", ""))
    size, overflow = _fit_size(claim, shape.width, shape.height, 23 if not has_visual else 20, 17)
    paragraph = frame.paragraphs[0]
    paragraph.text = ""
    from pptx.oxml.xmlchemy import OxmlElement
    properties = paragraph._p.get_or_add_pPr()
    properties.append(OxmlElement("a:buNone"))
    run = paragraph.add_run()
    run.text = claim
    _set_run(run, size, font, DARK, True)
    paragraph.space_after = Pt(12)
    seen = {comparable_text(claim)}
    for item in as_list(slide.get("on_slide")):
        text = canonical_text(item)
        if not text or comparable_text(text) in seen:
            continue
        seen.add(comparable_text(text))
        paragraph = frame.add_paragraph()
        run = paragraph.add_run()
        run.text = "• " + text
        _set_run(run, 17 if has_visual else 19, font, DARK)
        paragraph.space_after = Pt(7)
    return {"claim_font_pt": size, "estimated_overflow": overflow}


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
            bbox = visual.get("bbox")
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
            pixmap = page.get_pixmap(matrix=fitz.Matrix(1.7, 1.7), clip=clip, alpha=False)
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
    reusing = bool(context.get("starting_deck") and len(presentation.slides))
    if base and not reusing:
        while len(presentation.slides):
            _remove_slide(presentation, 0)
    while len(presentation.slides) < len(plan["slides"]):
        presentation.slides.add_slide(_choose_layout(presentation, "evidence"))
    while len(presentation.slides) > len(plan["slides"]):
        _remove_slide(presentation, len(presentation.slides) - 1)
    font = discover_font(plan.get("language", "en"), plan.get("requested_font"))
    assignments = []
    fit_checks = []
    visual_warnings = []
    width, height = presentation.slide_width, presentation.slide_height
    for position, (slide_model, slide) in enumerate(zip(plan["slides"], presentation.slides)):
        if reusing:
            _clear_slide(slide)
        if not base:
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = RGBColor(250, 252, 254)
            band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, width, int(height * 0.025))
            band.fill.solid()
            band.fill.fore_color.rgb = ACCENT
            band.line.fill.background()
        title = _placeholder(slide, TITLE_TYPES)
        if title is None:
            title = slide.shapes.add_textbox(int(width * 0.055), int(height * 0.065), int(width * 0.89), int(height * 0.105))
        title.text_frame.clear()
        title.text_frame.word_wrap = True
        run = title.text_frame.paragraphs[0].add_run()
        run.text = str(slide_model.get("title") or slide_model.get("role") or "Evidence")
        _set_run(run, 27, font, DARK, True)
        body = _placeholder(slide, BODY_TYPES)
        if body is None:
            body = slide.shapes.add_textbox(int(width * 0.065), int(height * 0.25), int(width * 0.86), int(height * 0.54))
        visual_path, visual_warning = _render_visual(slide_model, index, work)
        if visual_warning:
            visual_warnings.append({"slide": slide_model["id"], "reason": visual_warning})
        label_top = max(int(height * 0.18), int(title.top + title.height + height * 0.005))
        body_top = max(int(height * 0.25), int(label_top + height * 0.05))
        body.left = int(width * 0.065)
        body.top = body_top
        body.width = int(width * 0.87)
        body.height = max(int(height * 0.2), int(height * 0.86) - body_top)
        fit = _write_text(body, slide_model, font, visual_path is not None)
        fit.update({"slide": slide_model["id"]})
        fit_checks.append(fit)
        strength = str(slide_model.get("evidence_strength", "moderate"))
        label = slide.shapes.add_textbox(int(width * 0.065), label_top, int(width * 0.6), int(height * 0.045))
        label_run = label.text_frame.paragraphs[0].add_run()
        label_run.text = f"{slide_model['id']}  |  {slide_model.get('role', 'evidence').upper()}  |  EVIDENCE: {strength.upper()}"
        _set_run(label_run, 10, font, WEAK if strength in {"weak", "speculative"} else ACCENT, True)
        evidence = slide_model.get("evidence", [])
        locators = []
        for item in evidence[:2]:
            locator = f"{item.get('source', '?')} p.{item.get('page')}" if item.get("page") is not None else f"{item.get('source', '?')} line {item.get('line', '?')}"
            if item.get("figure"):
                locator += f", {item['figure']}"
            locators.append(locator)
        footer = slide.shapes.add_textbox(int(width * 0.065), int(height * 0.925), int(width * 0.87), int(height * 0.04))
        footer_run = footer.text_frame.paragraphs[0].add_run()
        footer_run.text = f"Source: {'; '.join(locators) or 'unresolved'}  |  {slide_model.get('seconds', 0)} s"
        _set_run(footer_run, 9, font, MUTED)
        if visual_path:
            picture_left = int(width * 0.53)
            picture_top = int(height * 0.25)
            picture_width = int(width * 0.41)
            picture_height = int(height * 0.57)
            _add_picture_contain(slide, visual_path, picture_left, picture_top, picture_width, picture_height)
            caption = slide.shapes.add_textbox(picture_left, int(height * 0.835), picture_width, int(height * 0.055))
            caption_run = caption.text_frame.paragraphs[0].add_run()
            caption_run.text = str(slide_model["visual"].get("caption", "Original source visual; see evidence map."))
            _set_run(caption_run, 9, font, MUTED)
        notes = slide_model.get("notes", {})
        note_text = "\n".join([
            f"TIME: {slide_model.get('seconds', 0)} seconds; section={slide_model.get('section', 'main')}",
            f"TRANSITION: {notes.get('transition', '')}", f"EMPHASIS: {notes.get('emphasis', '')}",
            f"PAUSE: {notes.get('pause', '')}", f"DELIVERY: {notes.get('delivery', '')}",
            "EVIDENCE: " + "; ".join(locators),
        ])
        try:
            slide.notes_slide.notes_text_frame.text = note_text
            notes_status = "written"
        except Exception as exc:
            notes_status = f"failed: {exc}"
        assignments.append({"slide": slide_model["id"], "slide_number": position + 1,
                            "layout": slide.slide_layout.name, "title_placeholder": title.is_placeholder,
                            "body_placeholder": body.is_placeholder, "notes": notes_status})
    target = out / "deck.pptx"
    presentation.save(target)
    reopened = Presentation(str(target))
    return {"deck": str(target), "slide_width": width, "slide_height": height,
            "base_deck": base,
            "template_used": bool(context.get("template")) and (base == context.get("template") or template_compatible),
            "template_compatible_with_start": template_compatible,
            "starting_deck_used": bool(context.get("starting_deck")), "font": font,
            "layout_map": {"available_layouts": original_layouts, "assignments": assignments},
            "fit_checks": fit_checks, "visual_warnings": visual_warnings,
            "reopened_slide_count": len(reopened.slides),
            "notes_nonempty": [bool(canonical_text(slide.notes_slide.notes_text_frame.text)) for slide in reopened.slides]}
