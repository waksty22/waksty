"""Appearance-supported alignment. No names, raw images or scene state."""

CELLS = 12
PREFIX = 27
LEGACY_SIZE = PREFIX + 2 * CELLS**2
SIZE = LEGACY_SIZE + 5


def marker_grid(x, y, samples):
    """Align the projection to a secondary coloured region, not to the camera axes.

    Store two normalized histograms (outline and marking). A uniform shape, a
    central mark or an under-sampled view cannot establish an orientation.
    """
    import numpy as np

    if len(x) < 420:
        return []
    rgb = samples.astype(np.int16)
    high, low = rgb.max(axis=1), rgb.min(axis=1)
    chromatic = (high >= 25) & (high - low >= 0.2 * high)
    groups = np.where(
        rgb.sum(axis=1) - high - 2 * low < (high - low) * 0.5,
        rgb.argmax(axis=1),
        3 + rgb.argmin(axis=1),
    )
    counts = np.bincount(groups[chromatic], minlength=6)
    first, second = np.argsort(counts)[-2:][::-1]
    if counts[first] < 0.5 * len(x) or not 0.07 * len(x) <= counts[
        second
    ] <= 0.35 * len(x):
        return []
    mark = chromatic & (groups == second)
    p = np.column_stack([x - x.mean(), y - y.mean()])
    u = p[mark].mean(axis=0)
    norm = np.linalg.norm(u)
    if (
        not np.isfinite(norm)
        or norm <= 0
        or norm < 0.28 * np.sqrt((p * p).sum() / len(x))
    ):
        return []
    a, b = u / norm
    axes = p @ np.array([[a, -b], [b, a]])
    spread = axes.std(axis=0)
    if min(spread) < 4:
        return []
    # Reject a degenerate marker direction even when the entire sample
    # collapses to a point; do not emit non-finite histogram coordinates.
    if not np.isfinite(spread).all():
        return []
    # Spatial distribution normalized for scale and modest foreshortening.
    uv = axes / spread
    # Subpixel voting limits quantization changes from camera jitter.
    grid = (uv * 2.35 + (CELLS - 1) / 2).clip(0, CELLS - 1.00001)
    base = grid.astype(int)
    delta = grid - base
    sums = np.zeros((2, CELLS**2))
    for i in range(2):
        for j in range(2):
            weights = (1 - abs(delta[:, 0] - i)) * (1 - abs(delta[:, 1] - j))
            # Clamp each axis independently: extreme projections must not
            # wrap into the next row or extend bincount beyond the grid.
            row = np.minimum(base[:, 0] + i, CELLS - 1)
            col = np.minimum(base[:, 1] + j, CELLS - 1)
            indices = row * CELLS + col
            sums[0] += np.bincount(indices, weights, minlength=CELLS**2)
            sums[1] += np.bincount(indices[mark], weights[mark], minlength=CELLS**2)
    return (
        np.rint(2048 * sums / sums.sum(axis=1, keepdims=True))
        .clip(0, 255)
        .astype(int)
        .ravel()
        .tolist()
    )


def aligned(current, reference, first, second):
    if (
        not current
        or not reference
        or len(current) not in (LEGACY_SIZE, SIZE)
        or len(reference) not in (LEGACY_SIZE, SIZE)
    ):
        return False
    if max(abs(x - y) for x, y in zip(current[:11], reference[:11])) > 20:
        return False
    a, b = first["aspect"], second.get("aspect")
    if (
        type(b) not in (int, float)
        or not 1 / 32 <= b <= 32
        or min(max(a / b, b / a), max(a * b, 1 / (a * b))) > 1.45
    ):
        return False
    # Extra constraints independent of the surface vetoes of earlier revisions.
    import numpy as np
    import cv2

    measured, known = (
        np.asarray(item[PREFIX:LEGACY_SIZE], dtype=np.float32).reshape(2, CELLS, CELLS)
        for item in (current, reference)
    )

    def matches(grid):
        overlap = np.minimum(grid, known).sum(axis=(1, 2))
        union = np.maximum(grid, known).sum(axis=(1, 2))
        return bool(
            (union > 0).all()
            and overlap[0] >= 0.85 * union[0]
            and overlap[1] >= 0.70 * union[1]
        )

    if matches(measured):
        return True
    # Perspective can move a mark relative to the centre. Both independent
    # grids must still agree under the very same small pose change.
    center = ((CELLS - 1) / 2,) * 2
    for angle in (-5, 5, -10, 10):
        matrix = cv2.getRotationMatrix2D(center, angle, 1)
        if matches(
            np.array(
                [cv2.warpAffine(part, matrix, (CELLS, CELLS)) for part in measured]
            )
        ):
            return True
    # Roll and foreshortening can shear the normalized axes. Estimate the
    # residual shear from the second moment of the silhouette, independently
    # of the mark. Allow only a small, area-preserving transformation and
    # test the SAME transformation on the two grids at the usual thresholds.
    y, x = np.indices((CELLS, CELLS), dtype=np.float32) - center[0]

    def covariance(grid):
        return (grid[0] * x * y).sum() / max(1, (grid[0] * x * x).sum())

    shear = covariance(known) - covariance(measured)
    if 0.015 < abs(shear) <= 0.24:
        for horizontal in (True, False):
            matrix = np.eye(2, 3, dtype=np.float32)
            axis = int(horizontal)
            matrix[axis, 1 - axis] = shear
            matrix[axis, 2] = -center[0] * shear
            warped = np.array(
                [cv2.warpAffine(part, matrix, (CELLS, CELLS)) for part in measured]
            )
            if matches(warped):
                return True
    return False
