"""CPU registration of RGB histology or grayscale IF to a DNA thumbnail.

Coordinates are (x, y) at pixel centers. A maps moving to fixed. For fixed p
the moving source is inv(A) @ (p + d(p)). d is bilinearly interpolated on a
regular grid spanning fixed pixel centers. Its Lipschitz bound is <1, so the
reverse direction has a unique solution. Never apply this map to full-size
pixel coordinates without accounting for both thumbnail scales.
"""

import itertools
import math

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates

MODES = ("rigid", "similarity", "affine", "deformable")
MAX_SLOPE = 0.6


def nuclear_proxy(image):
    """Return an 8-bit structural proxy, not a stain concentration estimate."""
    a = np.asarray(image)
    if (
        a.ndim not in (2, 3)
        or (a.ndim == 3 and a.shape[2] != 3)
        or min(a.shape[:2]) < 24
        or max(a.shape[:2]) > 2048
        or a.dtype.kind not in "iuf"
        or not np.isfinite(a).all()
    ):
        raise ValueError("Use a finite 24–2048 pixel grayscale or RGB thumbnail.")
    a = a.astype(np.float32)
    if a.ndim == 3:
        # White-referenced absorbance with an emphasis on blue/purple nuclei.
        # Suppress the blue contribution from brown chromogen.
        white = np.percentile(a, 99.9, axis=(0, 1)).astype(np.float32)
        rgb = np.clip(a / np.maximum(white, 1e-8), 1 / 255, 1)
        r, g, b = cv2.split(-np.log(rgb))
        a = np.maximum(0, 0.8 * r + 0.2 * g - 0.28 * b)
    lo, hi = np.percentile(a, [0.1, 99.9])
    if hi <= lo:
        lo, hi = float(a.min()), float(a.max())
    if not hi > lo:
        raise ValueError("No image contrast. Choose a DNA marker and a stained region.")
    return np.rint(255 * np.clip((a - lo) / (hi - lo), 0, 1)).astype(np.uint8)


def _detail(proxy):
    smooth = cv2.GaussianBlur(proxy.astype(np.float32), (0, 0), 0.85)
    return smooth - cv2.GaussianBlur(smooth, (0, 0), 5.5)


def _affine(m, xy):
    return xy @ m[:2, :2].T + m[:2, 2]


def _check_grid(field, shape):
    h, w = shape
    if (
        field.ndim != 3
        or field.shape[2] != 2
        or min(field.shape[:2]) < 2
        or min(h, w) < 2
    ):
        raise ValueError("Invalid displacement grid.")
    # Upper bound on the spectral norm of every bilinear cell's derivative.
    by, bx = [
        np.linalg.norm(np.diff(field, axis=k), axis=-1).max()
        * (field.shape[k] - 1)
        / (n - 1)
        for k, n in enumerate((h, w))
    ]
    return math.hypot(by, bx)


def map_points(result, points, inverse=False):
    """Transform (...,2) points. Set inverse=True to map fixed to moving."""
    xy = np.asarray(points, dtype=np.float64)
    m = np.asarray(result["matrix"], dtype=np.float64)
    if xy.shape[-1:] != (2,) or not np.isfinite(xy).all():
        raise ValueError("Expected finite x,y coordinate pairs.")
    if (
        m.shape != (3, 3)
        or not np.isfinite(m).all()
        or not np.allclose(m[2], [0, 0, 1])
        or abs(np.linalg.det(m)) < 1e-12
    ):
        raise ValueError("Invalid affine transformation.")
    field = result.get("displacement")
    if field is None or xy.size == 0:
        return _affine(np.linalg.inv(m) if inverse else m, xy)
    field = np.asarray(field, dtype=np.float64)
    h, w = result["fixed_shape"]
    if (
        not _check_grid(field, (h, w)) <= MAX_SLOPE + 1e-7
        or not np.isfinite(field).all()
    ):
        raise ValueError("The displacement grid could fold the image.")
    gy, gx = (field.shape[0] - 1) / (h - 1), (field.shape[1] - 1) / (w - 1)

    def sample(p):
        flat = p.reshape(-1, 2)
        coords = [flat[:, 1] * gy, flat[:, 0] * gx]
        return np.column_stack(
            [
                map_coordinates(field[:, :, k], coords, order=1, mode="nearest")
                for k in range(2)
            ]
        ).reshape(p.shape)

    if inverse:
        return _affine(np.linalg.inv(m), xy + sample(xy))
    q = _affine(m, xy)
    p = q
    for _ in range(40):
        updated = q - sample(p)
        if np.max(np.abs(updated - p)) < 1e-7:
            return updated
        p = updated
    raise ValueError("Unable to invert local displacements.")


def warp(result, moving, labels=False):
    """Render a thumbnail on the fixed grid, using nearest neighbors for IDs."""
    a = np.asarray(moving)
    h, w = result["fixed_shape"]
    if (
        list(a.shape[:2]) != list(result["moving_shape"])
        or a.ndim not in (2, 3)
        or not 0 < max(h, w) <= 2048
        or min(h, w) < 1
    ):
        raise ValueError("Check thumbnail dimensions against the saved transform.")
    out = np.zeros((h, w) + a.shape[2:], a.dtype)
    for y in range(0, h, 128):
        dest = out[y : y + 128]
        xx, yy = np.meshgrid(np.arange(w), np.arange(y, y + len(dest)))
        source = map_points(result, np.stack((xx, yy), axis=-1), inverse=True)
        if labels:
            x0, y0 = np.floor(source + 0.5).astype(np.int64).transpose(2, 0, 1)
            inside = (x0 >= 0) & (y0 >= 0) & (x0 < a.shape[1]) & (y0 < a.shape[0])
            dest[inside] = a[y0[inside], x0[inside]]
        else:
            dest[:] = cv2.remap(a, source.astype(np.float32), None, cv2.INTER_LINEAR)
    return out


def _fit(src, dst, mode, scale):
    # Fit all manually accepted pairs. For automatic matches use RANSAC inliers.
    m = np.eye(3)
    p, q = src.mean(0), dst.mean(0)
    x, y = src - p, dst - q
    if mode in ("rigid", "similarity"):
        if np.sum(x * x) < 1e-9 or np.sum(y * y) < 1e-9:
            raise ValueError("Use distinct landmark pairs.")
        u, s, vt = np.linalg.svd(y.T @ x)
        sign = np.sign(np.linalg.det(u @ vt))
        factor = scale if mode == "rigid" else (s[0] + sign * s[1]) / np.sum(x * x)
        m[:2, :2] = factor * u @ np.diag([1, sign]) @ vt
    else:
        if any(np.linalg.cond(a) > 1e4 or np.linalg.matrix_rank(a) < 2 for a in (x, y)):
            raise ValueError(
                "Affine registration needs noncollinear landmarks on each image."
            )
        m[:2, :2] = np.linalg.lstsq(x, y, rcond=None)[0].T
    m[:2, 2] = q - m[:2, :2] @ p
    if np.linalg.det(m) <= 1e-8 or np.linalg.cond(m[:2, :2]) > 4:
        raise ValueError(
            "Landmarks imply a reflection or severe distortion. Check pairing and orientation."
        )
    return m


def _manual(points, shape):
    a = np.asarray(points, dtype=float)
    if (
        a.ndim != 2
        or a.shape[1] != 2
        or not np.isfinite(a).all()
        or np.any(a < 0)
        or np.any(a >= shape[::-1])
        or len(np.unique(a, axis=0)) != len(a)
    ):
        raise ValueError("Use distinct, finite landmark pairs inside both images.")
    return a


def _features(gray):
    detector = cv2.SIFT_create(
        nfeatures=1800, contrastThreshold=0.012, enable_precise_upscale=True
    )
    kp, desc = detector.detectAndCompute(gray, None)
    return np.array([p.pt for p in kp]), desc


def _matches(moving, fixed):
    a, desc = moving
    b, ref = fixed
    if min(len(a), len(b)) < 6:
        return None
    bf = cv2.BFMatcher()
    reverse = {m.queryIdx: m.trainIdx for m in bf.match(ref, desc)}
    found = []
    used = set()
    for r, s in bf.knnMatch(desc, ref, k=2):
        if r.distance < 0.80 * s.distance and reverse[r.trainIdx] == r.queryIdx:
            key = tuple(a[r.queryIdx].round())
            if key not in used:
                used.add(key)
                found.append((r.queryIdx, r.trainIdx))
    if len(found) < 6:
        return None
    src, dst = np.asarray(found).T
    return a[src], b[dst]


def _models(matches, mode, scale):
    if matches is None:
        return
    src, dst = matches
    candidates = ["similarity" if mode != "rigid" else "rigid"]
    if mode in ("affine", "deformable"):
        candidates.append("affine")
    for kind in candidates:
        fit = cv2.estimateAffine2D if kind == "affine" else cv2.estimateAffinePartial2D
        _, flag = fit(
            src,
            dst,
            method=cv2.RANSAC,
            ransacReprojThreshold=3.5,
            maxIters=3000,
            confidence=0.995,
        )
        if flag is None:
            continue
        use = flag.ravel().astype(bool)
        if use.sum() < 6 or use.mean() < 0.16:
            continue
        a, b = src[use], dst[use]
        try:
            m = _fit(a, b, kind, scale)
        except ValueError:
            continue
        factors = np.linalg.svd(m[:2, :2], compute_uv=False)
        if (
            factors.max() > 3 * scale
            or factors.min() < scale / 3
            or np.median(np.linalg.norm(_affine(m, a) - b, axis=1)) > 4
        ):
            continue
        yield m, a, b, "SIFT + RANSAC " + kind


def _correlation(a, b, valid):
    if valid.sum() < 64:
        return 0.0
    a, b = a[valid], b[valid]
    a -= a.mean()
    b -= b.mean()
    norm = math.sqrt(float(np.sum(a * a)) * float(np.sum(b * b)))
    return float(np.clip(np.sum(a * b) / norm, -1, 1)) if norm > 1e-4 else 0.0


def _aligned(a, b, m):
    h, w = a.shape
    aligned = cv2.warpAffine(b, m[:2], (w, h))
    valid = cv2.warpAffine(
        np.ones(b.shape, np.uint8), m[:2], (w, h), flags=cv2.INTER_NEAREST
    )
    valid = cv2.erode(valid, np.ones((5, 5), np.uint8)).astype(bool)
    rho = _correlation(a, aligned, valid)
    coverage = valid.sum() / min(a.size, b.size * np.linalg.det(m))
    return rho, float(coverage), aligned, valid


def _phase(a, b, scale):
    h, w = a.shape
    for k in (0, 1, 2, 3):
        m = np.eye(3)
        m[:2] = cv2.getRotationMatrix2D((0, 0), 90 * k, scale)
        m[:2, 2] = (np.array([w, h]) - 1) / 2 - m[:2, :2] @ (
            (np.array(b.shape[::-1]) - 1) / 2
        )
        initial = cv2.warpAffine(b, m[:2], (w, h))
        delta, response = cv2.phaseCorrelate(initial, a)
        if response < 0.07 or not np.isfinite(delta).all():
            continue
        # OpenCV pads to optimal DFT dimensions, then reports a half-pixel
        # center offset along odd-length axes.
        m[:2, 2] += np.asarray(delta) - 0.5 * np.array(
            [cv2.getOptimalDFTSize(n) % 2 for n in (w, h)]
        )
        empty = np.empty((0, 2))
        yield m, empty, empty, "phase correlation"


def _auto(fixed, moving, a, b, mode, scale, invertible):
    kp = _features(fixed)
    best = None

    def consider(items, sign):
        nonlocal best
        for m, src, dst, method in items:
            score, coverage, _, _ = _aligned(a, b * sign, m)
            threshold = 0.14 if len(src) else 0.32
            if score < threshold or coverage < 0.2:
                continue
            if best is None or score > best[0]:
                best = score, m, src, dst, method, sign

    for sign in [1, -1] if invertible else [1]:
        image = moving if sign == 1 else 255 - moving
        matches = _matches(_features(image), kp)
        consider(_models(matches, mode, scale), sign)
        if best is None or best[0] < 0.45:
            consider(_phase(a, b * sign, scale), sign)
        if best is not None and best[0] >= 0.45:
            break
    if best is None:
        raise ValueError(
            "No reliable automatic alignment. Check pixel sizes and add corresponding landmarks."
        )
    return best[1:]


def _local_grid(a, b, valid, m, src, dst, manual):
    h, w = a.shape
    spacing = int(np.clip(min(h, w) / 8, 18, 52))
    radius = min(18, int(0.38 * spacing))
    half = int(spacing * 0.60)
    a_std = 0.08 * float(a.std())
    ny, nx = [min(49, math.ceil(n / spacing) + 1) for n in a.shape]
    weights = np.zeros((ny, nx))
    field = np.zeros((ny, nx, 2))
    for j, yy in enumerate(np.linspace(0, h - 1, ny)):
        for i, xx in enumerate(np.linspace(0, w - 1, nx)):
            y, x = round(yy), round(xx)
            y0, y1 = max(radius, y - half), min(h - radius, y + half + 1)
            x0, x1 = max(radius, x - half), min(w - radius, x + half + 1)
            if min(y1 - y0, x1 - x0) < 14 or valid[y0:y1, x0:x1].mean() < 0.95:
                continue
            core = a[y0:y1, x0:x1]
            if core.std() < max(0.25, a_std):
                continue
            search = b[y0 - radius : y1 + radius, x0 - radius : x1 + radius]
            response = cv2.matchTemplate(search, core, cv2.TM_CCOEFF_NORMED)
            _, peak, _, (px, py) = cv2.minMaxLoc(response)
            if peak < 0.28 or 0 in (px, py) or 2 * radius in (px, py):
                continue
            region = valid[
                y0 + py - radius : y1 + py - radius, x0 + px - radius : x1 + px - radius
            ]
            if region.mean() < 0.98:
                continue

            def sub(left, right, peak=peak):
                return float(
                    np.clip(
                        0.5 * (right - left) / max(2 * peak - right - left, 1e-5),
                        -0.5,
                        0.5,
                    )
                )

            dx = px - radius + sub(response[py, px - 1], response[py, px + 1])
            dy = py - radius + sub(response[py - 1, px], response[py + 1, px])
            weights[j, i] = peak**2
            field[j, i] = [dx, dy]
    field *= weights[:, :, None]
    if manual:
        for (x, y), d in zip(dst, _affine(m, src) - dst):
            xx = x * (nx - 1) / (w - 1)
            yy = y * (ny - 1) / (h - 1)
            i, j = min(nx - 2, int(xx)), min(ny - 2, int(yy))
            for p in (i, i + 1):
                for q in (j, j + 1):
                    weight = 5 * max(0, 1 - abs(p - xx)) * max(0, 1 - abs(q - yy))
                    weights[q, p] += weight
                    field[q, p] += weight * d
    if np.count_nonzero(weights) < 4:
        return None
    field = gaussian_filter(field, (0.72, 0.72, 0)) / (
        gaussian_filter(weights, 0.72)[:, :, None] + 0.05
    )
    # Bound offsets and slope, including across low-information gaps.
    bound = max(
        1,
        np.linalg.norm(field, axis=2).max() / radius,
        _check_grid(field, a.shape) / MAX_SLOPE,
    )
    return (field / bound).tolist()


def _confidence(a, b, valid):
    ys, xs = [
        np.linspace(0, n, 1 + min(12, max(1, n // 48)), dtype=int) for n in a.shape
    ]
    rows = []
    for y0, y1 in itertools.pairwise(ys):
        row = []
        for x0, x1 in itertools.pairwise(xs):
            box = np.s_[y0:y1, x0:x1]
            score = (
                _correlation(a[box], b[box], valid[box])
                if valid[box].mean() >= 0.25
                else 0.0
            )
            row.append(round(max(0.0, score), 5))
        rows.append(row)
    return rows


def register(
    fixed,
    moving,
    *,
    mode="affine",
    fixed_points=None,
    moving_points=None,
    scale=1.0,
    log=print,
):
    """Fit a moving thumbnail to fixed DNA and return a JSON-safe transform.

    scale is the moving/fixed thumbnail pixel-size ratio. Automatic tracking
    tries robust feature matches, then a calibrated translation at quarter
    turns. Manual input provides corresponding landmarks in each thumbnail.
    """
    if mode not in MODES or type(scale) not in (int, float) or not 0 < scale < 1e4:
        raise ValueError("Choose a supported mode and positive pixel-size ratio.")
    if np.ndim(fixed) != 2:
        raise ValueError("The fixed image must be a single DNA channel.")
    log("multimodal", "Extracting nuclear texture")
    fa, mb = nuclear_proxy(fixed), nuclear_proxy(moving)
    a, b = _detail(fa), _detail(mb)
    invertible = np.ndim(moving) == 2
    manual = any(
        p is not None and np.size(p) > 0 for p in (moving_points, fixed_points)
    )
    warnings = []
    if manual:
        src = _manual(moving_points, b.shape)
        dst = _manual(fixed_points, a.shape)
        minimum = 2 if mode in ("rigid", "similarity") else 3
        if len(src) != len(dst) or len(src) < minimum or len(src) > 256:
            raise ValueError(f"Choose {minimum}–256 corresponding landmark pairs.")
        m = _fit(src, dst, mode, scale)
        method = "manual " + ("affine" if mode == "deformable" else mode)
        sign = -1 if invertible and _aligned(a, b, m)[0] < 0 else 1
    else:
        log("multimodal", "Matching structural landmarks")
        m, src, dst, method, sign = _auto(fa, mb, a, b, mode, scale, invertible)
        if method == "phase correlation":
            warnings.append(
                "Used translation and quarter-turn fallback. Inspect alignment and add landmarks if needed."
            )
        elif mode in ("affine", "deformable") and method.endswith("similarity"):
            warnings.append(
                "A similarity transform gave the strongest supported initial fit."
            )
    b = b * sign
    score, coverage, aligned, valid = _aligned(a, b, m)
    if coverage < 0.015 or valid.sum() < 64:
        raise ValueError("Insufficient image overlap. Check the landmarks.")
    result = {
        "mode": mode,
        "method": method,
        "matrix": m.tolist(),
        "fixed_shape": list(a.shape),
        "moving_shape": list(b.shape),
        "fixed_points": dst.tolist(),
        "moving_points": src.tolist(),
        "scale": float(scale),
        "inverted": sign < 0,
        "displacement": None,
        "warnings": warnings,
        "affine_score": score,
    }
    if mode == "deformable":
        log("multimodal", "Estimating bounded local corrections")
        grid = _local_grid(a, aligned, valid, m, src, dst, manual)
        if grid is not None:
            result["displacement"] = grid
            adjusted = warp(result, b)
            support = warp(result, np.ones(b.shape, np.uint8), labels=True).astype(bool)
            support = cv2.erode(
                support.astype(np.uint8), np.ones((5, 5), np.uint8)
            ).astype(bool)
            trial = _correlation(a, adjusted, support)
            if trial > score + 0.001 and support.sum() >= 0.90 * valid.sum():
                score, aligned, valid = trial, adjusted, support
            else:
                result["displacement"] = None
        if result["displacement"] is None:
            warnings.append(
                "No supported improvement from local refinement. Kept the global fit."
            )
    if score < 0.3:
        warnings.append(
            "Low structural agreement. Check tissue, contrast and individual landmarks before transferring data."
        )
    if valid.mean() < 0.5:
        warnings.append("The moving image covers less than half the fixed canvas.")
    errors = np.linalg.norm(map_points(result, src) - dst, axis=1)
    rms = float(np.sqrt(np.mean(errors**2))) if len(errors) else None
    if rms is not None and rms > 5:
        warnings.append("Large landmark residuals. Review paired points.")
    result.update(
        score=score,
        confidence=_confidence(a, aligned, valid),
        overlap_fraction=float(valid.mean()),
        landmark_rms_px=rms,
    )
    return result
