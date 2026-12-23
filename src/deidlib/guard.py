"""Decide what reading a data file returns: its profile card or its copy."""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from .apply import apply_decisions, load_state, save_state
from .documents import document_text, is_document, learn, write_copy
from .media import allowed_unchecked, copy_path, is_media, mask_file, pdf_text
from .profile import file_id, fingerprint, profile_file, register_json_leaves, rel_path
from .store import Store
from .tables import NotTabular


def card_path(root: Path, rel: str) -> Path:
    return Path(root) / ".deid" / "cards" / (rel + ".md")


def guard_document(store: Store, root: Path, path: Path) -> Dict:
    """Learn a document's personal data. A .docx is read through its de-identified text."""
    root, path = Path(root), Path(path)
    rel, fid = rel_path(root, path), file_id(root, path)
    state = load_state(root, fid)
    current = fingerprint(path)
    is_docx = path.suffix.lower() == ".docx"
    changed = not state or state["fingerprint"] != current
    if changed or is_docx:
        # The copy is written on every read: values learned since then are masked in it too.
        text = document_text(path)
        if changed:
            learn(store, fid, text)
        read = write_copy(store, root, rel, text) if is_docx else path
        store.commit()
        save_state(root, fid, {"file": rel, "fingerprint": current, "document": True,
                               "outputs": [str(read.relative_to(root))] if is_docx else []})
    else:
        read = path
    return {"status": "document", "file": rel, "read_path": str(read)}


def guard_media(store: Store, root: Path, path: Path) -> Dict:
    """An image or PDF, or its masked copy when it shows personal data."""
    root, path = Path(root), Path(path)
    rel, fid = rel_path(root, path), file_id(root, path)
    if allowed_unchecked():
        return {"status": "unchecked", "file": rel, "read_path": str(path)}
    state = load_state(root, fid)
    current = fingerprint(path)
    if state and state["fingerprint"] == current and state.get("known") == store.generation() \
            and Path(state.get("read_path", "")).exists():
        return {"status": "media", "file": rel, "read_path": state["read_path"]}
    out = copy_path(root, rel)
    masked = mask_file(store, fid, path, out)
    read = out if masked.copied else path
    save_state(root, fid, {"file": rel, "fingerprint": current, "media": True, "known": masked.generation,
                           "read_path": str(read), "outputs": [str(read.relative_to(root))] if read == out else []})
    return {"status": "media", "file": rel, "read_path": str(read)}


def learn_pdf(store: Store, root: Path, path: Path) -> None:
    """Learn from a PDF's text layer, for commands that print it. Masking its pages waits for a Read."""
    root, path = Path(root), Path(path)
    fid = file_id(root, path) + "-text"
    state, current = load_state(root, fid), fingerprint(path)
    if not state or state["fingerprint"] != current:
        learn(store, fid, pdf_text(path))
        save_state(root, fid, {"file": rel_path(root, path), "fingerprint": current, "not_data": True})


def guard(store: Store, root: Path, path: Path) -> Dict:
    root, path = Path(root), Path(path)
    if is_media(path.name):
        return guard_media(store, root, path)
    if is_document(path.name):
        return guard_document(store, root, path)
    rel, fid = rel_path(root, path), file_id(root, path)
    state = load_state(root, fid)
    current = fingerprint(path)

    if state and state.get("not_data") and state["fingerprint"] == current:
        return {"status": "not_data", "file": rel, "read_path": str(path)}

    if state and state.get("decisions") is not None:
        if state["fingerprint"] != current or not Path(state["read_path"]).exists():
            state = apply_decisions(store, root, path, state["decisions"])
        return {"status": "decided", "file": rel, "read_path": state["read_path"]}

    card = card_path(root, rel)
    if not state or state["fingerprint"] != current or not card.exists():
        try:
            result = profile_file(store, root, path)
        except NotTabular:
            register_json_leaves(store, fid, path)
            save_state(root, fid, {"file": rel, "fingerprint": current, "not_data": True})
            return {"status": "not_data", "file": rel, "read_path": str(path)}
        card.parent.mkdir(parents=True, exist_ok=True)
        card.write_text(result["card"], encoding="utf-8")
        save_state(root, fid, {"file": rel, "fingerprint": current, "decisions": None})
    return {"status": "pending", "file": rel, "read_path": str(card)}
