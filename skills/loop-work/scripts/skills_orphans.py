"""Text check of rendered resumes: list PDFs whose skills section ends with a line of 1-2 words (an orphan).
The golden layout gate can pass these; run it on every golden snapshot before reporting a pass.
Usage: env -u PYTHONPATH .venv-career/bin/python skills_orphans.py <dir of pdfs>"""

import pathlib
import sys

import fitz  # pymupdf, in the career venv

for pdf in sorted(pathlib.Path(sys.argv[1]).glob("*.pdf")):
    lines = [ln.strip() for ln in fitz.open(pdf)[0].get_text().splitlines() if ln.strip()]
    start = next(i for i, ln in enumerate(lines) if ln.upper().startswith("TECHNICAL SKILLS"))
    end = next(i for i, ln in enumerate(lines) if i > start and ln.upper().startswith("WORK EXPERIENCE"))
    orphans = [ln for ln in lines[start + 1 : end] if ":" not in ln and len(ln.split()) <= 2]
    print(("ORPHAN " + repr(orphans) if orphans else "ok    ") + "  " + pdf.name[:70])
