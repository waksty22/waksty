"""Shared bounded foreground segmentation for supervised visual learning.

No label inference, provider call, database mutation or retained frame.
"""
from .shape_memory import validate_mask, describe_surface

class UnusableSilhouette(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _matte(rgba: bytes, width: int, height: int):
    """Segment one contrasting object against a matte, uniform border."""
    if not (8 <= width <= 192 and 8 <= height <= 192 and len(rgba) == width * height * 4):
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


def _border_palette(image):
    """Require two to four recurring background colours visible on opposite edges."""
    import numpy as np
    import cv2
    h,w=image.shape[:2]
    if min(h,w)<40:
        return None
    # Fixed quantization bounds memory and avoids stochastic clustering.
    edges=(image[0],image[-1],image[:,0],image[:,-1])
    border=np.concatenate(edges).astype(np.int16)
    def bins(x):
        return (x.astype(np.int16)//32) @ np.array([64,8,1],np.int16)
    ids=bins(border)
    counts=np.bincount(ids,minlength=512)
    common=np.flatnonzero(counts>=len(ids)*.08)
    if not 2<=len(common)<=4 or counts[common].sum()<.9*len(ids):
        return None
    edge_bins=[set(bins(e)) for e in edges]
    centers=[]
    for group in common:
        if not ((group in edge_bins[0] and group in edge_bins[1]) or
                (group in edge_bins[2] and group in edge_bins[3])):
            return None
        centers.append(np.median(border[ids==group],axis=0).astype(np.int16))
    if max(np.abs(a-b).max() for a in centers for b in centers)<48:
        return None
    pixels=image.astype(np.int16)
    # Model each swatch's observed spread separately. A narrow, uniform
    # swatch should not swallow darker attachments with different chroma.
    mask = np.ones((h, w), np.uint8)
    for group, center in zip(common, centers):
        spread = int(np.max(np.abs(border[ids == group] - center)))
        margin = max(28, spread + 20)
        background = cv2.inRange(pixels, tuple(map(int, center - margin)),
                                 tuple(map(int, center + margin)))
        mask[background != 0] = 0
    if np.any(np.concatenate((mask[0],mask[-1],mask[:,0],mask[:,-1]))):
        return None
    return cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))


def _canonical(mask, rgba):
    """Segment at acquisition resolution. Normalize to the existing memory grid afterwards."""
    import numpy as np
    import cv2
    h,w=len(mask),len(mask[0])
    if rgba is not None and min(h,w)>=64:
        # A low-contrast but crisp boundary is useful. Measure transition
        # width, not absolute contrast, in a band around the actual contour.
        image=np.frombuffer(rgba,np.uint8).reshape(h,w,4)[:,:,:3]
        foreground=np.frombuffer("".join(mask).encode(),np.uint8).reshape(h,w)
        band=cv2.morphologyEx(foreground,cv2.MORPH_GRADIENT,np.ones((3,3),np.uint8))>0
        local=cv2.morphologyEx(image,cv2.MORPH_GRADIENT,np.ones((3,3),np.uint8))[band].max(axis=1)
        wide=cv2.morphologyEx(image,cv2.MORPH_GRADIENT,np.ones((9,9),np.uint8))[band].max(axis=1)
        valid=wide>=20
        if valid.sum()>=48 and (local[valid]*1.0 < .4*wide[valid]).mean()>.90:
            raise UnusableSilhouette("blurred")
    if max(h,w)<=128:
        return mask,rgba
    scale=128/max(h,w)
    size=(max(4,round(w*scale)),max(4,round(h*scale)))
    binary=np.frombuffer("".join(mask).encode(),np.uint8).reshape(h,w)-48
    reduced=cv2.resize(binary*255,size,interpolation=cv2.INTER_AREA)>=128
    rows=[bytes(row).decode("ascii") for row in reduced.astype(np.uint8)+48]
    try:
        validate_mask(rows)
    except ValueError:
        raise UnusableSilhouette("object_too_small") from None
    if rgba is not None:
        pixels=np.frombuffer(rgba,np.uint8).reshape(h,w,4)
        rgba=cv2.resize(pixels,size,interpolation=cv2.INTER_AREA).tobytes()
    return rows,rgba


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
            gradient = _border_palette(image[:,:,:3])
        if gradient is None:
            gradient = _tile_model(image[:,:,:3])
        if gradient is None:
            gradient = _irregular_background(image[:,:,:3])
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
        try:
            rows, pixels = _canonical(rows, rgba)
        except UnusableSilhouette:
            return []
        views.append((rows, describe_surface(rows, pixels)))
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
        # Larger masks are validated once on the canonical grid by the caller.
        if max(width, height) <= 128:
            validate_mask(mask)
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
    # A quiet, well-fitted border supports a modest contrast recovery.
    # Keep the existing floor on noisy borders; do not lower recall thresholds.
    border_error = np.quantile(errors, .9)
    floor = 24 if border_error <= 5 else 32
    return residual >= max(floor, 3*border_error)


def _segment(rgba: bytes, width: int, height: int) -> list[str]:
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
            # A reliable background with no residual foreground is negative
            # evidence, not a reason to force GrabCut to find an object.
            if not gradient.any():
                raise UnusableSilhouette(original_reason)
            try:
                return _dominant_mask(gradient,width,height,original_reason)
            except UnusableSilhouette as exc:
                if exc.reason in {"multiple_shapes", "object_clipped"}:
                    raise
    if original_reason == "busy_border":
        palette = _border_palette(image)
        if palette is None:
            palette = _tile_model(image)
        if palette is None:
            palette = _irregular_background(image)
        if palette is not None:
            return _dominant_mask(palette,width,height,original_reason)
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


def silhouette(rgba, width, height):
    return _canonical(_segment(rgba,width,height),None)[0]


def perceive(rgba, width, height):
    mask, rgba = _canonical(_segment(rgba,width,height),rgba)
    return mask, describe_surface(mask, rgba)


def matching_regions(views, colour):
    """Filter candidates by dominant measured hue, never by a predicted identity."""
    channels = {"rouge":0,"verte":1,"vert":1,"bleue":2,"bleu":2,
                "cyan":3,"magenta":4,"jaune":5}
    index = channels.get(colour)
    if index is None:
        return []
    return [i for i,(_,surface) in enumerate(views)
            if surface and surface[4+index]>=166 and surface[10]<80]


def _tile_model(image):
    """Estimate a repeating two-axis pattern from margins only, never from the target."""
    import numpy as np
    import cv2
    h,w=image.shape[:2]
    if min(h,w)<64:
        return None
    def period(bands):
        # Require at least three repeats and a non-flat support on both sides.
        a=bands.astype(np.int16)
        if np.max(np.ptp(a,axis=1))<48:
            return None
        for n in range(4,min(49,a.shape[1]//3+1)):
            residual=np.abs(a[:,n:]-a[:,:-n]).max(axis=2)
            if np.mean(residual>20)<.03 and residual.mean()<8:
                return n
        return None
    px=period(np.concatenate((image[:4],image[-4:])))
    py=period(np.concatenate((image[:,:4],image[:,-4:]),axis=1).transpose(1,0,2))
    if not px or not py:
        return None
    # Compare independent extrapolations from top and bottom; reject occluded margins.
    rows=np.arange(h)%py
    top=image[rows].astype(np.int16)
    bottom=image[h-py+(rows-h)%py].astype(np.int16)
    if np.mean(np.abs(top-bottom).max(axis=2)>28)>.02:
        return None
    mask=(np.abs(image-(top+bottom)//2).max(axis=2)>32).astype(np.uint8)
    if mask[:,[0,-1]].any():
        return None
    return cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))


def region_choice(views, criterion, previous=()):
    """Compare projected area or displacement; no claim about physical scale or depth."""
    import numpy as np
    if len(views)<2:
        return None
    def stats(view):
        rows,_=view
        h,w=len(rows),len(rows[0])
        y,x=np.nonzero(np.frombuffer("".join(rows).encode(),np.uint8).reshape(h,w)==49)
        return len(x)/(h*w),np.array([x.mean()/w,y.mean()/h])
    current=[stats(view) for view in views]
    if criterion in {"small","large"}:
        ranked=sorted(range(len(views)), key=lambda i: current[i][0],reverse=criterion=="large")
        a,b=[current[i][0] for i in ranked[:2]]
        return ranked[0] if min(a,b)<.8*max(a,b) else None
    if criterion!="moved" or len(previous)!=len(views):
        return None
    before=[stats(view) for view in previous]
    used=set()
    moved=[]
    for i,(area,center) in enumerate(current):
        surface=views[i][1]
        candidates=[j for j,(size,_) in enumerate(before)
                    if .8<=area/size<=1.25 and surface and previous[j][1]
                    and sum(abs(x-y) for x,y in zip(surface[:11],previous[j][1][:11]))<68]
        if len(candidates)!=1 or candidates[0] in used:
            return None
        j=candidates[0]
        used.add(j)
        distance=np.linalg.norm(center-before[j][1])
        if distance>.09:
            moved.append(i)
        elif distance>.025:
            return None
    return moved[0] if len(moved)==1 else None


def supported_region(rgba, width, height):
    """Propose a region attached to a contrasting support entering from one edge.

    This is geometry, not a hand detector. No skin model, identity or learning.
    Require one foreground component and a stable support colour at the border.
    """
    import cv2
    import numpy as np
    if not (48<=min(width,height) and max(width,height)<=192 and len(rgba)==4*width*height):
        return None
    rgb=np.frombuffer(rgba,np.uint8).reshape(height,width,4)[:,:,:3]
    edges=(rgb[0],rgb[-1],rgb[:,0],rgb[:,-1])
    background=np.median(np.concatenate(edges),axis=0)
    foreground=(np.abs(rgb-background).max(axis=2)>45).astype(np.uint8)
    contacts=[edge for edge in edges if np.max(np.abs(edge-background))>45]
    if len(contacts)!=1:
        return None
    edge=contacts[0]
    idx=np.flatnonzero(np.max(np.abs(edge-background),axis=1)>45)
    if not .06<=len(idx)/len(edge)<=.38 or np.ptp(idx)+1!=len(idx):
        return None
    support=np.median(edge[idx],axis=0)
    if np.max(np.abs(edge[idx]-support))>24:
        return None
    handle=foreground & (np.abs(rgb-support).max(axis=2)<38).astype(np.uint8)
    if not .025<=handle.mean()<=.42 or cv2.connectedComponents(handle)[0]!=2:
        return None
    candidate=foreground-handle
    if not .025<=candidate.mean()<=.5 or cv2.connectedComponents(candidate)[0]!=2:
        return None
    contact=cv2.dilate(handle,np.ones((3,3),np.uint8)) & candidate
    if contact.sum()<.06*min(width,height):
        return None
    try:
        rows=_dominant_mask(candidate,width,height,"unknown_support")
        rows,pixels=_canonical(rows,rgba)
        return rows,describe_surface(rows,pixels)
    except UnusableSilhouette:
        return None


def _irregular_background(image):
    """Match independently supported border colours across mild shadow changes.

    A lookup table bounds cost irrespective of the number of pixels. Reject
    uncertain margins instead of forcing an inner crop or a centred object.
    """
    import numpy as np
    import cv2

    h, w = image.shape[:2]
    if min(h, w) < 64:
        return None
    samples = cv2.medianBlur(image, 3)
    # Opposite margins vote in quantized RGB space. Illumination changes
    # approximately preserve hue, so allow small gains on each swatch.
    shifts = np.array([256, 16, 1], np.int32)
    tables = []
    for edge in (samples[:3], samples[-3:], samples[:, :3], samples[:, -3:]):
        table = np.zeros((16, 16, 16), np.uint8)
        colors = edge.reshape(-1, 3)
        for gain in (0.82, 1.0, 1.16):
            indices = (colors * gain / 16).astype(np.int32).clip(0, 15)
            table[tuple(indices.T)] = 1
        # Expand by one bin along each axis, without wrapping at the edges.
        for axis in range(3):
            view = np.moveaxis(table, axis, 0)
            orig = view.copy()
            view[1:] |= orig[:-1]
            view[:-1] |= orig[1:]
        tables.append(table)
    support = (tables[0] & tables[1]) | (tables[2] & tables[3])
    if support.sum() > 1400:
        return None
    mask = 1 - support.ravel()[(samples // 16) @ shifts]
    edge = np.concatenate((mask[0], mask[-1], mask[:, 0], mask[:, -1]))
    if edge.mean() > 0.01 or mask.mean() > 0.65:
        return None
    kernel = np.ones((3, 3), np.uint8)
    clean = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    if not clean.any():
        # A tightly supported border model explains the whole frame.
        # Avoid fitting a spurious object to texture with GrabCut.
        return clean if mask.mean()<.005 else None
    return cv2.morphologyEx(clean, cv2.MORPH_CLOSE, kernel)


def neighbouring_region(views, colour, anchor, direction):
    """Select by projected gap only, with a unique landmark and a margin."""
    import numpy as np

    landmarks = matching_regions(views, anchor)
    if len(landmarks) != 1:
        return None

    def box(index):
        rows = views[index][0]
        h, w = len(rows), len(rows[0])
        y, x = np.where(
            np.frombuffer("".join(rows).encode(), np.uint8).reshape(h, w) == 49
        )
        return x.min() / w, (x.max() + 1) / w, y.min() / h, (y.max() + 1) / h

    j = landmarks[0]
    left, right, top, bottom = box(j)
    ranked = []
    for i in matching_regions(views, colour):
        if i == j:
            continue
        x, x2, y, y2 = box(i)
        if direction == "gauche" and x2 > left or direction == "droite" and x < right:
            continue
        dx = max(0, left - x2, x - right)
        dy = max(0, top - y2, y - bottom)
        if dx == dy == 0:
            return None
        ranked.append((np.hypot(dx, dy), i))
    ranked.sort()
    if not ranked or ranked[0][0] > 0.25:
        return None
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < 0.075:
        return None
    return ranked[0][1]


def fragment_proposal(views, rgba, width, height):
    """Read-only alternative for a narrow occlusion. Preserve both regions.

    A pair of similar-sized objects or distinct hues must stay separate.
    Closing measures how narrow the break is, but we describe only visible pixels.
    """
    if len(views) != 2:
        return None
    if not (8 <= width <= 192 and 8 <= height <= 192 and len(rgba) == width * height * 4):
        return None
    import cv2
    import numpy as np

    (first, a), (second, b) = views
    if (
        not a
        or not b
        or max(a[4:10]) < 160
        or sum(abs(i - j) for i, j in zip(a[4:11], b[4:11])) > 55
        or max(abs(i - j) for i, j in zip(a[:3], b[:3])) > 30
    ):
        return None
    h, w = len(first), len(first[0])

    def mask(rows):
        return np.frombuffer("".join(rows).encode(), np.uint8).reshape(h, w) - 48

    left, right = mask(first), mask(second)
    small, large = sorted((left.sum(), right.sum()))
    if small > 0.7 * large or small < 0.15 * large:
        return None
    visible = left | right
    radius = max(1, round(0.02 * min(w, h)))
    joined = cv2.morphologyEx(
        visible,
        cv2.MORPH_CLOSE,
        np.ones((2 * radius + 1,) * 2, np.uint8),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    added = np.count_nonzero(joined > visible)
    if (
        not 6 <= added <= 0.06 * visible.sum()
        or cv2.connectedComponents(joined)[0] != 2
    ):
        return None
    rows = [bytes(row).decode("ascii") for row in visible + 48]
    pixels = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
    if (width, height) != (w, h):
        pixels = cv2.resize(pixels, (w, h), interpolation=cv2.INTER_AREA)
    return rows, describe_surface(rows, pixels.tobytes())


def moving_support(previous, current, width, height):
    """Locate a co-moving region attached to a support from below, not a person.

    For a supervised horizontal displacement, identify two corresponding contact
    patches on the lower margin. Compare pixels both in camera coordinates and
    in the translated frame. Stationary neighbouring objects cannot vote.
    """
    import cv2
    import numpy as np

    if not (
        64 <= min(width, height)
        and max(width, height) <= 192
        and len(previous) == len(current) == 4 * width * height
    ):
        return None
    a, b = (
        np.frombuffer(item, np.uint8)
        .reshape(height, width, 4)[:, :, :3]
        .astype(np.int16)
        for item in (previous, current)
    )

    def distance(x, y):
        return np.max(np.abs(x - y), axis=-1)

    change = distance(a, b) > 38
    if (
        change.mean() > 0.48
        or change[:5].mean() > 0.04
        or change[:, [0, -1]].mean() > 0.03
    ):
        return None
    # Require two disjoint contact positions. Reject small or uncertain motions.
    edge = (change[-4:].mean(axis=0) > 0.7).astype(np.int8)
    steps = np.diff(np.pad(edge, 1))
    spans = list(zip(np.flatnonzero(steps == 1), np.flatnonzero(steps == -1)))
    if len(spans) != 2:
        return None
    proposals = []
    for (x, y), (u, v) in (spans, spans[::-1]):
        if (
            not 0.06 * width <= y - x <= 0.28 * width
            or abs((y - x) - (v - u)) > 0.02 * width
        ):
            continue
        dx = round((u + v - x - y) / 2)
        if not 0.14 * width <= abs(dx) <= 0.47 * width:
            continue
        patch = np.concatenate((a[-4:, x:y].reshape(-1, 3), b[-4:, u:v].reshape(-1, 3)))
        color = np.median(patch, axis=0)
        if np.quantile(distance(patch, color), 0.9) > 28:
            continue
        aligned = np.roll(a, dx, axis=1)
        evidence = (distance(aligned, b) < 26) & (change | np.roll(change, dx, axis=1))
        if dx > 0:
            evidence[:, :dx] = False
        else:
            evidence[:, dx:] = False
        handle = (distance(b, color) < 37) & evidence
        _, groups = cv2.connectedComponents(handle.astype(np.uint8))
        group = groups[-2, (u + v) // 2]
        if not group or (groups == group).mean() < 0.018:
            continue
        # Reject the inverse displacement on uniform backgrounds, where
        # previously hidden tabletop pixels can also match across the gap.
        body = (evidence & ~handle).astype(np.uint8)
        kernel = np.ones((3, 3), np.uint8)
        body = cv2.morphologyEx(body, cv2.MORPH_OPEN, kernel)
        body = cv2.morphologyEx(body, cv2.MORPH_CLOSE, kernel)
        if (
            np.count_nonzero(
                cv2.dilate((groups == group).astype(np.uint8), kernel) & body
            )
            < 0.05 * width
        ):
            continue
        try:
            rows = _dominant_mask(body, width, height, "uncertain_motion")
            rows, pixels = _canonical(rows, current)
            proposals.append((rows, describe_surface(rows, pixels)))
        except UnusableSilhouette:
            continue
    return proposals[0] if len(proposals) == 1 else None
