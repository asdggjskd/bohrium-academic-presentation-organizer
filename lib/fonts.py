"""Discover real fonts and record substitutions without claiming unavailable glyphs."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _run(command: list[str]) -> str:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=20)
        return completed.stdout if completed.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def discover_font(language: str = "en", requested: str | None = None) -> dict[str, Any]:
    candidates: list[tuple[str, str]] = []
    fc_list = shutil.which("fc-list")
    if fc_list:
        pattern = ":lang=zh" if str(language).lower().startswith("zh") else ":"
        output = _run([fc_list, pattern, "family", "file"])
        for line in output.splitlines():
            if ":" in line:
                file_name, families = line.split(":", 1)
                family = families.split(":", 1)[0].strip().split(",")[0]
                if file_name.strip() and family:
                    candidates.append((family, file_name.strip()))
    if os.name == "nt":
        for family, file_name in [("Microsoft YaHei", "msyh.ttc"), ("SimSun", "simsun.ttc"),
                                  ("Arial", "arial.ttf"), ("Calibri", "calibri.ttf")]:
            path = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / file_name
            if path.is_file():
                candidates.append((family, str(path)))
    preferred = []
    if requested:
        preferred.append(requested)
    if str(language).lower().startswith("zh"):
        preferred += ["Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimSun"]
    preferred += ["Liberation Sans", "DejaVu Sans", "Arial", "Calibri"]
    for wanted in preferred:
        for family, path in candidates:
            if wanted.lower() in family.lower() and Path(path).is_file():
                return {"requested": requested, "family": family, "path": path,
                        "substituted": bool(requested and requested.lower() not in family.lower()),
                        "reason": "Selected from fonts discovered on the runtime."}
    for family, path in candidates:
        if Path(path).is_file():
            return {"requested": requested, "family": family, "path": path,
                    "substituted": True, "reason": "No preferred family was available; this is an explicit fallback."}
    return {"requested": requested, "family": requested or "sans-serif", "path": None,
            "substituted": True, "reason": "No usable font file was discovered; renderer fallback is required."}


def font_inventory() -> list[dict[str, str]]:
    fc_list = shutil.which("fc-list")
    output = _run([fc_list, ":", "family", "file"]) if fc_list else ""
    result = []
    for line in output.splitlines()[:120]:
        if ":" in line:
            path, family = line.split(":", 1)
            result.append({"family": family.strip(), "path": path.strip()})
    if os.name == "nt":
        font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for file_name in ("msyh.ttc", "simsun.ttc", "arial.ttf", "calibri.ttf"):
            if (font_dir / file_name).is_file():
                result.append({"family": file_name, "path": str(font_dir / file_name)})
    return result
