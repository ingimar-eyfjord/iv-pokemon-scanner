"""Batch coordinator: turn a folder of screenshots into keeper records.

Each Pokémon is captured as a burst of detail shots followed by its appraisal shot, so we
OCR + classify every image once, group each run of shots up to and including an appraisal,
then resolve the group (bars + caught sentence from the appraisal; CP fallback + moves from
the detail shots). Groups without exactly one appraisal go to a review list.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import collection, db, matcher, ocr, refdata, screenshot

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


# --- two-batch dump pipeline (appraisal batch + detail batch, not interleaved) -----------

def _read_dump(path: Path) -> dict:
    """Rich read for the matcher: name/family/date/cp/hp/(ivs|moves) plus per-image metadata."""
    frags = ocr.texts(path)
    kind = "appraisal" if ocr.classify(frags) == "appraisal" else "detail"
    read: dict = {
        "path": path, "file": path.name, "frags": frags, "kind": kind,
        "species_id": None, "family_key": None, "raw_name": None,
        "caught_date": None, "caught_location": None, "cp": None, "hp": None,
        "approx_ivs": None,
    }
    if kind == "appraisal":
        a = ocr.parse_appraisal(frags)
        read.update(raw_name=a.get("name"), caught_date=a.get("caught_date"),
                    caught_location=a.get("caught_location"), cp=a.get("cp"), hp=a.get("hp"))
        if a.get("name"):
            try:
                sid = collection.normalize_species_id(a["name"])
                read["species_id"] = sid
                read["family_key"] = refdata.get_species(sid).get("family_id") or sid
            except KeyError:
                pass
        try:
            read["approx_ivs"] = screenshot.read_iv_bars(path)
        except Exception:
            read["approx_ivs"] = None  # bars unreadable; harmless if CP+HP solve is unique
    else:
        d = ocr.parse_detail(frags)
        read.update(raw_name=d.get("name"), species_id=d.get("species_id"),
                    family_key=d.get("family_key"), caught_date=d.get("caught_date"),
                    cp=d.get("cp"), hp=d.get("hp"))
    return read


def _record_dump(appraisal: dict, detail: dict | None, cp, hp, conflict, conn, dry_run: bool) -> dict:
    """Build one keeper from an appraisal (+ optional matched detail) and record it."""
    fields = {
        "name": appraisal.get("raw_name"),
        "cp": cp,
        "hp": hp,
        "approx_ivs": appraisal.get("approx_ivs"),
        "caught_date": appraisal.get("caught_date"),
        "caught_location": appraisal.get("caught_location"),
    }
    images = [appraisal["file"]]
    flags = []
    if detail is not None:
        images.append(detail["file"])
        det = ocr.parse_detail(detail["frags"], appraisal.get("species_id"))
        if det.get("fast_move"):
            fields["fast_move"] = det["fast_move"]
        if det.get("charged_moves"):
            fields["charged_moves"] = det["charged_moves"]
    else:
        flags.append("no detail matched — needs moveset")
    if conflict:
        flags.append(f"{conflict}: appraisal says {appraisal.get('raw_name')}, "
                     f"detail says {detail.get('raw_name') if detail else '?'}")
    fields["source_images"] = images

    bucket = "needs_moveset" if detail is None else "matched"
    missing = [k for k in ("name", "cp", "hp") if not fields.get(k)]
    if missing:
        return {"status": "review", "bucket": "review", "images": images,
                "reason": f"missing {missing}"}
    try:
        keeper = collection.resolve_keeper(fields)
    except (KeyError, ValueError, IndexError) as e:
        return {"status": "review", "bucket": "review", "images": images,
                "reason": f"could not resolve ({e})"}

    if appraisal.get("approx_ivs") is None and keeper.iv_alternatives > 0:
        flags.append("IV bars unreadable and CP+HP allow multiple IVs — verify")

    if dry_run:
        return {"status": "dry", "bucket": bucket, "images": images, "keeper": keeper, "flags": flags}
    rec = db.record_keeper(keeper, conn)
    return {"status": rec["status"], "bucket": bucket, "images": images, "keeper": keeper,
            "flags": flags + rec["flags"]}


def ingest_dump(folder: str | Path, dry_run: bool = False) -> list[dict]:
    """Match a two-batch dump (appraisals then details) and record the keepers."""
    paths = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in _IMAGE_EXTS)
    reads = [_read_dump(p) for p in paths]
    for kind in ("appraisal", "detail"):
        for i, r in enumerate(r for r in reads if r["kind"] == kind):
            r["order"] = i

    mr = matcher.match_batches(reads)
    results: list[dict] = []
    conn = None if dry_run else db.connect()
    try:
        for e in mr.matched:
            results.append(_record_dump(e["appraisal"], e["detail"], e["cp"], e["hp"],
                                        e.get("conflict"), conn, dry_run))
        for a in mr.needs_moveset:
            results.append(_record_dump(a, None, a.get("cp"), a.get("hp"), None, conn, dry_run))
        for d in mr.orphan_details:
            who = d.get("raw_name") or d.get("family_key") or "?"
            results.append({"status": "orphan", "bucket": "orphan", "images": [d["file"]],
                            "reason": f"no appraisal matched ({who}, {d.get('caught_date') or 'no date'})"})
        for a in mr.needs_appraisal_ocr:
            results.append({"status": "review", "bucket": "review", "images": [a["file"]],
                            "reason": "could not identify species"})
        for c in mr.conflicts:
            # name mismatches are already shown inline as a flag on the matched keeper line.
            if c["reason"] != "duplicate detail":
                continue
            appr = c.get("appraisal")
            imgs = [x["file"] for x in c.get("details", [])] + ([appr["file"]] if appr else [])
            results.append({"status": "conflict", "bucket": "conflict", "images": imgs,
                            "reason": f"duplicate detail for {appr.get('raw_name') if appr else '?'}"})
    finally:
        if conn:
            conn.close()
    return results
