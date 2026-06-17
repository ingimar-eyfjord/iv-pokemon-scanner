"""IV solver: recover exact level + IVs from CP + HP (+ appraisal bar reading)."""

from pokedex import ivsolver
from pokedex.ivsolver import IVSolution


def test_hydreigon_resolves_to_known_iv():
    # Real screenshot: CP 3364, HP 168, appraisal bars read ~15/15/8.
    sol = ivsolver.solve("hydreigon", 3364, 168, approx_ivs=(15, 15, 8))
    assert (sol.level, sol.iv_atk, sol.iv_def, sol.iv_hp) == (36.0, 15, 15, 8)
    assert sol.iv_sum == 38
    assert sol.iv_pct == 84


def test_approx_reading_snaps_to_consistent_candidate():
    # An off-by-one HP bar read still snaps to the true CP/HP-consistent answer.
    sol = ivsolver.solve("hydreigon", 3364, 168, approx_ivs=(15, 15, 7))
    assert (sol.iv_atk, sol.iv_def, sol.iv_hp) == (15, 15, 8)


def test_candidates_all_reproduce_cp_and_hp():
    from pokedex import cp
    cands = ivsolver.iv_candidates("hydreigon", 3364, 168)
    assert len(cands) > 1  # CP+HP alone is ambiguous; that's why we need the bars
    for c in cands:
        assert cp.cp_for_species("hydreigon", c.iv_atk, c.iv_def, c.iv_hp, level=c.level) == 3364
        assert cp.hp_for("hydreigon", c.iv_hp, level=c.level) == 168


def test_iv_pct_and_sum():
    s = IVSolution(50.0, 15, 15, 15)
    assert s.iv_sum == 45 and s.iv_pct == 100
