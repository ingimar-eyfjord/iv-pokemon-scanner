"""Pair appraisal screenshots with detail screenshots from a two-batch dump.

The user captures keepers in two passes: first every mon's appraisal screen (name, CP, HP,
caught date, IV bars), then every mon's detail screen (moveset, often with CP/HP scrolled off
the top). The two batches are not interleaved and not perfectly aligned, so we cannot rely on
capture order alone.

Both screens reliably show the **caught date** and the **evolution family**, so that pair is
the primary join key — confirmed by HP/CP, with capture order only breaking ties. The appraisal
is authoritative for identity (it carries the IV bars and a clean CP/HP); a matched detail only
contributes the moveset and can backfill a CP the appraisal's OCR missed.

This module is intentionally pure: it operates on already-parsed "read" dicts (no OCR, no DB, no
refdata), so it is unit-testable with fabricated reads on any platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# A match needs either a family (name) agreement, or date + HP together. Date-only or HP-only
# is not enough. A date or family *conflict* is treated as a hard "different individual".
W_FAMILY = 0.4
W_DATE = 0.3
W_HP = 0.2
W_CP = 0.05
THRESHOLD = 0.4
HARD_INCOMPATIBLE = float("-inf")


@dataclass
class MatchResult:
    matched: list[dict] = field(default_factory=list)             # {appraisal, detail, cp, hp, conflict?}
    needs_moveset: list[dict] = field(default_factory=list)       # appraisal reads with no detail
    orphan_details: list[dict] = field(default_factory=list)      # detail reads with no appraisal
    needs_appraisal_ocr: list[dict] = field(default_factory=list)  # appraisals we can't identify
    conflicts: list[dict] = field(default_factory=list)           # {reason, appraisal?, details}


def score_pair(detail: dict, appraisal: dict) -> float:
    """Confidence that this detail belongs to this appraisal. HARD_INCOMPATIBLE = never."""
    score = 0.0

    df, af = detail.get("family_key"), appraisal.get("family_key")
    if df and af:
        if df == af:
            score += W_FAMILY
        else:
            return HARD_INCOMPATIBLE

    dd, ad = detail.get("caught_date"), appraisal.get("caught_date")
    if dd and ad:
        if dd == ad:
            score += W_DATE
        else:
            return HARD_INCOMPATIBLE

    dh, ah = detail.get("hp"), appraisal.get("hp")
    if dh is not None and ah is not None:
        score += W_HP if dh == ah else -W_HP

    dc, ac = detail.get("cp"), appraisal.get("cp")
    if dc is not None and ac is not None:
        score += W_CP if dc == ac else -W_CP

    return score


def _cross_fill(appraisal: dict, detail: dict | None) -> tuple[int | None, int | None]:
    """Prefer the appraisal's CP/HP; fall back to the detail's when the appraisal's failed OCR."""
    cp = appraisal.get("cp")
    hp = appraisal.get("hp")
    if detail is not None:
        if cp is None:
            cp = detail.get("cp")
        if hp is None:
            hp = detail.get("hp")
    return cp, hp


def match_batches(reads: list[dict]) -> MatchResult:
    """Pair the appraisal batch with the detail batch and route everything unmatched."""
    result = MatchResult()
    details = [r for r in reads if r.get("kind") == "detail"]

    identifiable: list[dict] = []
    for a in (r for r in reads if r.get("kind") == "appraisal"):
        if a.get("family_key"):
            identifiable.append(a)
        else:
            result.needs_appraisal_ocr.append(a)  # no species/family → can't anchor a keeper

    # Score every eligible (detail, appraisal) pair, then assign greedily by score.
    candidates: list[tuple[float, int, int, int]] = []
    for di, d in enumerate(details):
        for ai, a in enumerate(identifiable):
            s = score_pair(d, a)
            if s == HARD_INCOMPATIBLE or s < THRESHOLD:
                continue
            tiebreak = abs(d.get("order", 0) - a.get("order", 0))
            candidates.append((s, tiebreak, di, ai))
    candidates.sort(key=lambda c: (-c[0], c[1]))

    taken_d: dict[int, int] = {}
    taken_a: dict[int, int] = {}
    best_a_for_d: dict[int, int] = {}
    for s, _tb, di, ai in candidates:
        best_a_for_d.setdefault(di, ai)  # first seen = highest score (list is sorted)
        if di in taken_d or ai in taken_a:
            continue
        taken_d[di] = ai
        taken_a[ai] = di

    for ai, a in enumerate(identifiable):
        di = taken_a.get(ai)
        if di is None:
            result.needs_moveset.append(a)
            continue
        d = details[di]
        cp, hp = _cross_fill(a, d)
        entry = {"appraisal": a, "detail": d, "cp": cp, "hp": hp}
        if a.get("species_id") and d.get("species_id") and a["species_id"] != d["species_id"]:
            result.conflicts.append({
                "reason": "name mismatch",
                "appraisal": a,
                "details": [d],
                "appraisal_name": a.get("raw_name"),
                "detail_name": d.get("name"),
            })
            entry["conflict"] = "name mismatch"
        result.matched.append(entry)

    for di, d in enumerate(details):
        if di in taken_d:
            continue
        if di in best_a_for_d:  # had an eligible appraisal, but it was already taken
            result.conflicts.append({
                "reason": "duplicate detail",
                "appraisal": identifiable[best_a_for_d[di]],
                "details": [d],
            })
        else:
            result.orphan_details.append(d)

    return result
