"""Honest runtime inventory retained with every case result."""
from __future__ import annotations

import importlib.util
import importlib.metadata
import platform
import shutil
import sys
from pathlib import Path

from .fonts import font_inventory


def probe_runtime() -> dict:
    modules = ["pptx", "PIL", "fitz", "fontTools", "yaml", "lxml"]
    commands = ["libreoffice", "soffice", "pdftoppm", "pdftotext", "pdffonts", "fc-list"]
    powerpoint = Path(r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE")
    versions = {}
    for distribution in ("python-pptx", "PyMuPDF", "Pillow", "fonttools", "PyYAML", "lxml"):
        try:
            versions[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            versions[distribution] = None
    return {"python": sys.version, "platform": platform.platform(),
            "libraries": {name: bool(importlib.util.find_spec(name)) for name in modules},
            "library_versions": versions,
            "commands": {name: shutil.which(name) for name in commands},
            "powerpoint_com_candidate": str(powerpoint) if powerpoint.is_file() else None,
            "fonts": font_inventory()}
