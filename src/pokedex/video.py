"""Turn a screen recording into a few 'scene' keyframes for the screenshot pipeline.

Apple Vision OCR is ~2.5s per image, so we can't OCR every frame of a multi-minute video.
Instead we extract frames cheaply with ffmpeg, measure frame-to-frame difference with numpy
(no OCR), segment the timeline into stable *runs* separated by motion (swipes, navigation,
the appraisal star animation), and hand back only the settled keyframes of each run for the
caller to OCR. OCR cost then scales with the number of scenes, not the video length.

Everything except `extract_frames`/`frame_signature` is pure (numpy in, numbers out) so the
segmentation logic is unit-testable without a video, ffmpeg, or OCR.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

# Downscale size for cheap difference signatures (width, height). Small = fast, and washes out
# compression noise while keeping layout/structure for swipe-vs-still detection.
_SIG_SIZE = (64, 128)


def extract_frames(video_path: str | Path, out_dir: str | Path, fps: float = 2.0) -> list[Path]:
    """Extract frames at a fixed rate into out_dir as f_00001.png ... (sorted = capture order)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video_path),
         "-vf", f"fps={fps}", "-f", "image2", str(out / "f_%05d.png")],
        check=True,
    )
    return sorted(out.glob("f_*.png"))


def frame_signature(path: str | Path) -> np.ndarray:
    """A small grayscale fingerprint of a frame for cheap difference comparisons."""
    with Image.open(path) as im:
        small = im.convert("L").resize(_SIG_SIZE)
        return np.asarray(small, dtype=np.float32).ravel()


def frame_diff(a: np.ndarray, b: np.ndarray) -> float:
    """Normalized mean-absolute difference of two signatures, in [0, 1]."""
    return float(np.mean(np.abs(a - b)) / 255.0)


def diff_series(signatures: list[np.ndarray]) -> list[float]:
    """Per-frame difference from the previous frame; diffs[0] = 0.0 by convention."""
    if not signatures:
        return []
    diffs = [0.0]
    for i in range(1, len(signatures)):
        diffs.append(frame_diff(signatures[i - 1], signatures[i]))
    return diffs


def segment_runs(diffs: list[float], *, transition_thr: float = 0.08) -> list[tuple[int, int]]:
    """Split [0, n) into [start, end) runs, cutting at frames whose diff >= transition_thr.

    A diff spike means big motion (a swipe to the next mon, or navigating out to the box), so
    the spiking frame begins a new run. Small/gradual change (the appraisal animation, a slow
    scroll) stays within a run.
    """
    n = len(diffs)
    if n == 0:
        return []
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, n):
        if diffs[i] >= transition_thr:
            runs.append((start, i))
            start = i
    runs.append((start, n))
    return runs


def pick_settled_indices(
    run: tuple[int, int], diffs: list[float], *, settle: float = 0.02, max_frames: int = 3
) -> list[int]:
    """Choose up to `max_frames` *settled* frame indices spread across a run.

    A settled frame (diff <= settle) is one where motion/animation has stopped — so we skip the
    blurred swipe-in and any in-progress appraisal animation. We sample evenly across the settled
    frames so a scrolled detail run contributes both its top (CP/HP) and bottom (moveset) frames;
    when nothing is settled (a very short run) we fall back to the run's own frames.
    """
    start, end = run
    settled = [i for i in range(start, end) if diffs[i] <= settle]
    pool = settled or list(range(start, end))
    if not pool:
        return []
    if len(pool) <= max_frames:
        return pool
    step = (len(pool) - 1) / (max_frames - 1)
    return sorted({pool[round(k * step)] for k in range(max_frames)})
