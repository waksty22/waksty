"""Shared bounded foreground segmentation for supervised visual learning.

No label inference, provider call, database mutation or retained frame.
"""
from .shape_memory import describe_mask, describe_surface

class UnusableSilhouette(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _matte(rgba: bytes, width: int, height: int) -> list[str]:
    """Segment one contrasting object against a matte, uniform border."""
    if not (8 <= width <= 128 and 8 <= height <= 128 and len(rgba) == width * height * 4):
        raise UnusableSilhouette("invalid_frame")
    def rgb(x, y):
        start = (y * width + x) * 4
        return rgba[start:start + 3]
    border = (
        [(x, y) for x in range(width) for y in (0, height - 1)]
        + [(x, y) for y in range(1, height - 1) for x in (0, width - 1)]
    )
    from statistics import median
    samples = [rgb(x, y) for x, y in border]
    background = tuple(median(sample[i] for sample in samples) for i in range(3))
    def distance(x, y):
        return max(abs(a - b) for a, b in zip(rgb(x, y), background))
    if sum(distance(x, y) > 24 for x, y in border) > max(1, len(border) // 20):
        raise UnusableSilhouette("busy_border")
    mask = ["".join("1" if distance(x, y) >= 55 else "0" for x in range(width))
            for y in range(height)]
    points = {(x, y) for y, row in enumerate(mask) for x, bit in enumerate(row) if bit == "1"}
    if not points:
        raise UnusableSilhouette("low_contrast")
    if len(points) > width * height * .8:
        raise UnusableSilhouette("object_too_large")
    return mask


def _uniform_silhouette(rgba, width, height):
    mask = _matte(rgba, width, height)
    points = {(x, y) for y, row in enumerate(mask) for x, bit in enumerate(row) if bit == "1"}
    components = []
    remaining = points.copy()
    while remaining:
        queue = [remaining.pop()]
        component = set(queue)
        while queue:
            x,y = queue.pop()
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    point = (x+dx,y+dy)
                    if point in remaining:
                        remaining.remove(point)
                        component.add(point)
                        queue.append(point)
        components.append(component)
    main = max(components,key=len)
    # Isolated sensor specks are not another object. Never merge meaningful
    # disconnected shapes or accept an object that extends out of the frame.
    if len(points)-len(main) > max(2, len(main)//100):
        raise UnusableSilhouette("multiple_shapes")
    if any(x in (0,width-1) or y in (0,height-1) for x,y in main):
        raise UnusableSilhouette("object_clipped")
    mask = ["".join("1" if (x,y) in main else "0" for x in range(width)) for y in range(height)]
    try:
        describe_mask(mask)
    except ValueError:
        raise UnusableSilhouette("object_too_small") from None
    return mask



def separated_views(rgba, width, height):
    """Two to four detached objects on a plain or smoothly lit background, from left to right."""
    import cv2
    import numpy as np
    try:
        mask = _matte(rgba, width, height)
    except UnusableSilhouette as exc:
        if exc.reason != "busy_border":
            return []
        image = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
        gradient = _gradient_background(image[:, :, :3], width, height)
        if gradient is None:
            return []
        binary = gradient.astype(np.uint8)
    else:
        binary = np.frombuffer("".join(mask).encode(), np.uint8).reshape(height, width) - 48
    count, labels, stats, centers = cv2.connectedComponentsWithStats(binary)
    indices = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= max(24, width*height*.02)]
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
        if exc.reason not in {"busy_border", "multiple_shapes", "low_contrast"}:
            raise
        original_reason = exc.reason
    import cv2
    import numpy as np
    if original_reason == "multiple_shapes" and separated_views(rgba, width, height):
        raise UnusableSilhouette(original_reason)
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

