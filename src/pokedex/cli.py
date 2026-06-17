"""Command-line entry point. Phase 0: download reference data and print a sample species."""

from __future__ import annotations

import argparse

from . import cp, refdata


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

    args = parser.parse_args(argv)

    if args.command == "refdata":
        refdata.download_reference(force=args.force)
        species = refdata.load_species()
        print(f"Reference data ready: {len(species)} species, {len(refdata.load_moves())} moves, "
              f"{len(refdata.load_cpms())} CP-multiplier levels.\n")
        _print_species(args.species)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
