"""Text documents: learn the personal data in them, so the scrubber masks it everywhere.

A plain-text file is read as it is and scrubbed on its way to the model. A
.docx is not text, so reading one returns its de-identified text instead.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Dict
from xml.etree import ElementTree as ET

from .generalize import REDACTED, generalize
from .personal import Finding, find_personal
from .scrub import Scrubber
from .store import Store, entity_name
from .tables import _decode

TEXT_EXTENSIONS = (".txt", ".md", ".markdown", ".docx")
# The masks of a document's findings, in place of a column name. No table column has it: those are JSON lists.
DOCUMENT_KEY = "#document"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DOCX_PART = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")
_YEAR = re.compile(r"(?:19|20)\d{2}")


def is_document(path: str) -> bool:
    return str(path).lower().endswith(TEXT_EXTENSIONS)


def _paragraph(p) -> str:
    out = []
    for el in p.iter():
        if el.tag == _W + "t":
            out.append(el.text or "")
        elif el.tag == _W + "tab":
            out.append("\t")
        elif el.tag in (_W + "br", _W + "cr"):
            out.append("\n")
    return "".join(out)


def _blocks(node, lines) -> None:
    for el in node:
        if el.tag == _W + "p":
            lines.append(_paragraph(el))
        elif el.tag == _W + "tbl":
            for row in el.iter(_W + "tr"):
                cells = [" ".join(_paragraph(p) for p in cell.iter(_W + "p")).strip() for cell in row.findall(_W + "tc")]
                lines.append("| " + " | ".join(cells) + " |")
        else:
            _blocks(el, lines)


def docx_text(path: Path) -> str:
    lines: list = []
    with zipfile.ZipFile(path) as z:
        # document.xml first, then headers, notes and comments.
        parts = sorted((n for n in z.namelist() if _DOCX_PART.match(n)), key=lambda n: (n != "word/document.xml", n))
        if not parts:
            raise ValueError("not a Word document")
        for name in parts:
            _blocks(ET.fromstring(z.read(name)), lines)
    return "\n".join(lines)


def document_text(path: Path) -> str:
    path = Path(path)
    return docx_text(path) if path.suffix.lower() == ".docx" else _decode(path.read_bytes())


def replacement(store: Store, f: Finding) -> str:
    if f.kind == "name":
        return store.pseudonym("NAME", f.value, raw=f.value)
    if f.kind == "identifier":
        return store.pseudonym(entity_name("ID"), f.value, raw=f.value)
    if f.kind == "birthdate":
        year = _YEAR.search(f.value)
        return year.group(0) if year else REDACTED
    return generalize(f.kind, f.value)


def learn(store: Store, fid: str, text: str) -> int:
    """Mask the personal data found in a text wherever it appears from now on."""
    pairs: Dict[str, str] = {}
    for f in find_personal(text):
        if f.value not in pairs and not store.is_allowed(f.value):
            pairs[f.value] = store.lookup(f.value) or replacement(store, f)
    store.add_lookups(fid, DOCUMENT_KEY, pairs.items())
    store.commit()
    return len(pairs)


def write_copy(store: Store, root: Path, rel: str, text: str) -> Path:
    out = Path(root) / ".deid" / "out" / (rel + ".md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(Scrubber(store).scrub(text)[0], encoding="utf-8")
    return out
