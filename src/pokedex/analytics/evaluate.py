"""Opinionated per-keeper evaluation: grade each role, pick what matters, and triage.

For now this is PvP-driven (raids/gyms are marked pending). Each keeper gets a per-league
grade (species meta × IV-spread quality), an overall verdict headline, a 0–100 priority so
the dashboard surfaces standouts, and action flags (power-up candidate, transfer dupe).
"""

from __future__ import annotations

from . import pvp


def _grade(meta_score: float | None, iv_pct: float) -> str:
    if meta_score is None:
        return "—"
    combined = meta_score * 0.7 + iv_pct * 0.3
    for cutoff, letter in [(88, "A"), (80, "B"), (70, "C"), (55, "D")]:
        if combined >= cutoff:
            return letter
    return "F"


def _league_eval(v: dict) -> dict:
    meta, iv = v["meta"], v["iv"]
    meta_score = meta["score"] if meta else None
    return {
        "meta_score": meta_score,
        "meta_rank": meta["rank"] if meta else None,
        "iv_rank": iv["rank"],
        "iv_of": iv["of"],
        "iv_pct": iv["pct_of_best"],
        "level": iv["level"],
        "cp": iv["cp"],
        "grade": _grade(meta_score, iv["pct_of_best"]),
    }


def _combined(le: dict) -> float:
    return (le["meta_score"] or 0) * 0.7 + le["iv_pct"] * 0.3


def evaluate_one(species_id: str, ivs: tuple[int, int, int]) -> dict:
    leagues = {lg: _league_eval(v) for lg, v in pvp.score_keeper(species_id, ivs).items()}
    best_league = max(leagues, key=lambda lg: _combined(leagues[lg]))
    best = leagues[best_league]

    hundo = sum(ivs) == 45
    priority = round(min(100, _combined(best) + (8 if hundo else 0)))

    score = best["meta_score"]
    if score is None or score < 70:
        verdict = "Niche / collection"
    elif score >= 85 and best["iv_pct"] >= 97:
        verdict = f"⭐ Excellent {best_league.title()} League pick"
    elif score >= 80:
        verdict = f"Solid {best_league.title()} League option"
    else:
        verdict = f"Usable in {best_league.title()} League"

    return {
        "leagues": leagues,
        "best_league": best_league,
        "priority": priority,
        "verdict": verdict,
        "raids": None,  # pending
        "gyms": None,   # pending
        "flags": [],    # filled in by evaluate_collection (needs cross-keeper context)
    }


def evaluate_collection(keepers: list[dict]) -> list[dict]:
    """Evaluate every keeper and add cross-keeper flags (power-up, duplicate-transfer)."""
    out = []
    for k in keepers:
        ev = evaluate_one(k["species_id"], (k["iv_atk"], k["iv_def"], k["iv_hp"]))
        flags = []
        best = ev["leagues"][ev["best_league"]]
        if best["grade"] in ("A", "B") and k["level"] < best["level"]:
            flags.append(f"Worth powering up for {ev['best_league'].title()} "
                         f"(L{k['level']} → L{best['level']})")
        ev["flags"] = flags
        out.append({**k, "eval": ev})

    # Duplicate-transfer flags: among same-species keepers, the lower-priority ones are candidates.
    by_species: dict[str, list[dict]] = {}
    for rec in out:
        by_species.setdefault(rec["species_id"], []).append(rec)
    for group in by_species.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: r["eval"]["priority"], reverse=True)
        for weaker in group[1:]:
            weaker["eval"]["flags"].append(
                f"Possible transfer — dupe, weaker than your top {weaker['name']}")

    out.sort(key=lambda r: r["eval"]["priority"], reverse=True)
    return out
