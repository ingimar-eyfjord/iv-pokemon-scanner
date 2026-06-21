"""Batch coordinator: turn a folder of screenshots into keeper records.

Each Pokémon is captured as a burst of detail shots followed by its appraisal shot, so we
OCR + classify every image once, group each run of shots up to and including an appraisal,
then resolve the group (bars + caught sentence from the appraisal; CP fallback + moves from
the detail shots). Groups without exactly one appraisal go to a review list.
"""

from __future__ import annotations

import re
from pathlib import Path

import contextlib
import sys
import tempfile

from . import collection, db, grid_census, matcher, ocr, reconcile, refdata, roster, screenshot, video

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
        for key in ("dynamax", "gigantamax", "max_moves"):
            if det.get(key):
                fields[key] = det[key]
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
    return _match_and_record(reads, dry_run)


# --- video pipeline (screen recording -> scenes -> the same matcher/recorder) ------------

def _dominant_kind(kinds: list[str]) -> str | None:
    """The most common non-'unknown' classification among a scene's keyframes (None if all unknown)."""
    real = [k for k in kinds if k != "unknown"]
    if not real:
        return None
    return max(set(real), key=real.count)


def _best_bar_read(keyframes: list[Path]) -> tuple[int, int, int] | None:
    """IV bars from the most-settled appraisal frame: the bars animate UP, so the true reading is
    the one with the largest total (a half-animated frame reads lower)."""
    best, best_sum = None, -1
    for p in keyframes:
        try:
            r = screenshot.read_iv_bars(p)
        except Exception:
            continue
        if sum(r) >= best_sum:
            best, best_sum = r, sum(r)
    return best


def _scene_read(frames: list[Path], kf_indices: list[int]) -> dict | None:
    """OCR a scene's settled keyframes, classify, and merge into one read dict (or None/roster)."""
    keyframes = [frames[i] for i in kf_indices]
    per = [(p, ocr.texts(p)) for p in keyframes]
    kind = _dominant_kind([ocr.classify(f) for _, f in per])
    if kind is None:
        return None
    if kind == "roster":
        return {"kind": "roster", "file": keyframes[-1].name}

    union: list[str] = []
    for _, f in per:
        union.extend(f)
    read: dict = {
        "path": keyframes[-1], "file": keyframes[-1].name, "frags": union, "kind": kind,
        "species_id": None, "family_key": None, "raw_name": None,
        "caught_date": None, "caught_location": None, "cp": None, "hp": None, "approx_ivs": None,
    }
    if kind == "appraisal":
        a = ocr.parse_appraisal(union)
        # A settled appraisal always shows the "caught on DATE" sentence (name + date read as one
        # unit). No date ⇒ this is a mid-swipe transition frame, not a real appraisal — drop it.
        if not a.get("caught_date"):
            return None
        read.update(raw_name=a.get("name"), caught_date=a.get("caught_date"),
                    caught_location=a.get("caught_location"), cp=a.get("cp"), hp=a.get("hp"))
        if a.get("name"):
            try:
                sid = collection.normalize_species_id(a["name"])
                read["species_id"] = sid
                read["family_key"] = refdata.get_species(sid).get("family_id") or sid
            except KeyError:
                pass
        read["approx_ivs"] = _best_bar_read(keyframes)  # stabilized past the star animation
    else:  # detail — union top (CP/HP) + bottom (moveset) frames so a scrolled page is whole
        d = ocr.parse_detail(union)
        read.update(raw_name=d.get("name"), species_id=d.get("species_id"),
                    family_key=d.get("family_key"), caught_date=d.get("caught_date"),
                    cp=d.get("cp"), hp=d.get("hp"))
    return read


def _same_mon(group: dict, d: dict) -> bool:
    """Whether detail read `d` continues the same Pokémon as the open detail `group`.

    A scrolled detail page shows its CP at the top and its caught date at the bottom, with
    blank middle frames — so within one mon these fields appear in different frames but never
    *conflict*. A different mon (the next swipe lands back at the top) reintroduces a CP/date/
    family that disagrees.
    """
    for key in ("caught_date", "cp", "family_key"):
        if group.get(key) and d.get(key) and group[key] != d[key]:
            return False
    return True


def _merge_detail_runs(reads: list[dict]) -> list[dict]:
    """Collapse consecutive detail scenes of one scrolled page into a single read.

    Video sampling fragments a scrolled detail into several scenes; this re-joins them by
    content continuity so the matcher sees one detail per mon, with all fragments unioned (top
    CP/HP + bottom moveset). Appraisal/grid reads pass through and close any open group.
    """
    merged: list[dict] = []
    cur: dict | None = None
    for r in reads:
        if r["kind"] != "detail":
            if cur is not None:
                merged.append(cur)
                cur = None
            merged.append(r)
            continue
        if cur is not None and _same_mon(cur, r):
            cur["frags"].extend(r["frags"])
            cur.setdefault("source_files", [cur["file"]]).append(r["file"])
            for key in ("cp", "hp", "caught_date", "family_key", "species_id", "raw_name"):
                if not cur.get(key) and r.get(key):
                    cur[key] = r[key]
        else:
            if cur is not None:
                merged.append(cur)
            cur = {**r, "frags": list(r["frags"]), "source_files": [r["file"]]}
    if cur is not None:
        merged.append(cur)
    return merged


def ingest_video(video_path: str | Path, dry_run: bool = False, *,
                 fps: float = 2.0, frames_out: str | Path | None = None) -> list[dict]:
    """Extract scene keyframes from a screen recording and record the keepers they contain."""
    if frames_out:
        out = Path(frames_out)
        out.mkdir(parents=True, exist_ok=True)
        ctx: object = contextlib.nullcontext(str(out))
    else:
        ctx = tempfile.TemporaryDirectory()

    with ctx as out_dir:
        frames = video.extract_frames(video_path, out_dir, fps=fps)
        if not frames:
            return []
        diffs = video.diff_series([video.frame_signature(p) for p in frames])
        runs = video.segment_runs(diffs)

        reads: list[dict] = []
        grid_runs: list[tuple[int, int]] = []
        summary: list[str] = []
        total = len(runs)
        for si, run in enumerate(runs):
            if si % 20 == 0 or si == total - 1:
                print(f"[video] OCR scene {si + 1}/{total}…", file=sys.stderr, flush=True)
            kf = video.pick_settled_indices(run, diffs)
            if not kf:
                continue
            read = _scene_read(frames, kf)
            kf_names = [frames[i].name for i in kf]
            if read is None:
                summary.append(f"scene {si:>3}  unknown    kf={kf_names}")
                continue
            if read["kind"] == "roster":
                grid_runs.append(run)
                summary.append(f"scene {si:>3}  grid       kf={kf_names}")
                continue
            summary.append(f"scene {si:>3}  {read['kind']:<9}  {read.get('raw_name') or '?':<14} "
                           f"cp={read.get('cp')} caught={read.get('caught_date')} kf={kf_names}")
            reads.append(read)

        reads = _merge_detail_runs(reads)
        results = _match_and_record(reads, dry_run)
        results.extend(_record_grid_segments(frames, _merge_spans(grid_runs), dry_run))
        if frames_out:
            (Path(out_dir) / "scenes.txt").write_text("\n".join(summary) + "\n")
    return results


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Join contiguous/overlapping [start, end) frame spans (a fast scroll can spike mid-grid
    and split one scroll into several grid runs)."""
    merged: list[tuple[int, int]] = []
    for s in spans:
        if merged and s[0] <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]))
        else:
            merged.append(s)
    return merged


def _record_grid_segments(frames: list[Path], spans: list[tuple[int, int]],
                          dry_run: bool) -> list[dict]:
    """Build a census per grid segment and record+report it via the shared helper."""
    if not spans:
        return []
    species = refdata.load_species()
    out: list[dict] = []
    conn = db.connect()
    try:
        for start, end in spans:
            seg = frames[start:end]
            census, gaps = grid_census.build_census(seg)
            entries = [{"species_id": c.species_id,
                        "name": species.get(c.species_id, {}).get("name", c.species_id),
                        "cp": c.cp, "favorite": c.favorite, "shadow": c.shadow} for c in census]
            header = roster.read_total(seg[len(seg) // 2]) if seg else None
            res = record_and_report_census(entries, header, conn, dry_run=dry_run)
            out.append({"status": "grid", "bucket": "grid", "images": [], "census": res,
                        "gaps": gaps, "low_confidence": len(seg) < 4})
    finally:
        conn.close()
    return out


def record_and_report_census(entries: list[dict], header: int | None, conn,
                             *, dry_run: bool = False) -> dict:
    """Record a census scan (unless dry_run), diff it against the previous scan, and auto-advance
    powered-up keepers. Returns a structured report for the caller to print. `conn` is required
    (caller owns its lifecycle); dry_run still reads the prior scan for the diff."""
    prev_ids = db.recent_scan_ids(1, conn)
    prev_cells = db.scan_cells(prev_ids[0], conn) if prev_ids else None
    if not dry_run:
        db.record_roster_scan(entries, header, conn)
    rep = reconcile.reconcile(prev_cells, entries) if prev_cells is not None else None
    powerups = [] if dry_run else reconcile.keeper_sync(entries, conn)
    return {"count": len(entries), "header": header, "first_scan": prev_cells is None,
            "report": rep, "powerups": powerups}


def _match_and_record(reads: list[dict], dry_run: bool) -> list[dict]:
    """Run the matcher over appraisal/detail reads and record each keeper + leftover bucket."""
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
