"""Images and PDFs: find personal data by OCR and paint over it, on this machine.

Each system has a helper in native/ that recognises text and faces and paints
boxes with what runs there: vision.js on macOS, vision.ps1 on Windows, vision.py
on Linux. All speak the protocol described in vision.js. Where the helper cannot
work, images are withheld unless DEID_GUARD_IMAGES=allow.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from .documents import DOCUMENT_KEY, replacement
from .personal import Finding, find_personal, is_name
from .profile import ADDR_COL, BIRTH_COL, ID_COL_KR, NAME_COL, name_like
from .scrub import Scrubber
from .store import Store

MEDIA_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".pdf")
NATIVE = Path(__file__).resolve().parent.parent / "native"
PDF_SCALE = 2  # pixels per point the helpers render PDF pages with
SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "application/pdf": ".pdf"}
FACE = "FACE"
_LABEL_END = re.compile(r"[\s:：*]+$")
_ID_VALUE = re.compile(r"^(?=.*\d)[A-Za-z0-9_-]{4,}$")
_BIRTH_VALUE = re.compile(r"^\d{4}[-./년]\s?\d{1,2}[-./월]\s?\d{1,2}일?$|^\d{6}$|^\d{8}$")
_EN_NAME = re.compile(r"^[A-Z][A-Za-z'-]+(?: [A-Z][A-Za-z'.-]*){1,3}$")


class MediaError(ValueError):
    pass


def is_media(path: str) -> bool:
    return str(path).lower().endswith(MEDIA_EXTENSIONS)


def is_pdf(data: bytes) -> bool:
    return b"%PDF-" in data[:1024]


def is_one_picture(data: bytes) -> bool:
    """False for formats that can hold more than the page the helper looked at: GIF, WebP, TIFF, HEIC, PDF."""
    return data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))


def allowed_unchecked() -> bool:
    return os.environ.get("DEID_GUARD_IMAGES", "").lower() == "allow"


def _command() -> List[str]:
    """What runs this system's helper."""
    if sys.platform == "darwin":
        return ["osascript", "-l", "JavaScript", str(NATIVE / "vision.js")]
    if sys.platform == "win32":
        # Windows PowerShell, not pwsh: only it can call the WinRT recogniser.
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", str(NATIVE / "vision.ps1")]
    # OpenCV usually belongs to the system's own Python, which need not be the one running this.
    python = sys.executable if importlib.util.find_spec("cv2") else "/usr/bin/python3"
    return [python, "-I", str(NATIVE / "vision.py")]


def available() -> bool:
    """Whether the helper can be started; it says itself when a program it needs is missing."""
    return shutil.which(_command()[0]) is not None


def _helper(*args: str) -> Dict:
    try:
        ran = subprocess.run([*_command(), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=580)
    except FileNotFoundError as e:
        raise MediaError(f"this system has no local text recognition deid-guard can use ({e.filename} is missing), so images "
                         "and PDFs cannot be checked. The user can set DEID_GUARD_IMAGES=allow to send them unchecked")
    try:
        out = json.loads(ran.stdout.decode("utf-8"))
    except ValueError:
        raise MediaError("text recognition failed: " + ran.stderr.decode("utf-8", "replace").strip()[:200])
    if out.get("error"):
        raise MediaError(out["error"])
    return out


def pdf_text(path: Path) -> str:
    return _helper("text", str(path))["text"]


# --- what to mask ------------------------------------------------------------


def _lines(words: List[Dict]) -> List[List[Dict]]:
    by_line: Dict[int, List[Dict]] = {}
    for w in words:
        by_line.setdefault(w["line"], []).append(w)
    return [by_line[k] for k in sorted(by_line)]


def _union(boxes: List[List[float]]) -> List[float]:
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    return [x0, y0, x1 - x0, y1 - y0]


def _label_kind(text: str) -> Optional[str]:
    label = re.sub(r"[\s_]+", "_", _LABEL_END.sub("", text).strip().lower())
    if NAME_COL.search(label) or label in ("환자", "보호자", "담당자", "patient", "담당의", "주치의"):
        return "name"
    if BIRTH_COL.search(label):
        return "birthdate"
    if ADDR_COL.search(label):
        return "address"
    if ID_COL_KR.search(label) or label in ("mrn", "patient_id", "patient_no", "member_id", "employee_id"):
        return "identifier"
    return None


def _fits(kind: str, value: str) -> bool:
    if kind == "name":
        return (name_like(value) and is_name(value)) or bool(_EN_NAME.match(value))
    if kind == "birthdate":
        return bool(_BIRTH_VALUE.match(value))
    if kind == "identifier":
        return bool(_ID_VALUE.match(value))
    return len(value) >= 6  # an address, whatever it looks like


def _labelled_cells(lines: List[List[Dict]]) -> List[Tuple[int, Finding]]:
    """Values that sit right of, or below, a label in a form or table.

    OCR returns each cell as its own line, so the text rules, which need the
    label and the value in one line, cannot see these.
    """
    cells = [(i, " ".join(w["text"] for w in line), _union([w["box"] for w in line])) for i, line in enumerate(lines)]
    labels = [(kind, box) for _, text, box in cells if len(text) <= 20 for kind in [_label_kind(text)] if kind]
    out = []
    for i, text, (x, y, w, h) in cells:
        value = text.strip()
        middle = y + h / 2
        # The nearest cell to the left is this value's label; in a table's header row it is another header.
        left = [b for j, _, b in cells if j != i and b[1] <= middle <= b[1] + b[3] and b[0] < x]
        nearest = max(left, key=lambda b: b[0]) if left else None
        for kind, (lx, ly, lw, lh) in labels:
            if (x, y) == (lx, ly) or not _fits(kind, value):
                continue
            beside = nearest == [lx, ly, lw, lh]
            below = y < ly and min(x + w, lx + lw) - max(x, lx) > 0
            if beside or (below and kind != "address") or (below and ly - y <= 4 * lh):
                out.append((i, Finding(kind, 0, len(text), value)))
                break
    return out


def _page_findings(store: Store, scrubber: Scrubber, page: Dict, learned: Dict[str, str]) -> List[Tuple[List[float], str]]:
    """(box, what it hides) for everything personal on one page."""
    lines = _lines(page["words"])
    texts, starts, at = [], [], 0
    for line in lines:
        text = ""
        for w in line:
            text = text.ljust(w["start"]) + w["text"]
        texts.append(text)
        starts.append(at)
        at += len(text) + 1
    whole = "\n".join(texts)

    spans: List[Tuple[int, int, str]] = []
    cells = [Finding(f.kind, starts[i] + f.start, starts[i] + f.end, f.value) for i, f in _labelled_cells(lines)]
    for f in find_personal(whole) + cells:
        if store.is_allowed(f.value):
            continue
        token = store.lookup(f.value) or replacement(store, f)
        learned[f.value] = token
        spans.append((f.start, f.end, token))
    spans += scrubber.spans(whole)

    boxes = []
    for start, end, token in sorted(spans):
        hit = [w["box"] for i, line in enumerate(lines) for w in line
               if starts[i] + w["start"] < end and starts[i] + w["start"] + len(w["text"]) > start]
        for box in hit:
            boxes.append((_pad(box, page), token))
    # The detector's box ends at the chin and brow; cover the whole head.
    boxes += [(_pad(b, page, 0.25), FACE) for b in page["faces"]]
    return boxes


def _pad(box: List[float], page: Dict, ratio: float = 0.12) -> List[float]:
    x, y, w, h = box
    pad = max(2.0, ratio * h)
    x0, y0 = max(0.0, x - pad), max(0.0, y - pad)
    return [x0, y0, min(page["width"], x + w + pad) - x0, min(page["height"], y + h + pad) - y0]


# --- files and message blocks --------------------------------------------------


def _digest(data: bytes, generation: int) -> str:
    """Identifies bytes checked against one generation of masks; a later one makes the check stale."""
    return f"{hashlib.sha256(data).hexdigest()}:{generation}"


class Masked(NamedTuple):
    copied: bool  # whether out was written; if not, the file is clean as it is
    tokens: List[str]
    generation: int  # of the masks it was checked against


def mask_file(store: Store, fid: str, source: Path, out: Path) -> Masked:
    """Write a masked copy of an image or PDF to out and say what it hides.

    A clean PNG or JPEG gets no copy. Anything else always does: OCR sees one
    drawn page, not the other frames, hidden text, comments, form values and
    metadata the file may hold.
    """
    work = Path(tempfile.mkdtemp(prefix="media-", dir=str(store.dir / "state")))
    try:
        # What is checked is this snapshot, whatever another process does to the file or the masks meanwhile.
        data = Path(source).read_bytes()
        pdf = is_pdf(data) or Path(source).suffix.lower() == ".pdf"
        snapshot = work / ("source.pdf" if pdf else "source" + Path(source).suffix)
        snapshot.write_bytes(data)
        pages = _helper("read", str(snapshot), str(work))["pages"]
        # Twice: a name with a cue on the last page is masked without one on the first.
        learned: Dict[str, str] = {}
        for page in pages:
            _page_findings(store, Scrubber(store), page, learned)
        store.add_lookups(fid, DOCUMENT_KEY, learned.items())
        store.commit()
        generation, scrubber = store.generation(), Scrubber(store)
        found = [_page_findings(store, scrubber, page, learned) for page in pages]
        copy = pdf or not is_one_picture(data) or any(found)
        tokens = [t for page in found for _, t in page]
        if copy:
            out.parent.mkdir(parents=True, exist_ok=True)
            to_pdf = out.suffix.lower() == ".pdf"
            painted = [work / f"masked-{i}.jpg" if to_pdf else out for i in range(len(pages))]
            job = work / "job.json"
            job.write_text(json.dumps({"pages": [
                {"image": p["image"], "boxes": [b for b, _ in boxes], "out": str(o)}
                for p, boxes, o in zip(pages, found, painted)]}), encoding="utf-8")
            _helper("mask", str(job))
            if to_pdf:
                write_pdf(out, [(o.read_bytes(), p["width"], p["height"]) for p, o in zip(pages, painted)])
        store.mark_clean(_digest(out.read_bytes() if copy else data, generation))
        return Masked(copy, list(dict.fromkeys(tokens)), generation)
    finally:
        shutil.rmtree(str(work), ignore_errors=True)


def write_pdf(out: Path, pages: List[Tuple[bytes, int, int]]) -> None:
    """A PDF that holds nothing but one JPEG per page, given as (bytes, width, height) in pixels."""
    kids = " ".join(f"{3 + 3 * i} 0 R" for i in range(len(pages)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode()]
    for i, (jpeg, width, height) in enumerate(pages):
        w, h, first = width / PDF_SCALE, height / PDF_SCALE, 3 + 3 * i
        draw = f"q {w} 0 0 {h} 0 0 cm /Im Do Q".encode()
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents {first + 1} 0 R "
            f"/Resources << /XObject << /Im {first + 2} 0 R >> >> >>".encode(),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw),
            f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpeg)} >>\nstream\n".encode() + jpeg + b"\nendstream",
        ]
    data, offsets = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out.write_bytes(data + b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                    % (len(objects) + 1, table, len(objects) + 1, len(data)))


def copy_path(root: Path, rel: str) -> Path:
    base = Path(root) / ".deid" / "out" / rel
    return base if base.suffix.lower() in (".png", ".pdf") else base.with_name(base.name + ".png")


def check_block(store: Store, root: Path, block: Dict) -> Dict:
    """Whether the model may see one image or document block as it is.

    A block cannot be replaced on its way to the model, only dropped, so one
    with personal data is dropped for a note that names its masked copy.
    """
    source = block.get("source") or {}
    if allowed_unchecked():
        return {"keep": True}
    if source.get("type") == "text":
        text, hits = Scrubber(store).scrub(str(source.get("data", "")))
        return {"keep": True} if not hits else {"keep": False, "note": text}
    if source.get("type") != "base64":
        return {"keep": False, "note": "[deid-guard: an image or document given by link was withheld; it cannot be checked locally]"}
    data = base64.b64decode(source.get("data", ""))
    if store.is_clean(_digest(data, store.generation())):
        return {"keep": True}
    suffix = SUFFIX.get(source.get("media_type", ""))
    if suffix is None:
        return {"keep": False, "note": "[deid-guard: an attachment of an unknown type was withheld]"}
    name = hashlib.sha256(data).hexdigest()[:16]
    temp = Path(tempfile.mkdtemp(prefix="block-", dir=str(store.dir / "state")))
    try:
        original = temp / ("in" + suffix)
        original.write_bytes(data)
        out = copy_path(root, f"media/{name}{suffix}")
        copied, tokens, _ = mask_file(store, f"#media-{name}", original, out)
    except Exception as e:
        reason = str(e) if isinstance(e, MediaError) else type(e).__name__
        return {"keep": False, "note": f"[deid-guard: an image or document was withheld: {reason}]"}
    finally:
        shutil.rmtree(str(temp), ignore_errors=True)
    if not copied:
        return {"keep": True}
    masked = f"Masked: {', '.join(tokens[:30])}" if tokens else "Nothing personal was seen on its pages"
    return {"keep": False, "note": (
        f"[deid-guard: an image or document was withheld. {masked}. "
        f"Read {out.relative_to(Path(root))} for the copy that is safe to send.]")}
