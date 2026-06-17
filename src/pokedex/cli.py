"""Command-line entry point. Phase 0: download reference data and print a sample species."""

from __future__ import annotations

import argparse

from . import collection, cp, refdata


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
    return 0


def _print_collection() -> None:
    keepers = collection.load_keepers()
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
