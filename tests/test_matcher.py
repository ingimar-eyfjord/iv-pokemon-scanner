"""Two-batch dump matcher — pure logic on fabricated reads (no OCR, no images, no DB).

Seeded with the real edge cases from the IMG_3893–IMG_3961 dump so the behaviour is pinned.
A small end-to-end check over the real screenshots is opt-in (macOS + ocrmac + files present).
"""

import sys
from pathlib import Path

import pytest

from pokedex import matcher, ocr


def _appr(**kw) -> dict:
    base = dict(kind="appraisal", file="a.png", order=0, species_id=None, family_key=None,
                raw_name=None, caught_date=None, cp=None, hp=None, approx_ivs=None)
    base.update(kw)
    return base


def _det(**kw) -> dict:
    base = dict(kind="detail", file="d.png", order=0, species_id=None, family_key=None,
                raw_name=None, caught_date=None, cp=None, hp=None)
    base.update(kw)
    return base


# --- score_pair ----------------------------------------------------------

def test_score_family_and_date():
    s = matcher.score_pair(_det(family_key="charizard", caught_date="2026-06-14"),
                           _appr(family_key="charizard", caught_date="2026-06-14"))
    assert s == pytest.approx(matcher.W_FAMILY + matcher.W_DATE)


def test_score_date_conflict_is_hard_incompatible():
    s = matcher.score_pair(_det(family_key="mewtwo", caught_date="2018-09-22"),
                           _appr(family_key="mewtwo", caught_date="2026-06-11"))
    assert s == matcher.HARD_INCOMPATIBLE


def test_score_family_conflict_is_hard_incompatible():
    s = matcher.score_pair(_det(family_key="charizard"), _appr(family_key="blastoise"))
    assert s == matcher.HARD_INCOMPATIBLE


def test_score_family_only_meets_threshold_but_hp_only_does_not():
    assert matcher.score_pair(_det(family_key="x"), _appr(family_key="x")) >= matcher.THRESHOLD
    assert matcher.score_pair(_det(hp=120), _appr(hp=120)) < matcher.THRESHOLD


# --- match_batches edge cases -------------------------------------------

def test_charizard_scrolled_detail_matches_by_name_date():
    appr = _appr(file="3906", family_key="charizard", species_id="charizard",
                 caught_date="2026-06-14", cp=2487, hp=147)
    det = _det(file="3941", family_key="charizard", caught_date="2026-06-14")  # cp/hp scrolled off
    r = matcher.match_batches([appr, det])
    assert len(r.matched) == 1 and not r.orphan_details
    assert r.matched[0]["appraisal"]["file"] == "3906"
    assert r.matched[0]["detail"]["file"] == "3941"


def test_two_mewtwo_disambiguate_by_date():
    a1 = _appr(file="3909", family_key="mewtwo", caught_date="2018-09-22", order=0, hp=131)
    a2 = _appr(file="3914", family_key="mewtwo", caught_date="2026-06-11", order=1, hp=136)
    d1 = _det(file="3944", family_key="mewtwo", caught_date="2018-09-22", order=0)
    d2 = _det(file="3949", family_key="mewtwo", caught_date="2026-06-11", order=1)
    r = matcher.match_batches([a1, a2, d1, d2])
    pairs = {m["appraisal"]["file"]: m["detail"]["file"] for m in r.matched}
    assert pairs == {"3909": "3944", "3914": "3949"}


def test_exeggutor_duplicate_detail():
    appr = _appr(file="3902", family_key="FAMILY_EXEGGCUTE", species_id="exeggutor", cp=2496, hp=166)
    d1 = _det(file="3935", family_key="FAMILY_EXEGGCUTE", cp=2496, hp=166, order=0)
    d2 = _det(file="3937", family_key="FAMILY_EXEGGCUTE", cp=2496, hp=166, order=1)
    r = matcher.match_batches([appr, d1, d2])
    assert len(r.matched) == 1
    dups = [c for c in r.conflicts if c["reason"] == "duplicate detail"]
    assert len(dups) == 1
    assert dups[0]["appraisal"]["file"] == "3902"


def test_blissey_chansey_name_conflict_still_matches():
    appr = _appr(file="3920", family_key="FAMILY_CHANSEY", species_id="blissey",
                 caught_date="2018-07-08", hp=359)
    det = _det(file="3955", family_key="FAMILY_CHANSEY", species_id="chansey",
               caught_date="2018-07-08", hp=359)
    r = matcher.match_batches([appr, det])
    assert len(r.matched) == 1
    assert r.matched[0].get("conflict") == "name mismatch"
    assert any(c["reason"] == "name mismatch" for c in r.conflicts)


def test_cf2566_cross_fill_cp():
    appr = _appr(file="3899", family_key="hydreigon", species_id="hydreigon",
                 caught_date="2026-05-17", cp=None, hp=148)  # CP failed OCR
    det = _det(file="3932", family_key="hydreigon", caught_date="2026-05-17", cp=2566, hp=148)
    r = matcher.match_batches([appr, det])
    assert len(r.matched) == 1
    assert r.matched[0]["cp"] == 2566


def test_appraisal_without_detail_needs_moveset():
    appr = _appr(file="3922", family_key="lugia", species_id="lugia", caught_date="2026-06-13")
    r = matcher.match_batches([appr])
    assert [a["file"] for a in r.needs_moveset] == ["3922"]
    assert not r.matched


def test_detail_without_appraisal_is_orphan():
    det = _det(file="3947", family_key="mewtwo")  # no date, no appraisal to match
    r = matcher.match_batches([det])
    assert [d["file"] for d in r.orphan_details] == ["3947"]


def test_unidentifiable_appraisal_needs_ocr():
    appr = _appr(file="3912", family_key=None, caught_date=None)  # no species read
    r = matcher.match_batches([appr])
    assert [a["file"] for a in r.needs_appraisal_ocr] == ["3912"]


# --- pure parser helpers (no refdata) -----------------------------------

def test_read_cp_recovers_cf_confusion():
    assert ocr._read_cp("CF2566") == 2566
    assert ocr._read_cp("CP2731") == 2731
    assert ocr._read_cp("Cp24/15") == 24
    assert ocr._read_cp("STARDUST 12,276") is None


def test_detail_date_full_and_split():
    assert ocr._detail_date(["Fire Spin", "6/14/2026", "SWAP"]) == "2026-06-14"
    assert ocr._detail_date(["16.531", "2018", "10/21", "Metagross"]) == "2018-10-21"
    assert ocr._detail_date(["79", "160", "13"]) is None


def test_parse_max_moves_levels_and_locked():
    frags = ["Max Moves", "LEVEL 2", "Max Knuckle", "LEVEL 1", "Max Guard", "LOCKED", "Max Spirit"]
    assert ocr.parse_max_moves(frags) == [
        {"name": "Max Knuckle", "level": 2},
        {"name": "Max Guard", "level": 1},
        {"name": "Max Spirit", "level": 0},
    ]
    assert ocr.parse_max_moves(["Counter", "Close Combat"]) == []  # no Max Moves section


# --- name extraction (needs reference data) -----------------------------

def _refdata_ready() -> bool:
    try:
        from pokedex.refdata import load_species
        return bool(load_species())
    except Exception:
        return False


@pytest.mark.skipif(not _refdata_ready(), reason="reference data unavailable")
def test_match_species_bare_candy_and_standalone():
    assert ocr._match_species(["Metagross", "STARDUST"])[0] == "metagross"
    # candy of a mon with a family → family only, no species claim
    assert ocr._match_species(["BELDUM CANDY"]) == (None, "FAMILY_BELDUM", None)
    # standalone legendary (no family) → candy name is the species, family_key falls back to id
    assert ocr._match_species(["MEWTWO CANDY"]) == ("mewtwo", "mewtwo", "Mewtwo")


# --- opt-in end-to-end over the real dump --------------------------------

_DUMP = Path(__file__).resolve().parents[1] / "data" / "raw" / "details"


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision OCR is macOS-only")
def test_ingest_dump_real_data():
    if not (_DUMP / "IMG_3893.PNG").exists():
        pytest.skip("personal screenshots not present")
    pytest.importorskip("ocrmac")
    from pokedex import coordinator

    results = coordinator.ingest_dump(_DUMP, dry_run=True)
    keepers = {r["keeper"].name: r for r in results if r.get("keeper")}
    # Charizard's detail is scrolled (no CP/HP) yet matches by name+date.
    assert "Charizard" in keepers
    assert len(keepers["Charizard"]["images"]) == 2
    # Two Mewtwos kept (disambiguated by date), each with a moveset attached.
    assert sum(1 for r in results if r.get("keeper") and r["keeper"].name == "Mewtwo") == 2
    # The Exeggutor double-shot is flagged, and the garbage-CP Annihilape goes to review.
    assert any(r["status"] == "conflict" and "Exeggutor" in r["reason"] for r in results)
    assert any(r["status"] == "review" and any("IMG_3907" in i for i in r["images"]) for r in results)
