"""Command-line entry point. Phase 0: download reference data and print a sample species."""

from __future__ import annotations

import argparse

from pathlib import Path

from . import collection, coordinator, cp, db, ivsolver, ocr, refdata, roster, screenshot
from .analytics import evaluate, pvp

EXPORT_PATH = "web/public/data/keepers.json"

DETAILS_DIR = "data/raw/details"
ROSTER_DIR = "data/raw/roster"


def _print_species(species_id: str) -> None:
    s = refdata.get_species(species_id)
    moves = refdata.load_moves()

    def move_name(mid: str) -> str:
        return moves.get(mid, {}).get("name", mid)

    print(f"{s['name']} (#{s['dex']}, id={s['species_id']})")
    print(f"  types:      {', '.join(s['types'])}")
    print(f"  base stats: atk {s['base_atk']}  def {s['base_def']}  hp {s['base_hp']}")
    print(f"  fast moves:    {', '.join(move_name(m) for m in s['fast_moves'])}")
    print(f"  charged moves: {', '.join(move_name(m) for m in s['charged_moves'])}")
    print(f"  max CP @ L40 (hundo): {cp.cp_for_species(species_id, 15, 15, 15, level=40)}")
    print(f"  max CP @ L50 (hundo): {cp.cp_for_species(species_id, 15, 15, 15, level=50)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pokedex", description="Personal Pokémon GO analytics")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ref = sub.add_parser("refdata", help="Download reference data and print a sample species")
    p_ref.add_argument("--force", action="store_true", help="Re-download even if cached")
    p_ref.add_argument("--species", default="azumarill", help="Species id to print (default: azumarill)")

    p_pvp = sub.add_parser("pvp", help="Print top PvP species for a league (from PvPoke rankings)")
    p_pvp.add_argument("--league", default="great", choices=sorted(refdata.LEAGUES), help="PvP league")
    p_pvp.add_argument("--top", type=int, default=15, help="How many to show (default: 15)")

    sub.add_parser("collection", help="List the keepers stored in data/processed/collection.json")
    sub.add_parser("score", help="PvP verdict for each keeper: IV rank per league + species meta")

    p_exp = sub.add_parser("export", help="Evaluate the collection and write the dashboard JSON")
    p_exp.add_argument("--out", default=EXPORT_PATH, help=f"Output path (default: {EXPORT_PATH})")

    p_ins = sub.add_parser("inspect", help="Show what the bar reader extracts from an appraisal screenshot")
    p_ins.add_argument("image", help="Path to the appraisal screenshot")
    p_ins.add_argument("--species", help="Species id, to also solve exact IVs")
    p_ins.add_argument("--cp", type=int, help="CP read from the screenshot")
    p_ins.add_argument("--hp", type=int, help="HP read from the screenshot")

    p_batch = sub.add_parser("batch", help="Ingest interleaved detail+appraisal bursts (per-mon capture)")
    p_batch.add_argument("folder", nargs="?", default=DETAILS_DIR, help=f"Folder (default: {DETAILS_DIR})")
    p_batch.add_argument("--dry-run", action="store_true", help="Resolve and report without saving")

    p_dump = sub.add_parser("dump", help="Ingest a two-batch dump: all appraisals, then all detail shots")
    p_dump.add_argument("folder", nargs="?", default=DETAILS_DIR, help=f"Folder (default: {DETAILS_DIR})")
    p_dump.add_argument("--dry-run", action="store_true", help="Match and report without saving")

    p_vid = sub.add_parser("video", help="Ingest a screen recording (appraisal/detail/grid screens)")
    p_vid.add_argument("video", help="Path to the screen-recording video")
    p_vid.add_argument("--dry-run", action="store_true", help="Match and report without saving")
    p_vid.add_argument("--fps", type=float, default=2.0, help="Frames per second to sample (default: 2)")
    p_vid.add_argument("--frames-out", help="Keep extracted frames + write a per-scene summary here")

    p_roster = sub.add_parser("roster", help="OCR box-grid screenshots into a (species, CP) census")
    p_roster.add_argument("folder", nargs="?", default=ROSTER_DIR, help=f"Folder (default: {ROSTER_DIR})")
    p_roster.add_argument("--top", type=int, default=12, help="How many most-common species to show")

    p_ing = sub.add_parser("ingest", help="OCR + bar-read an appraisal screenshot into a keeper")
    p_ing.add_argument("appraisal", help="Path to the appraisal screenshot (IV bars + caught info)")
    p_ing.add_argument("--detail", help="Optional detail screenshot, for CP fallback + moves")
    p_ing.add_argument("--cp", type=int, help="Override CP (if OCR can't read it)")
    p_ing.add_argument("--shiny", action="store_true")
    p_ing.add_argument("--shadow", action="store_true")
    p_ing.add_argument("--lucky", action="store_true")
    p_ing.add_argument("--tag", action="append", default=[], help="Add a tag (repeatable)")
    p_ing.add_argument("--dry-run", action="store_true", help="Show the record without saving")

    args = parser.parse_args(argv)

    if args.command == "refdata":
        refdata.download_reference(force=args.force)
        species = refdata.load_species()
        print(f"Reference data ready: {len(species)} species, {len(refdata.load_moves())} moves, "
              f"{len(refdata.load_cpms())} CP-multiplier levels.\n")
        _print_species(args.species)
    elif args.command == "pvp":
        _print_pvp(args.league, args.top)
    elif args.command == "collection":
        _print_collection()
    elif args.command == "score":
        _print_score()
    elif args.command == "export":
        return _export(args)
    elif args.command == "inspect":
        _inspect(args.image, args.species, args.cp, args.hp)
    elif args.command == "ingest":
        return _ingest(args)
    elif args.command == "batch":
        return _batch(args)
    elif args.command == "dump":
        return _dump(args)
    elif args.command == "video":
        return _video(args)
    elif args.command == "roster":
        return _roster(args)
    return 0


def _print_census_report(species, res, *, dry_run=False, gaps=None, source=""):
    where = f" ({source})" if source else ""
    hdr = f" (box header says {res['header']} owned)" if res["header"] else ""
    print(f"Census{where}: {res['count']} entries{hdr}.")
    if gaps:
        print(f"  ⚠ {len(gaps)} coverage gap(s) — some rows may not have been on screen.")
    if res["header"] and abs(res["count"] - res["header"]) > max(5, int(0.05 * res["header"])):
        print(f"  ⚠ census size {res['count']} differs from header {res['header']} — possible misreads.")
    if res["first_scan"]:
        print("  First scan — nothing to compare against yet.")
    else:
        rep = res["report"]
        print("  Since the last scan:")
        for sid, n in rep["new_species"]:
            print(f"    + new: {n}× {species[sid]['name']}")
        for src, dst, n in rep["evolutions"]:
            print(f"    ↗ evolved: {n}× {species[src]['name']} → {species[dst]['name']}")
        for fam, pt, nt in rep["family_deltas"]:
            print(f"    ~ {species.get(fam, {}).get('name', fam)} family: {pt} → {nt}")
        for sid, n in rep["gone_species"]:
            print(f"    - gone (transferred?): {n}× {species[sid]['name']}")
        if not any(rep.values()):
            print("    no changes detected.")
    for u in res["powerups"]:
        print(f"    ⤴ powered up: {u['name']} CP{u['from_cp']} → CP{u['to_cp']} (now L{u['level']})")
    if dry_run:
        print("  (dry run — nothing saved)")


def _roster(args) -> int:
    from pathlib import Path

    cells = roster.scan_folder(args.folder)
    if not cells:
        print(f"No grid screenshots found in {args.folder}/")
        return 0
    species = refdata.load_species()
    entries = [{"species_id": c.species_id, "name": species[c.species_id]["name"],
                "cp": c.cp, "favorite": c.favorite, "shadow": c.shadow} for c in cells]
    shots = sorted(p for p in Path(args.folder).iterdir() if p.suffix.lower() in roster._IMAGE_EXTS)
    header = roster.read_total(shots[0]) if shots else None

    conn = db.connect()
    try:
        print(f"Roster scan from {args.folder}/: {len(entries)} entries.")
        print(f"  favorited: {sum(e['favorite'] for e in entries)}  | shadow: "
              f"{sum(e['shadow'] for e in entries)}\n")
        res = coordinator.record_and_report_census(entries, header, conn)
        _print_census_report(species, res, source=args.folder)

        current = db.current_collection(conn)
        captured = {(k["species_id"], k["cp"]) for k in current}
        needs_appraisal = [e for e in entries if (e["species_id"], e["cp"]) not in captured]
        needs_moveset = [k for k in current if not k["fast_move"]]
        print(f"\nWorklist: {len(needs_appraisal)} need appraisal · "
              f"{len(needs_moveset)} captured but missing moves")
        print("Highest-CP still needing appraisal:")
        for e in sorted(needs_appraisal, key=lambda e: -e["cp"])[:8]:
            print(f"   CP{e['cp']:<5} {e['name']}")
    finally:
        conn.close()
    return 0


def _batch(args) -> int:
    results = coordinator.ingest_folder(args.folder, dry_run=args.dry_run)
    if not results:
        print(f"No screenshots found in {args.folder}/")
        return 0
    saved = sum(1 for r in results if r.get("status") in ("new", "updated"))
    review = [r for r in results if r["status"] == "review" or r.get("status") == "error"]
    for r in results:
        if r.get("keeper"):
            k = r["keeper"]
            print(f"  [{r['status']:9}] {k.name:12} {k.iv_atk}/{k.iv_def}/{k.iv_hp} ({k.iv_pct}%) "
                  f"CP{k.cp}  <- {', '.join(r['images'])}")
            for flag in r.get("flags", []):
                print(f"      ⚠ {flag}")
        else:
            print(f"  [{r['status']:9}] {', '.join(r['images'])}  — {r['reason']}")
    print(f"\n{len(results)} group(s): {saved} saved/updated, {len(review)} need review."
          + ("  (dry run — nothing saved)" if args.dry_run else ""))
    return 0


def _print_dump_results(results: list[dict], dry_run: bool, *, unit: str = "image") -> None:
    for r in results:
        if r.get("keeper"):
            k = r["keeper"]
            moves = "+moves" if k.fast_move else "(no moves)"
            print(f"  [{r['status']:9}] {k.name:14} {k.iv_atk}/{k.iv_def}/{k.iv_hp} ({k.iv_pct}%) "
                  f"CP{k.cp:<5} {moves:9} <- {', '.join(r['images'])}")
            for flag in r.get("flags", []):
                print(f"      ⚠ {flag}")
        elif r.get("bucket") != "grid":
            imgs = ", ".join(r["images"]) if r["images"] else "—"
            print(f"  [{r['status']:9}] {imgs}  — {r['reason']}")

    def n(*buckets):
        return sum(1 for r in results if r.get("bucket") in buckets)

    saved = sum(1 for r in results if r.get("status") in ("new", "updated"))
    keepers = [r for r in results if r.get("keeper")]
    no_moves = sum(1 for r in keepers if not r["keeper"].fast_move)
    images = len({img for r in results for img in r["images"]})
    grid = next((r.get("reason") for r in results if r.get("bucket") == "grid" and r.get("reason")), None)
    print(f"\n{images} {unit}(s) → {len(keepers)} keeper(s) ({no_moves} still need a moveset capture), "
          f"{n('orphan')} orphan detail(s), {n('review')} review, {n('conflict')} conflict(s)."
          + (f"  {saved} saved/updated." if not dry_run else "  (dry run — nothing saved)"))
    if grid:
        print(f"  ({grid})")


def _dump(args) -> int:
    results = coordinator.ingest_dump(args.folder, dry_run=args.dry_run)
    if not results:
        print(f"No screenshots found in {args.folder}/")
        return 0
    _print_dump_results(results, args.dry_run)
    return 0


def _video(args) -> int:
    results = coordinator.ingest_video(args.video, dry_run=args.dry_run, fps=args.fps,
                                       frames_out=args.frames_out)
    if not results:
        print(f"No usable scenes extracted from {args.video}.")
        return 0
    _print_dump_results(results, args.dry_run, unit="scene image")
    grid_results = [r for r in results if r.get("bucket") == "grid" and "census" in r]
    if grid_results:
        species = refdata.load_species()
        for r in grid_results:
            print()
            _print_census_report(species, r["census"], dry_run=args.dry_run,
                                 gaps=r.get("gaps"), source="grid scroll")
            if r.get("low_confidence"):
                print("  ⚠ short grid segment — low confidence (no voting).")
    if args.frames_out:
        print(f"\nPer-scene keyframe summary → {args.frames_out}/scenes.txt")
    return 0


def _ingest(args) -> int:
    fields = ocr.extract_appraisal(args.appraisal)
    fields["approx_ivs"] = screenshot.read_iv_bars(args.appraisal)
    fields.update(shiny=args.shiny, shadow=args.shadow, lucky=args.lucky)
    if args.tag:
        fields["tags"] = args.tag

    source = [Path(args.appraisal).name]
    if args.detail:
        species_guess = None
        if fields.get("name"):
            try:
                species_guess = collection.normalize_species_id(fields["name"], shadow=args.shadow)
            except KeyError:
                pass
        detail = ocr.extract_detail(args.detail, species_guess)
        fields.setdefault("cp", detail.get("cp"))
        if detail.get("fast_move"):
            fields["fast_move"] = detail["fast_move"]
        if detail.get("charged_moves"):
            fields["charged_moves"] = detail["charged_moves"]
        for key in ("dynamax", "gigantamax", "max_moves"):
            if detail.get(key):
                fields[key] = detail[key]
        source.append(Path(args.detail).name)
    if args.cp:
        fields["cp"] = args.cp
    fields["source_images"] = source

    missing = [k for k in ("name", "cp", "hp") if not fields.get(k)]
    if missing:
        print(f"Could not read {', '.join(missing)} from the screenshot(s). "
              f"Pass --detail and/or --cp. Got: { {k: v for k, v in fields.items() if k != 'approx_ivs'} }")
        return 1

    keeper = collection.resolve_keeper(fields)
    ivs = f"{keeper.iv_atk}/{keeper.iv_def}/{keeper.iv_hp}"
    print(f"{keeper.name}  L{keeper.level}  IVs {ivs} ({keeper.iv_pct}%)  CP {keeper.cp}")
    print(f"  bars read: {fields['approx_ivs']}  | caught {keeper.caught_date} @ {keeper.caught_location}")
    if keeper.fast_move or keeper.charged_moves:
        print(f"  moves: {keeper.fast_move} + {', '.join(keeper.charged_moves)}")
    if keeper.tags:
        print(f"  tags: {', '.join(keeper.tags)}")
    if args.dry_run:
        print("  (dry run — not saved)")
    else:
        result = db.record_keeper(keeper)
        print(f"  {result['status']} (fingerprint {result['fingerprint']})")
        for flag in result["flags"]:
            print(f"  ⚠ {flag}")
    return 0


def _export(args) -> int:
    import json
    from datetime import datetime
    from pathlib import Path

    conn = db.connect()
    keepers = db.current_collection(conn)
    evaluated = evaluate.evaluate_collection(keepers) if keepers else []
    captured = {(k["species_id"], k["cp"]): k["pokemon_id"] for k in keepers}
    species = refdata.load_species()

    keeper_by_id = {k["pokemon_id"]: k for k in keepers}
    roster = []
    scan_ids = db.recent_scan_ids(1, conn)
    if scan_ids:
        for c in db.scan_cells(scan_ids[0], conn):
            key = (c["species_id"], c["cp"])
            pid = captured.get(key)
            k = keeper_by_id.get(pid)
            sp_tags = species.get(c["species_id"], {}).get("tags", [])
            roster.append({
                "species_id": c["species_id"],
                "name": c["name"],
                "cp": c["cp"],
                "types": species.get(c["species_id"], {}).get("types", []),
                "favorite": bool(c["favorite"]),
                "shadow": bool(c["shadow"]),
                "captured": key in captured,
                "pokemon_id": pid,
                "legendary": "legendary" in sp_tags,
                "mythical": "mythical" in sp_tags,
                "dynamax": bool(k["dynamax"]) if k else False,
                "gigantamax": bool(k["gigantamax"]) if k else False,
                "shiny": bool(k["shiny"]) if k else False,
                "lucky": bool(k["lucky"]) if k else False,
                "perfect": (k["iv_atk"] + k["iv_def"] + k["iv_hp"] == 45) if k else False,
                "tags": list(k["tags"]) if k else [],
            })
    roster.sort(key=lambda r: -r["cp"])

    worklist = {
        "needs_appraisal": [r for r in roster if not r["captured"]],
        "needs_moveset": [{"name": k["name"], "pokemon_id": k["pokemon_id"]}
                          for k in keepers if not k["fast_move"]],
    }
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "count": len(evaluated),
        "owned": len(roster),
        "keepers": evaluated,
        "roster": roster,
        "worklist": worklist,
    }
    conn.close()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2))
    print(f"Exported {len(evaluated)} evaluated keepers + {len(roster)} roster entries → {out}")
    return 0


def _print_score() -> None:
    keepers = db.current_collection()
    if not keepers:
        print("No keepers yet. Ingest some screenshots first.")
        return

    def best_meta(k: dict) -> float:
        scored = k["_scored"]
        metas = [v["meta"]["score"] for v in scored.values() if v["meta"]]
        return max(metas) if metas else -1.0

    for k in keepers:
        k["_scored"] = pvp.score_keeper(k["species_id"], (k["iv_atk"], k["iv_def"], k["iv_hp"]))

    print("PvP verdict per keeper (species meta from PvPoke; your IV rank within the species):\n")
    for k in sorted(keepers, key=best_meta, reverse=True):
        ivs = f"{k['iv_atk']}/{k['iv_def']}/{k['iv_hp']}"
        print(f"{k['name']}  IVs {ivs} ({k['iv_pct']}%)")
        print(f"   {'league':7} {'species meta':18} {'your IV rank':20} build")
        for league in ("great", "ultra", "master"):
            v = k["_scored"][league]
            meta = v["meta"]
            meta_str = f"#{meta['rank']} score {meta['score']}" if meta else "—"
            iv = v["iv"]
            iv_str = f"#{iv['rank']}/{iv['of']} ({iv['pct_of_best']}%)"
            print(f"   {league:7} {meta_str:18} {iv_str:20} L{iv['level']} · CP{iv['cp']}")
        print()


def _inspect(image: str, species: str | None, cp_val: int | None, hp_val: int | None) -> None:
    info = screenshot.analyze_iv_bars(image)
    w, h = info["size"]
    print(f"Image: {image}  ({w}x{h})")
    print(f"Bars located at rows {info['centers']}  | track x=[{info['start']}..{info['full_end']}]\n")
    print(f"  {'stat':8} {'color':7} {'fill':>6}  IV")
    print(f"  {'-'*8} {'-'*7} {'-'*6}  --")
    for b in info["bars"]:
        print(f"  {b['stat']:8} {b['color']:7} {b['fraction']*100:5.0f}%  {b['iv']:>2}")
    read = tuple(b["iv"] for b in info["bars"])
    print(f"\n  bar read (Atk/Def/HP): {read[0]}/{read[1]}/{read[2]}")

    if species and cp_val and hp_val:
        cands = ivsolver.iv_candidates(species, cp_val, hp_val)
        sol = ivsolver.pick(cands, read)
        snapped = (sol.iv_atk, sol.iv_def, sol.iv_hp) != read
        print(f"\n  solved: {species} L{sol.level}  {sol.iv_atk}/{sol.iv_def}/{sol.iv_hp}  "
              f"{sol.iv_pct}%  (from {len(cands)} CP+HP candidates)")
        if snapped:
            print(f"  note: bar read {read} was snapped to the nearest CP+HP-consistent combo")
    elif species or cp_val or hp_val:
        print("\n  (pass --species, --cp and --hp together to also solve exact IVs)")


def _print_collection() -> None:
    keepers = db.current_collection()
    if not keepers:
        print("No keepers yet. Drop appraisal screenshots and ingest them first.")
        return
    print(f"Your collection — {len(keepers)} keeper(s):\n")
    print(f"  {'pokemon':22} {'lvl':>4}  {'IVs':>9} {'IV%':>4}  {'CP':>5}  tags")
    print(f"  {'-'*22} {'-'*4}  {'-'*9} {'-'*4}  {'-'*5}  {'-'*12}")
    for k in sorted(keepers, key=lambda x: x["iv_pct"], reverse=True):
        ivs = f"{k['iv_atk']}/{k['iv_def']}/{k['iv_hp']}"
        name = k["name"] + (" ✨" if k.get("shiny") else "") + (" ✦" if k.get("shadow") else "")
        print(f"  {name:22} {k['level']:>4}  {ivs:>9} {k['iv_pct']:>3}%  {k['cp']:>5}  {', '.join(k.get('tags', []))}")


def _print_pvp(league: str, n: int) -> None:
    moves = refdata.load_moves()

    def move_name(mid: str) -> str:
        return moves.get(mid, {}).get("name", mid)

    print(f"Top {n} {league.capitalize()} League Pokémon (PvPoke overall rankings):\n")
    print(f"  {'#':>2}  {'score':>5}  {'pokemon':22}  recommended moveset")
    print(f"  {'-'*2}  {'-'*5}  {'-'*22}  {'-'*30}")
    for i, e in enumerate(refdata.top_pvp(league, n), start=1):
        moveset = [move_name(m) for m in e.get("moveset", [])]
        ms = f"{moveset[0]} + {', '.join(moveset[1:])}" if moveset else ""
        print(f"  {i:>2}  {e.get('score', 0):>5}  {e['speciesName']:22}  {ms}")


if __name__ == "__main__":
    raise SystemExit(main())
