"""Render the final PPTX to PDF and page images; never substitute a mock preview."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .util import canonical_text, sha256_file


def _run(command: list[str], timeout: int = 240) -> dict[str, Any]:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return {"returncode": completed.returncode, "stdout": completed.stdout[-4000:], "stderr": completed.stderr[-4000:]}
    except subprocess.TimeoutExpired:
        return {"returncode": 124, "stdout": "", "stderr": "renderer timeout"}
    except OSError as exc:
        return {"returncode": 127, "stdout": "", "stderr": str(exc)}


def _powerpoint_export(deck: Path, pdf: Path) -> dict[str, Any]:
    if os.name != "nt":
        return {"returncode": 127, "stderr": "PowerPoint COM is only available on Windows."}
    def quoted(value: Path) -> str:
        return "'" + str(value).replace("'", "''") + "'"
    script = (
        "$ErrorActionPreference='Stop'; $app=$null; $pres=$null; try {"
        "$app=New-Object -ComObject PowerPoint.Application;"
        f"$pres=$app.Presentations.Open({quoted(deck)},$true,$false,$false);"
        f"$pres.SaveAs({quoted(pdf)},32);$pres.Close();$pres=$null;$app.Quit();$app=$null"
        "} finally { if ($pres -ne $null) {$pres.Close()}; if ($app -ne $null) {$app.Quit()} }"
    )
    return _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], 240)


def _pdf_info(pdf: Path) -> dict[str, Any]:
    import fitz

    with fitz.open(pdf) as document:
        fonts = sorted({font[3] for page in document for font in page.get_fonts(full=True) if len(font) > 3})
        return {"page_count": len(document), "fonts": fonts}


def _render_pages(pdf: Path, out: Path, expected_pages: int) -> tuple[list[dict[str, Any]], str]:
    from PIL import Image, ImageStat

    for old in out.iterdir():
        if old.is_file() and re.fullmatch(r"page-\d+\.png", old.name):
            old.unlink()
    pdftoppm = shutil.which("pdftoppm")
    checks = []
    if pdftoppm:
        for number in range(1, expected_pages + 1):
            target = out / f"page-{number:02d}"
            result = _run([pdftoppm, "-f", str(number), "-l", str(number), "-singlefile", "-r", "110", "-png",
                           str(pdf), str(target)], 90)
            if result["returncode"] != 0:
                checks.append({"page": number, "result": "fail", "detail": result["stderr"]})
        renderer = "pdftoppm"
    else:
        import fitz

        with fitz.open(pdf) as document:
            for number, page in enumerate(document, 1):
                page.get_pixmap(matrix=fitz.Matrix(110 / 72, 110 / 72), alpha=False).save(out / f"page-{number:02d}.png")
        renderer = "pymupdf"
    if len(checks) != expected_pages:
        checks = []
        for number in range(1, expected_pages + 1):
            path = out / f"page-{number:02d}.png"
            if not path.is_file():
                checks.append({"page": number, "result": "fail", "detail": "missing PNG"})
                continue
            try:
                with Image.open(path) as image:
                    gray = image.convert("L")
                    extrema = gray.getextrema()
                    deviation = ImageStat.Stat(gray).stddev[0]
                    size = image.size
                nonblank = path.stat().st_size > 1024 and extrema[1] - extrema[0] > 12 and deviation > 0.5
                checks.append({"page": number, "result": "pass" if nonblank else "fail", "bytes": path.stat().st_size,
                               "width": size[0], "height": size[1], "gray_stddev": round(deviation, 2),
                               "detail": "rendered from final deck PDF" if nonblank else "blank or nearly blank"})
            except Exception as exc:
                checks.append({"page": number, "result": "fail", "detail": str(exc)})
    return checks, renderer


def _text_key(value: Any) -> str:
    text = canonical_text(value).lower().replace("−", "-")
    text = re.sub(r"(?<=[a-z])[-‐]\s+(?=[a-z])", "", text)
    # Preserve numeric signs and decimal/exponent points: 9.5 and 95 are not interchangeable.
    return re.sub(r"[^\w%+.\\-]+", "", text)


def _pdf_text_checks(pdf: Path, slides: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if slides is None:
        return []
    import fitz

    checks = []
    with fitz.open(pdf) as document:
        for number, slide in enumerate(slides, 1):
            page_text = document[number - 1].get_text("text", sort=True) if number <= len(document) else ""
            page_key = _text_key(page_text)
            expected = [("title", slide.get("title")), ("claim", slide.get("claim"))]
            claim_key = _text_key(slide.get("claim"))
            expected.extend(("bullet", item) for item in slide.get("on_slide", [])
                            if _text_key(item) and _text_key(item) != claim_key)
            missing = [kind for kind, text in expected if _text_key(text) and _text_key(text) not in page_key]
            checks.append({"page": number, "slide_id": slide.get("id"), "result": "pass" if not missing else "fail",
                           "missing_text": missing, "expected_items": len(expected),
                           "detail": "All native title, claim, and bullet text was read back from the final PDF."
                           if not missing else "Expected native text is absent from the final PDF; clipping or font loss must be resolved."})
    return checks


def export_deck(deck: Path, out: Path, work: Path, expected_pages: int, slides: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    pdf = out / "deck.pdf"
    if pdf.exists():
        pdf.unlink()
    # A failed rerun must never leave previews from an earlier deck looking current.
    for old in out.iterdir():
        if old.is_file() and re.fullmatch(r"page-\d+\.png", old.name):
            old.unlink()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    attempts = []
    renderer = None
    if soffice:
        profile = work / "libreoffice-profile"
        profile.mkdir(parents=True, exist_ok=True)
        result = _run([soffice, "--headless", f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "pdf",
                       "--outdir", str(out), str(deck)], 240)
        attempts.append({"renderer": "libreoffice", **result})
        if result["returncode"] == 0 and pdf.is_file():
            renderer = "libreoffice"
    if renderer is None and os.name == "nt":
        result = _powerpoint_export(deck, pdf)
        attempts.append({"renderer": "powerpoint_com", **result})
        if result["returncode"] == 0 and pdf.is_file():
            renderer = "powerpoint_com"
    if renderer is None:
        return {"success": False, "renderer": "missing", "attempts": attempts, "pdf": None, "previews": [],
                "page_checks": [], "detail": "No final-deck PDF renderer succeeded; no substitute preview was generated."}
    try:
        info = _pdf_info(pdf)
        if info["page_count"] != expected_pages:
            return {"success": False, "renderer": renderer, "attempts": attempts, "pdf": str(pdf),
                    "previews": [], "page_checks": [], "detail": f"PDF has {info['page_count']} pages; expected {expected_pages}."}
        page_checks, rasterizer = _render_pages(pdf, out, expected_pages)
        text_checks = _pdf_text_checks(pdf, slides)
        previews = [f"page-{number:02d}.png" for number in range(1, expected_pages + 1)]
        success = (all(check.get("result") == "pass" for check in page_checks) and
                   all(check.get("result") == "pass" for check in text_checks))
        return {"success": success, "renderer": renderer, "rasterizer": rasterizer, "attempts": attempts,
                "pdf": str(pdf), "pdf_sha256": sha256_file(pdf), "pdf_page_count": info["page_count"],
                "pptx_sha256": sha256_file(deck),
                "pdf_fonts": info["fonts"], "previews": previews, "page_checks": page_checks, "text_checks": text_checks,
                "detail": "PDF and nonblank PNG files were rendered from the final PPTX; native title/claim/bullet text was read back."}
    except Exception as exc:
        return {"success": False, "renderer": renderer, "attempts": attempts, "pdf": str(pdf), "previews": [],
                "page_checks": [], "detail": str(exc)}
