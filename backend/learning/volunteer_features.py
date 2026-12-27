"""One selected volunteer only. Callers must check consent and revocation.
No profile store, lookup by identity or authentication.
"""


def _roll(patch):
    """Estimate modest roll from the current patch alone, before comparison.

    Reject unstable or asymmetric evidence. Neither a template nor a person's
    label participates in the choice of orientation.
    """
    import cv2
    import numpy as np

    gray = cv2.resize(patch, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    detail = gray - cv2.GaussianBlur(gray, (0, 0), 3)

    def score(angle):
        sample = cv2.warpAffine(
            detail, cv2.getRotationMatrix2D((31.5, 31.5), angle, 1), (64, 64)
        )
        left = sample[12:51, 11:29]
        best = 0.0
        for center in range(28, 37):
            right = sample[12:51, 2 * center - 29 : 2 * center - 11][:, ::-1]
            best = max(
                best,
                float((left * right).sum())
                / max(1.0, float(np.linalg.norm(left) * np.linalg.norm(right))),
            )
        return best

    scores = {angle: score(angle) for angle in range(-18, 19, 2)}
    best = max(scores, key=scores.get)
    if 4 <= abs(best) <= 16 and scores[best] > 0.75 and scores[best] - scores[0] > 0.15:
        return best
    return 0


def face_patch(image):
    import cv2

    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    faces = detector.detectMultiScale(image, 1.1, 5, minSize=(72, 72))
    if len(faces) != 1:
        raise ValueError("One face required")
    x, y, w, h = faces[0]
    patch = image[y : y + h, x : x + w]
    angle = _roll(patch)
    if not angle:
        return patch
    height, width = image.shape
    upright = cv2.warpAffine(
        image,
        cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1),
        (width, height),
        borderMode=cv2.BORDER_REPLICATE,
    )
    found = detector.detectMultiScale(upright, 1.1, 5, minSize=(72, 72))
    if len(found) != 1:
        raise ValueError("Unstable face region")
    a, b, c, d = found[0]
    if (
        abs(c - w) > 0.2 * w
        or abs(d - h) > 0.2 * h
        or abs(a - x) > 0.25 * w
        or abs(b - y) > 0.25 * h
    ):
        raise ValueError("Unstable face region")
    return upright[b : b + d, a : a + c]


def _face(raw, detect):
    import cv2
    import numpy as np

    if len(raw) != 240 * 240:
        raise ValueError("Invalid frame")
    patch = detect(np.frombuffer(raw, np.uint8).reshape((240, 240)))
    if patch.std() < 15:
        raise ValueError("Poor contrast")
    small = cv2.resize(cv2.equalizeHist(patch), (32, 32), interpolation=cv2.INTER_AREA)
    # Low spatial frequencies of the detected face, excluding illumination.
    return cv2.dct(small.astype(np.float32))[:12, :12].ravel()[1:]


def _voice(raw, version, require_speech):
    import numpy as np

    if not 48000 <= len(raw) <= 96000 or len(raw) % 2:
        raise ValueError("Invalid sample")
    signal = np.frombuffer(raw, "<i2").astype(float) / 32768
    frames = np.lib.stride_tricks.sliding_window_view(signal, 400)[::160]
    frames = frames[frames.std(axis=1) > 0.008]
    if len(frames) < 70:
        raise ValueError("Too little speech")
    power = abs(np.fft.rfft(frames * np.hanning(400), 512)) ** 2
    hz = np.geomspace(780, 8300, 28) - 700
    bins = np.fft.rfftfreq(512, 1 / 16000)
    slopes = bins[None, :] - hz[:, None]
    filters = np.maximum(
        0,
        np.minimum(
            slopes[:-2] / np.diff(hz)[:-1, None], -slopes[2:] / np.diff(hz)[1:, None]
        ),
    )
    mel = power @ filters.T
    if require_speech:
        # A sine wave is a valid tone experiment, never a private speaker reference.
        if (
            np.mean(abs(signal) > 0.995) > 0.01
            or np.median((power > 0.02 * power.max(axis=1, keepdims=True)).sum(axis=1))
            < 6
            or np.median((mel > 0.02 * mel.max(axis=1, keepdims=True)).sum(axis=1)) < 3
        ):
            raise ValueError("Clipping or narrow-band signal")
    # Keep old encrypted templates in their original feature space.
    # A relative floor limits amplification of low-energy noisy bands.
    logmel = (
        np.log(1e-6 + mel)
        if version == 1
        else np.log(
            np.maximum(mel, np.maximum(mel.max(axis=1, keepdims=True) * 0.001, 1e-8))
        )
    )
    cosine = np.cos(np.pi * (np.arange(26)[:, None] + 0.5) * np.arange(2, 15) / 26)
    features = logmel @ cosine
    # Pool spectral envelope and variation across voiced frames. An utterance
    # can use the same timbre with different phonemes in a different order.
    envelope = np.concatenate([features.mean(axis=0), features.std(axis=0)])
    # Periodicity adds a separate cue when vowel envelopes are close. Use
    # a smoothed distribution of voiced periods, not a single pitch decision.
    corr = np.fft.irfft(power, axis=1)
    peak = corr[:, 40:201].argmax(axis=1) + 40
    periodic = corr[np.arange(len(peak)), peak] > 0.35 * corr[:, 0]
    if periodic.sum() < len(frames) // 3:
        raise ValueError("Insufficient periodic signal")
    distance = np.log(peak[periodic, None] / np.geomspace(40, 200, 24))
    periods = np.exp(-0.5 * (distance / 0.16) ** 2).mean(axis=0)
    return np.concatenate(
        [envelope, 0.4 * np.linalg.norm(envelope) * periods / np.linalg.norm(periods)]
    )


def descriptor(mode, raw, *, version=2, require_speech=True, detect=face_patch):
    import numpy as np

    if mode not in ("face", "voice") or version not in (1, 2):
        raise ValueError("Unknown format")
    sample = (
        _face(raw, detect) if mode == "face" else _voice(raw, version, require_speech)
    )
    norm = np.linalg.norm(sample)
    if not np.isfinite(norm) or norm < 1e-5:
        raise ValueError("Insufficient signal")
    sample /= norm
    return sample


def resemblance(mode, views, sample):
    import numpy as np

    scores = [np.dot(view, sample) for view in views]
    threshold = 0.94 if mode == "face" else 0.96
    if max(scores) >= threshold and min(scores) >= threshold - 0.06:
        return "similar"
    return "uncertain" if max(scores) >= threshold - 0.06 else "unknown"
