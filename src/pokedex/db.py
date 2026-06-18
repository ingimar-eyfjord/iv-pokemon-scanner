"""SQLite store for the keeper collection, keyed by the catch fingerprint.

Two tables:
  - pokemon: one row per real-world Pokémon (the invariant identity — fingerprint, IVs,
    caught date/place, gender, shiny, family).
  - snapshots: the full timeline — one row per observation (species, CP, HP, level, moves,
    tags, shadow), so power-ups and evolutions are recorded rather than overwritten.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from . import collection
from .collection import Keeper

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "pokedex.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pokemon (
    id INTEGER PRIMARY KEY,
    fingerprint TEXT UNIQUE NOT NULL,
    caught_date TEXT,
    caught_location TEXT,
    iv_atk INTEGER, iv_def INTEGER, iv_hp INTEGER,
    gender TEXT,
    shiny INTEGER DEFAULT 0,
    lucky INTEGER DEFAULT 0,
    tags TEXT,
    family_id TEXT,
    first_species_id TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    pokemon_id INTEGER NOT NULL REFERENCES pokemon(id),
    observed_at TEXT,
    species_id TEXT, name TEXT, types TEXT,
    cp INTEGER, hp INTEGER, level REAL,
    fast_move TEXT, charged_moves TEXT,
    shadow INTEGER DEFAULT 0,
    dynamax INTEGER DEFAULT 0, gigantamax INTEGER DEFAULT 0, max_moves TEXT,
    source_images TEXT
);
CREATE TABLE IF NOT EXISTS roster_scans (
    id INTEGER PRIMARY KEY, scanned_at TEXT, header_total INTEGER, cell_count INTEGER
);
CREATE TABLE IF NOT EXISTS roster_cells (
    scan_id INTEGER NOT NULL REFERENCES roster_scans(id),
    species_id TEXT, name TEXT, cp INTEGER,
    favorite INTEGER DEFAULT 0, shadow INTEGER DEFAULT 0
);
"""


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after a DB was first created (non-destructive)."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(snapshots)")}
    for col, ddl in (("dynamax", "dynamax INTEGER DEFAULT 0"),
                     ("gigantamax", "gigantamax INTEGER DEFAULT 0"),
                     ("max_moves", "max_moves TEXT")):
        if col not in have:
            conn.execute(f"ALTER TABLE snapshots ADD COLUMN {ddl}")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path) if path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _migrate(conn)
    return conn


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _insert_snapshot(conn: sqlite3.Connection, pokemon_id: int, k: Keeper) -> None:
    conn.execute(
        """INSERT INTO snapshots
           (pokemon_id, observed_at, species_id, name, types, cp, hp, level,
            fast_move, charged_moves, shadow, dynamax, gigantamax, max_moves, source_images)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (pokemon_id, _now(), k.species_id, k.name, json.dumps(k.types), k.cp, k.hp, k.level,
         k.fast_move, json.dumps(k.charged_moves), int(k.shadow), int(k.dynamax),
         int(k.gigantamax), json.dumps(k.max_moves), json.dumps(k.source_images)),
    )


def _merge_attributes(conn: sqlite3.Connection, pokemon_id: int, k: Keeper) -> None:
    """Keep manually-provided attributes when a later (e.g. batch) observation lacks them:
    shiny/lucky only ever turn on, gender/tags fill in but are never wiped."""
    row = conn.execute("SELECT shiny, lucky, gender, tags FROM pokemon WHERE id=?",
                       (pokemon_id,)).fetchone()
    tags = json.dumps(k.tags) if k.tags else row["tags"]
    conn.execute(
        "UPDATE pokemon SET shiny=?, lucky=?, gender=?, tags=? WHERE id=?",
        (int(bool(row["shiny"]) or k.shiny), int(bool(row["lucky"]) or k.lucky),
         k.gender or row["gender"], tags, pokemon_id),
    )


def record_keeper(keeper: Keeper, conn: sqlite3.Connection | None = None) -> dict:
    """Upsert by fingerprint. Returns status: new | updated | unchanged | flagged."""
    own = conn is None
    conn = conn or connect()
    try:
        fp = collection.fingerprint(keeper)
        row = conn.execute("SELECT id FROM pokemon WHERE fingerprint=?", (fp,)).fetchone()
        flags: list[str] = []

        if row is None:
            cur = conn.execute(
                """INSERT INTO pokemon
                   (fingerprint, caught_date, caught_location, iv_atk, iv_def, iv_hp,
                    gender, shiny, lucky, tags, family_id, first_species_id, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (fp, keeper.caught_date, keeper.caught_location, keeper.iv_atk, keeper.iv_def,
                 keeper.iv_hp, keeper.gender, int(keeper.shiny), int(keeper.lucky),
                 json.dumps(keeper.tags), keeper.family_id, keeper.species_id, _now()),
            )
            _insert_snapshot(conn, cur.lastrowid, keeper)
            status = "new"
            pokemon_id = cur.lastrowid
        else:
            pokemon_id = row["id"]
            latest = conn.execute(
                "SELECT * FROM snapshots WHERE pokemon_id=? ORDER BY id DESC LIMIT 1",
                (pokemon_id,),
            ).fetchone()
            if latest and keeper.species_id == latest["species_id"] and keeper.cp < latest["cp"]:
                status = "flagged"
                flags.append(
                    f"CP {keeper.cp} is below the previous {latest['cp']} for the same species — "
                    "CP never drops from a power-up, so this is likely a different individual "
                    "(event duplicate sharing the fingerprint). Not merged; needs review."
                )
            elif latest and latest["species_id"] == keeper.species_id and latest["cp"] == keeper.cp:
                _merge_attributes(conn, pokemon_id, keeper)
                status = "unchanged"
            else:
                _insert_snapshot(conn, pokemon_id, keeper)
                _merge_attributes(conn, pokemon_id, keeper)
                status = "updated"
        conn.commit()
        return {"pokemon_id": pokemon_id, "status": status, "flags": flags, "fingerprint": fp}
    finally:
        if own:
            conn.close()


def _row_to_current(r: sqlite3.Row) -> dict:
    ivs = (r["iv_atk"], r["iv_def"], r["iv_hp"])
    return {
        "pokemon_id": r["pokemon_id"],
        "species_id": r["species_id"],
        "name": r["name"],
        "family_id": r["family_id"],
        "types": json.loads(r["types"]) if r["types"] else [],
        "cp": r["cp"],
        "hp": r["hp"],
        "level": r["level"],
        "iv_atk": ivs[0], "iv_def": ivs[1], "iv_hp": ivs[2],
        "iv_pct": round(sum(ivs) / 45 * 100),
        "shadow": bool(r["shadow"]),
        "shiny": bool(r["shiny"]),
        "lucky": bool(r["lucky"]),
        "dynamax": bool(r["dynamax"]),
        "gigantamax": bool(r["gigantamax"]),
        "gender": r["gender"],
        "fast_move": r["fast_move"],
        "charged_moves": json.loads(r["charged_moves"]) if r["charged_moves"] else [],
        "max_moves": json.loads(r["max_moves"]) if r["max_moves"] else [],
        "tags": json.loads(r["tags"]) if r["tags"] else [],
        "caught_date": r["caught_date"],
        "caught_location": r["caught_location"],
    }


def current_collection(conn: sqlite3.Connection | None = None) -> list[dict]:
    """Latest snapshot per Pokémon, merged with its identity fields."""
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            """SELECT p.id AS pokemon_id, p.caught_date, p.caught_location, p.iv_atk, p.iv_def,
                      p.iv_hp, p.gender, p.shiny, p.lucky, p.tags, p.family_id,
                      s.species_id, s.name, s.types, s.cp, s.hp, s.level, s.fast_move,
                      s.charged_moves, s.shadow, s.dynamax, s.gigantamax, s.max_moves
               FROM pokemon p
               JOIN snapshots s ON s.id = (
                   SELECT id FROM snapshots WHERE pokemon_id = p.id ORDER BY id DESC LIMIT 1)
            """
        ).fetchall()
        return [_row_to_current(r) for r in rows]
    finally:
        if own:
            conn.close()


def record_roster_scan(entries: list[dict], header_total: int | None = None,
                       conn: sqlite3.Connection | None = None) -> int:
    """Store a roster scan (a timestamped census) and return its scan id."""
    own = conn is None
    conn = conn or connect()
    try:
        cur = conn.execute(
            "INSERT INTO roster_scans (scanned_at, header_total, cell_count) VALUES (?,?,?)",
            (_now(), header_total, len(entries)),
        )
        scan_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO roster_cells (scan_id, species_id, name, cp, favorite, shadow) "
            "VALUES (?,?,?,?,?,?)",
            [(scan_id, e["species_id"], e["name"], e["cp"], int(e.get("favorite", False)),
              int(e.get("shadow", False))) for e in entries],
        )
        conn.commit()
        return scan_id
    finally:
        if own:
            conn.close()


def recent_scan_ids(n: int = 2, conn: sqlite3.Connection | None = None) -> list[int]:
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT id FROM roster_scans ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [r["id"] for r in rows]
    finally:
        if own:
            conn.close()


def scan_cells(scan_id: int, conn: sqlite3.Connection | None = None) -> list[dict]:
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT species_id, name, cp, favorite, shadow FROM roster_cells WHERE scan_id=?",
            (scan_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def history(pokemon_id: int, conn: sqlite3.Connection | None = None) -> list[dict]:
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT observed_at, species_id, name, cp, hp, level FROM snapshots "
            "WHERE pokemon_id=? ORDER BY id",
            (pokemon_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()
