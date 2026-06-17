"""Batch coordinator: turn a folder of screenshots into keeper records.

Each Pokémon is captured as a burst of detail shots followed by its appraisal shot, so we
OCR + classify every image once, group each run of shots up to and including an appraisal,
then resolve the group (bars + caught sentence from the appraisal; CP fallback + moves from
the detail shots). Groups without exactly one appraisal go to a review list.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import collection, db, ocr, screenshot

_IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
_CP_ANY = re.compile(r"CP\s*([0-9]{2,5})", re.IGNORECASE)


def _read(path: Path) -> dict:
    frags = ocr.texts(path)
    kind = ocr.classify(frags)
    appraisal = ocr.parse_appraisal(frags) if kind == "appraisal" else {}
    cp = appraisal.get("cp")
    if cp is None and (m := _CP_ANY.search(" ".join(frags))):
        cp = int(m.group(1))
    return {"path": path, "kind": kind, "frags": frags, "appraisal": appraisal, "cp": cp}


def _group(reads: list[dict]) -> list[list[dict]]:
    """Group each run of shots terminated by an appraisal (capture order: details, then appraisal)."""
    groups, buf = [], []
    for r in reads:
        buf.append(r)
        if r["kind"] == "appraisal":
            groups.append(buf)
            buf = []
    if buf:
        groups.append(buf)  # trailing detail shots with no appraisal -> flagged downstream
    return groups


def _resolve_group(group: list[dict]) -> dict:
    appr = next(r for r in group if r["kind"] == "appraisal")
    fields = dict(appr["appraisal"])
    fields["approx_ivs"] = screenshot.read_iv_bars(appr["path"])

    species_id = collection.normalize_species_id(fields["name"]) if fields.get("name") else None
    for r in group:
        if r is appr:
            continue
        detail = ocr.parse_detail(r["frags"], species_id)
        if not fields.get("cp"):
            fields["cp"] = detail.get("cp")
        if detail.get("fast_move"):
            fields["fast_move"] = detail["fast_move"]
        if detail.get("charged_moves"):
            fields["charged_moves"] = detail["charged_moves"]
    fields["source_images"] = [r["path"].name for r in group]
    return fields


def ingest_folder(folder: str | Path, dry_run: bool = False) -> list[dict]:
    """OCR, group, resolve, and (unless dry_run) record every Pokémon in the folder."""
    paths = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in _IMAGE_EXTS)
    groups = _group([_read(p) for p in paths])

    conn = None if dry_run else db.connect()
    results: list[dict] = []
    try:
        for group in groups:
            images = [r["path"].name for r in group]
            appraisals = [r for r in group if r["kind"] == "appraisal"]
            if len(appraisals) != 1:
                results.append({"images": images, "status": "review",
                                "reason": f"{len(appraisals)} appraisal shots (need exactly 1)"})
                continue
            try:
                fields = _resolve_group(group)
            except KeyError as e:
                results.append({"images": images, "status": "review", "reason": f"unmapped species {e}"})
                continue
            missing = [k for k in ("name", "cp", "hp") if not fields.get(k)]
            if missing:
                results.append({"images": images, "status": "review", "reason": f"missing {missing}"})
                continue
            keeper = collection.resolve_keeper(fields)
            if dry_run:
                results.append({"images": images, "status": "dry", "keeper": keeper})
            else:
                results.append({"images": images, "keeper": keeper, **db.record_keeper(keeper, conn)})
    finally:
        if conn:
            conn.close()
    return results
