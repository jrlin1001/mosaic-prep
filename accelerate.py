"""Optional PyTorch kernels for local two-dimensional multiplex imaging.

Import torch lazily. The ordinary CPU pipeline continues to use NumPy, SciPy
and ASHLAR. Explicitly running the kernels on torch CPU enables parity tests
without a CUDA device.
"""

import math

import numpy as np


def capabilities():
    """Describe the current CUDA runtime without treating CPU as a GPU."""
    result = dict(cuda=False, name="", reason="", memory_mb=0)
    try:
        import torch

        if not torch.version.cuda:
            result["reason"] = (
                "This edition of PyTorch is CPU-only. Install a CUDA-enabled build for GPU mode."
            )
        elif not torch.cuda.is_available():
            result["reason"] = (
                "CUDA is unavailable. Check your NVIDIA device and driver, or choose CPU."
            )
        else:
            props = torch.cuda.get_device_properties(torch.cuda.current_device())
            # A visible card can still have an unsupported compute capability.
            torch.zeros(1, device="cuda").sum().item()
            result.update(
                cuda=True,
                name=props.name,
                memory_mb=int(props.total_memory // (1024**2)),
            )
    except (ImportError, OSError, RuntimeError, AssertionError) as exc:
        result["reason"] = f"Cannot initialize PyTorch CUDA ({exc}). Choose CPU."
    return result


def require_device(device):
    if device not in ("cpu", "cuda"):
        raise ValueError("Select cpu or cuda.")
    if device == "cuda":
        info = capabilities()
        if not info["cuda"]:
            raise ValueError(info["reason"])
    return device


def _tensor(a, device):
    import torch

    # The input may be a negative-stride view or a read-only TIFF map.
    a = np.require(a, dtype=np.float32, requirements=["C", "W"])
    return torch.from_numpy(a).to(device=device)


def correct_shift(raw, ff, df, frac_yx, maxval, device="cuda"):
    """Flat/dark correction and bilinear translation with nearest-edge extension."""
    import torch

    dy, dx = map(float, frac_yx)
    if not (0 <= dy <= 1 and 0 <= dx <= 1):
        raise ValueError("Pass a fractional y,x tile displacement.")
    a = _tensor(raw, device)
    if ff is not None:
        dark = _tensor(df, device) if np.ndim(df) else float(df or 0)
        a = ((a - dark) / _tensor(ff, device)).clamp_(0, float(maxval))
    # A single common subpixel shift avoids a full-sized coordinate grid.
    if dy:
        a = torch.lerp(a, torch.cat((a[:1], a[:-1]), dim=0), dy)
    if dx:
        a = torch.lerp(a, torch.cat((a[:, :1], a[:, :-1]), dim=1), dx)
    return a.cpu().numpy()


def label_sums(labels, pixels, maximum, device="cuda"):
    """Accumulate integer samples by ID with integer atomics, skipping background."""
    import torch

    ids = torch.from_numpy(
        np.require(labels, dtype=np.int64, requirements=["C", "W"])
    ).to(device)
    values = _tensor(pixels, device)
    take = ids > 0
    out = torch.zeros(maximum + 1, dtype=torch.int64, device=device)
    out.scatter_add_(0, ids[take], values[take].long())
    return out.cpu().numpy()


def _check_arrays(fixed, moving):
    if fixed.ndim != 2 or fixed.shape != moving.shape or min(fixed.shape) < 1:
        raise ValueError("Registration requires two matching nonempty 2D images.")


def _peak_shift(a, b, upsample=10):
    """Periodic correlation with a subpixel DFT restricted to the peak neighborhood."""
    import torch

    product = torch.fft.fft2(a) * torch.fft.fft2(b).conj()
    corr = torch.fft.ifft2(product).abs()
    index = int(corr.argmax().item())
    shape = a.shape
    peak = np.array(np.unravel_index(index, shape), dtype=float)
    peak -= np.where(peak > np.array(shape) // 2, shape, 0)
    if upsample > 1:
        radius = math.ceil(0.75 * upsample)
        offsets = (
            torch.arange(-radius, radius + 1, device=a.device, dtype=a.dtype) / upsample
        )
        kernels = []
        for size, p in zip(shape, peak):
            freq = torch.fft.fftfreq(size, device=a.device, dtype=a.dtype)
            kernels.append(
                torch.exp((2j * math.pi) * ((offsets + float(p))[:, None] * freq))
            )
        roi = (kernels[0] @ product @ kernels[1].T).abs()
        j = int(roi.argmax().item())
        for k, off in enumerate(np.unravel_index(j, roi.shape)):
            peak[k] += (off - radius) / upsample
        value = roi.max() / (shape[0] * shape[1])
    else:
        value = corr.max()
    peak[np.array(shape) == 1] = 0
    return peak, value


def translation(fixed, moving, device="cuda"):
    """Alignment shift to add to moving (y,x), and normalized peak magnitude."""
    import torch

    _check_arrays(fixed, moving)
    if min(fixed.shape) < 4 or not (np.ptp(fixed) > 0 and np.ptp(moving) > 0):
        return np.zeros(2), 0.0
    a, b = _tensor(fixed, device), _tensor(moving, device)
    h, w = a.shape
    window = torch.hann_window(h, periodic=False, device=device)[
        :, None
    ] * torch.hann_window(w, periodic=False, device=device)
    a = (a - a.mean()) * window
    b = (b - b.mean()) * window
    amplitude = a.norm() * b.norm()
    if not float(amplitude) > 0:
        return np.zeros(2), 0.0
    peak, value = _peak_shift(a, b)
    score = float((value / amplitude).clamp(0, 1).item())
    return peak, score


class EdgeRegistration:
    """ASHLAR edge solver adapter. ASHLAR retains its own geometry and acceptance logic."""

    def _register(self, t1, t2, min_size=0):
        if getattr(self.reader, "device", "cpu") != "cuda":
            return super()._register(t1, t2, min_size)
        box, ref, mov = self.overlap(t1, t2, min_size)
        yx = self.metadata.positions
        displacement, error = ashlar_pair(ref, mov, self.filter_sigma)
        correction = np.where(yx[t1] < yx[t2], -1, 1) * box.padding
        return displacement + correction, error


class LayerRegistration:
    """ASHLAR cross-cycle registration at the native crop spacing."""

    def register(self, t):
        if getattr(self.reader, "device", "cpu") != "cuda":
            return super().register(t)
        box, ref, mov = self.overlap(t)
        if not ref.size:
            return (0, 0), np.inf
        if np.any(box.padding):
            raise ValueError("Unexpected padding at the layer overlap.")
        displacement, error = ashlar_pair(ref, mov, self.filter_sigma)
        return tuple(displacement + box.offset_diff_frac), error


def _filter(a, k, axis, mirror=False):
    # Reflect including the edge for SciPy or excluding it for OpenCV.
    import torch
    import torch.nn.functional as F

    radius = len(k) // 2
    # Spatial axes are always last. Each optional leading field is independent.
    spatial = axis - 2
    n = a.shape[spatial]
    span = n - 1 if mirror else n
    if span == 0:
        return a * k.sum()
    indices = torch.arange(-radius, n + radius, device=a.device) % (2 * span)
    indices = torch.where(
        indices < n, indices, 2 * span - indices - (0 if mirror else 1)
    )
    expanded = torch.index_select(a, spatial, indices)
    kernel = k[:, None] if axis == 0 else k[None, :]
    filtered = F.conv2d(
        expanded.reshape(-1, 1, *expanded.shape[-2:]), kernel[None, None]
    )
    return filtered.reshape(a.shape)


def _gaussian(a, sigma, laplacian=False):
    import torch

    coords = torch.arange(-4 * sigma, 4 * sigma + 1, device=a.device, dtype=a.dtype)
    gauss = torch.exp(-0.5 * (coords / sigma) ** 2)
    gauss = gauss / gauss.sum()
    if laplacian:
        deriv = gauss * ((coords / sigma) ** 2 - 1) / (sigma * sigma)
        return _filter(_filter(a, deriv, 0), gauss, 1) + _filter(
            _filter(a, gauss, 0), deriv, 1
        )
    return _filter(_filter(a, gauss, 0, True), gauss, 1, True)


def _overlap_dot(a, b, shift):
    """Direct correlation at a non-periodic shift using order-zero interpolation."""
    fixed = []
    moving = []
    for n, d in zip(a.shape, shift):
        start = max(0, math.ceil(d))
        stop = min(n, math.floor(n - 1 + d) + 1)
        if stop <= start:
            return a.new_zeros(())
        offset = math.floor(0.5 - d)
        fixed.append(slice(start, stop))
        moving.append(slice(start + offset, stop + offset))
    return (a[tuple(fixed)] * b[tuple(moving)]).sum().abs()


def ashlar_pair(fixed, moving, sigma=1, device="cuda"):
    """GPU counterpart of ASHLAR 1.20 pair registration, specialized to sigma=1."""
    import torch

    _check_arrays(fixed, moving)
    if sigma != 1:
        raise ValueError("CUDA registration supports ASHLAR filter_sigma=1.")

    def prepare(x):
        a = _tensor(x, device)
        if x.dtype.kind == "u":
            a = a / float(np.iinfo(x.dtype).max)
        return _gaussian(a, 1, laplacian=True) * window

    h, w = fixed.shape
    window = torch.hann_window(h, periodic=False, device=device)[
        :, None
    ] * torch.hann_window(w, periodic=False, device=device)
    a, b = prepare(fixed), prepare(moving)
    shift, _ = _peak_shift(a, b)
    # Disambiguate the four periodic translations. Use the normalized
    # nonperiodic dot product to score each candidate, as in ASHLAR.
    candidates = [
        (y, x)
        for y in (shift[0] % h, shift[0] % h - h)
        for x in (shift[1] % w, shift[1] % w - w)
    ]
    scores = torch.stack([_overlap_dot(a, b, d) for d in candidates])
    scores = (scores / (a.norm() * b.norm()).clamp_min(1e-30)).cpu().numpy()
    best = int(np.argmax(scores))
    score = float(scores[best])
    return np.array(candidates[best]), -math.log(
        min(score, 1.0)
    ) if score > 0 else np.inf


def _ncc_scores(a, b):
    """Zero-mean NCC over valid placements via FFT and summed-area tables."""
    import torch
    import torch.nn.functional as F
    from scipy.fft import next_fast_len

    h, w = b.shape[-2:]
    ny, nx = a.shape[-2] - h + 1, a.shape[-1] - w + 1
    if min(ny, nx) < 1:
        raise ValueError("A registration template must fit inside its reference.")
    # Only valid placements are used, so padding to the next fast length of
    # the larger array suffices. The circular part is discarded.
    size = tuple(next_fast_len(i) for i in a.shape[-2:])
    b = b - b.mean(dim=(-2, -1), keepdim=True)

    def boxes(z):
        sat = F.pad(z.cumsum(-2).cumsum(-1), (1, 0, 1, 0))
        return (sat[..., h:, w:] - sat[..., :-h, w:]) - (
            sat[..., h:, :-w] - sat[..., :-h, :-w]
        )

    variance = boxes(a.square()) - boxes(a).square() / (h * w)
    energy = (variance * b.square().sum(dim=(-2, -1), keepdim=True)).clamp_(min=0)
    numerator = torch.fft.irfft2(
        torch.fft.rfft2(a, s=size) * torch.fft.rfft2(b, s=size).conj(), s=size
    )[..., :ny, :nx]
    return torch.where(energy > 0, numerator / energy.sqrt(), 0.0).clamp_(-1.0, 1.0)


def ncc_scores(reference, template, device="cuda"):
    """Return all valid normalized template scores for the QC ambiguity check."""
    scores = _ncc_scores(_tensor(reference, device), _tensor(template, device))
    return scores.cpu().numpy()


def _ncc_peak(a, b):
    """Find the subpixel template peak while retaining the score map on device."""
    if any(i < j for i, j in zip(a.shape, b.shape)):
        return np.zeros(2), 0.0
    scores = _ncc_scores(a, b)
    ny, nx = scores.shape
    y, x = np.unravel_index(int(scores.argmax().item()), (ny, nx))
    p = np.array([y, x], dtype=float)
    if y == 0 or x == 0 or y == ny - 1 or x == nx - 1:
        return p, 0.0
    local = scores[y - 1 : y + 2, x - 1 : x + 2].cpu().numpy()
    for k, profile in enumerate((local[:, 1], local[1, :])):
        lo, mid, hi = map(float, profile)
        denom = 2 * mid - lo - hi
        if denom > 0:
            p[k] += 0.5 * (hi - lo) / denom
    return p, float(local[1, 1])


def match_patch(patch, raw, margin, device="cuda"):
    """Register incoming tissue to a padded reference patch. Return tile top-left and NCC."""
    import torch.nn.functional as F

    if margin <= 0 or 2 * margin >= min(raw.shape):
        raise ValueError("Invalid incoming field registration margin.")
    if not np.ptp(raw):
        return np.zeros(2), 0.0

    def bandpass(z):
        f = _tensor(z, device)
        return _gaussian(f, 1) - _gaussian(f, 5)

    def reduced(z):
        padded = F.pad(z[None, None], (2, 1, 2, 1), mode="reflect")
        return F.avg_pool2d(padded, 4, 4)[0, 0]

    b = bandpass(raw)[margin:-margin, margin:-margin]
    if b.std().item() < 0.01:
        return np.zeros(2), 0.0
    a = bandpass(patch)
    start = np.zeros(2, dtype=int)
    if min(raw.shape) >= 512:
        coarse, _ = _ncc_peak(reduced(a), reduced(b))
        start = np.maximum(0, np.rint(coarse * 4).astype(int) - 8)
        iy, ix = start
        a = a[iy : iy + b.shape[0] + 16, ix : ix + b.shape[1] + 16]
    p, s = _ncc_peak(a, b)
    return p + start - margin, s


def _batch_peak(scores, first=None):
    """Refine one spatial maximum per field without synchronizing for each peak."""
    import torch

    n, h, w = scores.shape
    rows = torch.arange(n, device=scores.device)
    if first is not None:
        # A narrow refinement region at the bottom/right may have an offset
        # within a fixed-size window. Ignore the added top/left positions.
        before = (
            torch.arange(h, device=scores.device)[None, :, None]
            < first[:, 0, None, None]
        ) | (
            torch.arange(w, device=scores.device)[None, None, :]
            < first[:, 1, None, None]
        )
        scores.masked_fill_(before, -torch.inf)
    idx = scores.flatten(1).argmax(1)
    y, x = idx // w, idx % w
    pos = torch.stack((y, x), 1)
    interior = (
        (pos > (0 if first is None else first)).all(1) & (y < h - 1) & (x < w - 1)
    )
    mid = scores[rows, y, x].double()
    lo = torch.stack(
        (scores[rows, (y - 1).clamp_min(0), x], scores[rows, y, (x - 1).clamp_min(0)]),
        1,
    ).double()
    hi = torch.stack(
        (
            scores[rows, (y + 1).clamp_max(h - 1), x],
            scores[rows, y, (x + 1).clamp_max(w - 1)],
        ),
        1,
    ).double()
    den = 2 * mid[:, None] - lo - hi
    delta = torch.where((den > 0) & interior[:, None], 0.5 * (hi - lo) / den, 0.0)
    return pos + delta, torch.where(interior, mid, 0.0)


def match_patches(patches, raws, margin, device="cuda"):
    """Batched stitched-reference NCC. Each row compares only its own field pair.

    The caller bounds the batch before TIFF reads. Full-resolution arrays stay
    on the selected device through both FFT searches and subpixel refinement.
    """
    import torch
    import torch.nn.functional as F

    if (
        not len(raws)
        or len(patches) != len(raws)
        or raws[0].ndim != 2
        or patches[0].ndim != 2
    ):
        raise ValueError("Provide equally many patches and raw fields.")
    if margin <= 0 or 2 * margin >= min(raws[0].shape):
        raise ValueError("Invalid incoming field registration margin.")

    def bandpass(z):
        return _gaussian(z, 1) - _gaussian(z, 5)

    def reduced(z):
        padded = F.pad(z[:, None], (2, 1, 2, 1), mode="reflect")
        return F.avg_pool2d(padded, 4, 4)[:, 0]

    # Stack only the current group, transferring uint8/uint16 at native size.
    raw = torch.from_numpy(np.stack(raws)).to(device).float()
    valid = raw.amax((-2, -1)) != raw.amin((-2, -1))
    b = bandpass(raw)[:, margin:-margin, margin:-margin].contiguous()
    del raw
    valid &= b.std(dim=(-2, -1)) >= 0.01
    a = bandpass(torch.from_numpy(np.stack(patches)).to(device).float())
    start = 0
    first = None
    if min(raws[0].shape) >= 512:
        coarse, _ = _batch_peak(_ncc_scores(reduced(a), reduced(b)))
        desired = ((coarse * 4).round().long() - 8).clamp_min(0)
        h, w = min(a.size(1), b.size(1) + 16), min(a.size(2), b.size(2) + 16)
        start = torch.stack(
            (
                desired[:, 0].clamp_max(a.size(1) - h),
                desired[:, 1].clamp_max(a.size(2) - w),
            ),
            1,
        )
        first = desired - start
        # unfold makes a strided view; materialize just one crop per pair.
        windows = a.unfold(1, h, 1).unfold(2, w, 1)
        a = windows[torch.arange(len(raws), device=device), start[:, 0], start[:, 1]]
        del windows
    pos, score = _batch_peak(_ncc_scores(a, b), first)
    result = torch.cat((pos + start - margin, score[:, None]), dim=1)
    # A single host synchronization for all positions and scores.
    return torch.where(valid[:, None], result, 0.0).cpu().numpy()
