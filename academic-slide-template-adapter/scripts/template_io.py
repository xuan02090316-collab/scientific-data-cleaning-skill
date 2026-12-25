"""Open PPTX and true POTX templates without mutating the supplied source file."""
from __future__ import annotations

from pathlib import Path
import tempfile
import zipfile
from typing import Any

from pptx import Presentation

POTX_MAIN = b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
PPTX_MAIN = b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def open_template(path: Path) -> tuple[Any, tempfile.TemporaryDirectory | None]:
    """Return (Presentation, temporary_directory_owner).

    python-pptx 1.x rejects the POTX main-document content type. For POTX only,
    copy every ZIP member to a temporary package and change that single content
    type to its PPTX equivalent. The caller keeps the second return value alive
    until all lazy package reads and saves are complete.
    """
    path = path.resolve()
    if path.suffix.lower() != ".potx":
        return Presentation(str(path)), None
    temporary = tempfile.TemporaryDirectory(prefix="skill-potx-")
    normalized = Path(temporary.name) / "normalized.pptx"
    try:
        with zipfile.ZipFile(path, "r") as source, zipfile.ZipFile(normalized, "w") as target:
            names = source.namelist()
            if "[Content_Types].xml" not in names:
                raise ValueError("POTX package lacks [Content_Types].xml.")
            replacements = 0
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "[Content_Types].xml":
                    replacements = data.count(POTX_MAIN)
                    data = data.replace(POTX_MAIN, PPTX_MAIN)
                target.writestr(info, data)
        if replacements != 1:
            raise ValueError(f"Expected one POTX main content type, found {replacements}.")
        return Presentation(str(normalized)), temporary
    except Exception:
        temporary.cleanup()
        raise
