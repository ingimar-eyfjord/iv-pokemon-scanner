"""Read the three appraisal IV bars from a Pokémon GO screenshot.

The appraisal screen draws Attack/Defense/HP as bars split into 3 segments of 5 IV
points (15 total). The best stat is highlighted in orange; others are pink/red. We
locate the bars (resolution-adaptively), measure each filled fraction against the
shared full-track width, and return approximate 0–15 IVs. The exact values come from
ivsolver, which snaps this reading to the unique CP+HP-consistent combo.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


def _masks(a: np.ndarray):
    """Return (red, orange, gray) boolean masks.

    Pokémon GO colors a maxed (IV 15) stat bar red/pink and a non-maxed bar orange,
    so the bar colour alone tells us whether a stat is 15; the orange length gives the
    sub-15 value.
    """
    R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    red = (R > 180) & (R < 245) & (G > 90) & (G < 175) & (B > 90) & (B < 175) & (R - G > 45)
    orange = (R > 200) & (G > 120) & (G < 200) & (B < 130) & (R - B > 90)
    gray = (np.abs(R - G) < 16) & (np.abs(G - B) < 16) & (R > 195) & (R < 238)
    return red, orange, gray


def _row(mask: np.ndarray, yc: int) -> np.ndarray:
    lo, hi = max(0, yc - 5), yc + 6
    return mask[lo:hi].mean(axis=0) > 0.5


def locate_iv_bars(track: np.ndarray) -> list[int]:
    """Find the 3 bar center-rows by the bar's left-aligned, fixed-width track shape.

    Each bar's track (filled + unfilled gray) starts at the same left edge and spans a
    consistent width — unlike text labels, the full-width caught-info box, or the leader
    artwork. Keying on left-edge position + span finds all 3 bars whether they're full
    (red) or nearly empty (low IV), in the left region away from the team-leader image.
    """
    H, W = track.shape
    left_lo, left_hi = int(0.09 * W), int(0.16 * W)  # the bar's left edge sits here
    right_min = int(0.40 * W)  # the track must reach at least this far
    cap = int(0.48 * W)  # leader artwork is to the right of this
    min_fill = 0.28 * W
    rows = []
    for y in range(int(H * 0.4), H):
        xs = np.where(track[y, :cap])[0]
        if len(xs) and left_lo <= xs.min() <= left_hi and xs.max() >= right_min and len(xs) > min_fill:
            rows.append(y)
    bands: list[list[int]] = []
    for y in rows:
        if bands and y - bands[-1][-1] <= 5:
            bands[-1].append(y)
        else:
            bands.append([y])
    centers = [g[len(g) // 2] for g in bands]
    return _pick_bar_triple(centers, H)


def _pick_bar_triple(centers: list[int], height: int) -> list[int]:
    """The 3 IV bars are evenly spaced (~0.044*H apart); tag pills and other bar-like rows
    are not. Pick the triple with the most even spacing in the expected range."""
    lo, hi = 0.03 * height, 0.06 * height
    best = None
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            for k in range(j + 1, len(centers)):
                g1, g2 = centers[j] - centers[i], centers[k] - centers[j]
                if lo <= g1 <= hi and lo <= g2 <= hi:
                    # most even spacing wins; ties break toward the lowest (bottom-anchored) triple
                    score = (abs(g1 - g2), -centers[k])
                    if best is None or score < best[0]:
                        best = (score, [centers[i], centers[j], centers[k]])
    if best is None:
        raise ValueError(f"Could not find 3 evenly-spaced IV bars (candidate rows: {centers}).")
    return best[1]


_STAT_NAMES = ("Attack", "Defense", "HP")


def analyze_iv_bars(image_path: str | Path, centers: list[int] | None = None) -> dict:
    """Detailed read of the appraisal bars — geometry, per-bar colour, fraction, and IV.

    A red-dominant bar is a maxed stat (15). An orange bar is sub-15; its filled length
    against the full track gives the value. The IVs are approximate — ivsolver snaps them
    to the unique CP+HP-consistent combo.
    """
    a = np.asarray(Image.open(image_path).convert("RGB")).astype(int)
    H, W, _ = a.shape
    red, orange, gray = _masks(a)
    fill = red | orange
    track = fill | gray
    if centers is None:
        centers = locate_iv_bars(track)

    start = min(np.where(_row(fill, yc))[0].min() for yc in centers)
    width_cap = start + 480  # window left of the team-leader artwork
    full_end = max(
        (np.where(_row(track, yc)[start:width_cap])[0].max() + start) for yc in centers
    )
    bar_len = full_end - start

    bars = []
    for stat, yc in zip(_STAT_NAMES, centers):
        red_row = _row(red, yc)[start : full_end + 1]
        orange_row = _row(orange, yc)[start : full_end + 1]
        if red_row.sum() >= orange_row.sum():
            color, fraction, iv = "red", 1.0, 15
        else:
            o = np.where(orange_row)[0]
            fill_end = o.max() + start if len(o) else start
            fraction = (fill_end - start) / bar_len
            color, iv = "orange", min(14, round(fraction * 15))
        bars.append({"stat": stat, "center": yc, "color": color,
                     "fraction": round(fraction, 3), "iv": iv})

    return {"size": (W, H), "centers": centers, "start": start, "full_end": full_end, "bars": bars}


def read_iv_bars(image_path: str | Path, centers: list[int] | None = None) -> tuple[int, int, int]:
    """Return approximate (atk, def, hp) IVs (0–15) read from the appraisal bars."""
    bars = analyze_iv_bars(image_path, centers)["bars"]
    return tuple(b["iv"] for b in bars)  # type: ignore[return-value]
