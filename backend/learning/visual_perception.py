"""Shared bounded foreground segmentation for supervised visual learning.

No label inference, provider call, database mutation or retained frame.
"""
from .shape_memory import describe_mask, describe_surface

class UnusableSilhouette(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _matte(rgba: bytes, width: int, height: int):
    """Segment one contrasting object against a matte, uniform border."""
    if not (8 <= width <= 128 and 8 <= height <= 128 and len(rgba) == width * height * 4):
        raise UnusableSilhouette("invalid_frame")
    import cv2
    import numpy as np
    rgb = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)[:, :, :3]
    border = np.concatenate((rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]))
    background = np.median(border, axis=0)
    noise = np.abs(border - background).max(axis=1)
    if np.count_nonzero(noise > 24) > max(1, len(border) // 20):
        raise UnusableSilhouette("busy_border")
    distance = np.abs(rgb - background).max(axis=2)
    mask = distance >= 55
    area = mask.sum()
    if not area:
        raise UnusableSilhouette("low_contrast")
    if area > width * height * .8:
        raise UnusableSilhouette("object_too_large")
    # Recover dim internal details (e.g. dark trim on a dark table) only
    # inside closed contours. Never grow the exterior into shadow or join
    # neighbouring objects. Keep actual holes that match the background.
    if background.max() < 90 and noise.max() < 12:
        holes = (~mask).astype(np.uint8)
        _, labels = cv2.connectedComponents(holes)
        exterior = np.unique(np.concatenate((labels[0], labels[-1], labels[:,0], labels[:,-1])))
        enclosed = holes.astype(bool) & ~np.isin(labels, exterior)
        detail = enclosed & (distance >= max(18, 3 * noise.max()))
        if detail.sum() <= .45 * area:
            mask |= detail
    return mask.astype(np.uint8)


def _uniform_silhouette(rgba, width, height):
    import cv2
    import numpy as np
    binary = _matte(rgba, width, height)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    index = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
    x, y, w, h, area = stats[index]
    if binary.sum() - area > max(2, area//100):
        raise UnusableSilhouette("multiple_shapes")
    if not x or not y or x+w == width or y+h == height:
        raise UnusableSilhouette("object_clipped")
    if area < 12 or min(w,h) < 4:
        raise UnusableSilhouette("object_too_small")
    return [bytes(row).decode("ascii") for row in (labels == index).astype(np.uint8)+48]


def separated_views(rgba, width, height):
    """Two to four detached objects on a plain or smoothly lit background, from left to right."""
    import cv2
    import numpy as np
    try:
        binary = _matte(rgba, width, height)
    except UnusableSilhouette as exc:
        if exc.reason not in {"busy_border", "low_contrast"}:
            return []
        image = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
        gradient = _gradient_background(image[:, :, :3], width, height)
        if gradient is None:
            return []
        binary = gradient.astype(np.uint8)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(binary)
    indices = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= max(24, width*height*.02)]
    # A strong object can hide a second, dimmer object from the fixed matte.
    # Retry only a single-region scene with a reliable border model.
    if len(indices) == 1:
        image = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
        gradient = _gradient_background(image[:, :, :3], width, height)
        if gradient is not None:
            count, labels, stats, centers = cv2.connectedComponentsWithStats(
                gradient.astype(np.uint8))
            indices = [i for i in range(1, count)
                       if stats[i, cv2.CC_STAT_AREA] >= max(24, width*height*.02)]
    if not 2 <= len(indices) <= 4:
        return []
    views = []
    for i in sorted(indices, key=lambda i: centers[i, 0]):
        x, y, w, h, _ = stats[i]
        if x == 0 or y == 0 or x+w == width or y+h == height or min(w,h) < 5:
            return []
        rows = [bytes(row).decode("ascii") for row in (labels == i).astype(np.uint8)+48]
        views.append((rows, describe_surface(rows, rgba)))
    return views


def _dominant_mask(foreground, width, height, reason):
    import cv2
    import numpy as np
    count, components, stats, _ = cv2.connectedComponentsWithStats(
        foreground.astype(np.uint8), connectivity=8)
    areas = sorted(((int(stats[i, cv2.CC_STAT_AREA]), i)
                    for i in range(1, count)), reverse=True)
    if not areas:
        raise UnusableSilhouette(reason)
    area,index = areas[0]
    if len(areas) > 1 and areas[1][0] >= max(24, width*height*.02):
        raise UnusableSilhouette("multiple_shapes")
    if not .015 <= area/(width*height) <= .72 or sum(a for a,_ in areas[1:]) > area*.15:
        raise UnusableSilhouette(reason)
    x,y,w,h,_ = stats[index]
    if x == 0 or y == 0 or x+w == width or y+h == height:
        raise UnusableSilhouette("object_clipped")
    selected = components == index
    if not selected[height//3:2*height//3,width//3:2*width//3].any():
        raise UnusableSilhouette(reason)
    mask = [bytes(row).decode("ascii") for row in selected.astype(np.uint8)+48]
    try:
        describe_mask(mask)
    except ValueError:
        raise UnusableSilhouette(reason) from None
    return mask


def _gradient_background(image, width, height):
    """Estimate a slowly varying matte from the entire border, not its median."""
    import numpy as np
    y,x = np.mgrid[0:height,0:width]
    basis = np.stack((np.ones_like(x),x/max(1,width-1),y/max(1,height-1)),axis=-1)
    border = (x==0)|(x==width-1)|(y==0)|(y==height-1)
    design = basis[border]
    samples = image[border].astype(float)
    coeff = np.linalg.lstsq(design,samples,rcond=None)[0]
    errors = np.max(np.abs(design@coeff-samples),axis=1)
    # Fit only a plausible background; clutter along the border must go to
    # the independent foreground method, never be forced into this model.
    keep = errors <= max(18, 3*np.median(errors))
    if keep.mean() < .9:
        return None
    coeff = np.linalg.lstsq(design[keep],samples[keep],rcond=None)[0]
    errors = np.max(np.abs(design@coeff-samples),axis=1)
    if np.quantile(errors,.9) > 22:
        return None
    residual = np.max(np.abs(image.astype(float)-basis@coeff), axis=2)
    return residual >= max(32, 3*np.quantile(errors,.9))


def silhouette(rgba: bytes, width: int, height: int) -> list[str]:
    """Keep the exact uniform-background path; try conservative foreground segmentation otherwise."""
    try:
        return _uniform_silhouette(rgba, width, height)
    except UnusableSilhouette as exc:
        if exc.reason not in {"busy_border", "low_contrast"}:
            raise
        original_reason = exc.reason
    import cv2
    import numpy as np
    if min(width, height) < 24:
        raise UnusableSilhouette(original_reason)
    image = np.frombuffer(rgba, dtype=np.uint8).reshape(height, width, 4)
    image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
    # Local lighting gradients are common on tables, bedding and walls.
    # A reliable border model is less destructive than a fixed crop.
    if original_reason != "multiple_shapes":
        gradient = _gradient_background(image,width,height)
        if gradient is not None:
            try:
                return _dominant_mask(gradient,width,height,original_reason)
            except UnusableSilhouette as exc:
                if exc.reason in {"multiple_shapes", "object_clipped"}:
                    raise
    margin = max(2, min(width, height) // 24)
    labels = np.zeros((height, width), dtype=np.uint8)
    try:
        cv2.grabCut(image, labels, (margin, margin, width - 2*margin, height - 2*margin),
                    np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64),
                    3, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        raise UnusableSilhouette(original_reason) from None
    foreground = np.isin(labels, [cv2.GC_FGD, cv2.GC_PR_FGD]).astype(np.uint8)
    # Do not silently learn an object clipped by the forced background strip.
    mask = _dominant_mask(foreground,width,height,original_reason)
    if ("1" in mask[margin] or "1" in mask[-margin-1]
            or any(row[margin] == "1" or row[-margin-1] == "1" for row in mask)):
        raise UnusableSilhouette("object_clipped")
    return mask


def perceive(rgba, width, height):
    mask = silhouette(rgba, width, height)
    return mask, describe_surface(mask, rgba)
