"""Grid TIFF support and accelerated adapters for ASHLAR 1.20 and BaSiCPy 2."""

import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import networkx as nx
import numpy as np
import tifffile as tf
from scipy.spatial import cKDTree

if not os.environ.get("JAVA_HOME"):
    try:
        import jdk4py

        os.environ["JAVA_HOME"] = str(jdk4py.JAVA_HOME)
    except ImportError:
        if shutil.which("java"):
            os.environ["JAVA_HOME"] = str(
                Path(shutil.which("java")).resolve().parents[1]
            )
from ashlar import reg, thumbnail
from accelerate import EdgeRegistration, LayerRegistration


def neighbors(positions, size):
    # Match ASHLAR's strict L1 inequalities, including its one-pixel allowance.
    limit = float(max(size) + 1)
    pairs = cKDTree(positions).query_pairs(limit, p=1, output_type="ndarray")
    d = np.abs(positions[pairs[:, 0]] - positions[pairs[:, 1]]).sum(1)
    pairs = pairs[(d > 0) & (d < limit)]
    g = nx.Graph()
    g.add_edges_from(sorted(map(tuple, pairs.tolist())))
    g.add_nodes_from(range(len(positions)))
    return g


class FastEdge(EdgeRegistration, reg.EdgeAligner):
    def register_all(self):
        # Schedule distinct pairs, then let ASHLAR apply its own rejection rules.
        self._neighbors_graph = self.neighbors_graph
        edges = list(self.neighbors_graph.edges)

        def solve(edge):
            # Each worker owns a result cache. Share the read-only input reader.
            from copy import copy

            worker = copy(self)
            worker._cache = {}
            worker.register_pair(*edge)
            return worker._cache

        with ThreadPoolExecutor(self.workers) as pool:
            for cache in pool.map(solve, edges):
                self._cache.update(cache)
        super().register_all()


class FastLayer(LayerRegistration, reg.LayerAligner):
    def coarse_align(self):
        ref = self.reference_aligner
        self.cycle_offset = thumbnail.calculate_cycle_offset(
            ref.reader, self.reader, scale=ref.reader.thumbnail_scale
        )
        self.pair(self.metadata.positions + self.cycle_offset)
        mode = getattr(self, "rotation_mode", "off")
        if mode == "off":
            return
        from cycle_rotation import check, rotate, centers

        self.rotation = check(self)
        if mode == "auto" and self.rotation["status"] == "detected":
            angle = self.rotation["angle_deg"]
            self.reader.thumbnail = rotate(self.reader.thumbnail, angle)
            self.cycle_offset = thumbnail.calculate_cycle_offset(
                ref.reader, self.reader, scale=ref.reader.thumbnail_scale
            )
            self.reader.angle = angle
            self.reader.cached.cache_clear()
            self.pair(centers(self, angle, self.cycle_offset))
            self.rotation.update(applied_deg=angle, status="corrected")
        else:
            self.pair(self.metadata.positions + self.cycle_offset)

    def pair(self, positions):
        ref = self.reference_aligner
        self.corrected_nominal_positions = positions
        pos = ref.metadata.positions
        tree = cKDTree(pos)
        dist, inds = tree.query(self.corrected_nominal_positions, k=2)
        idx = inds[:, 0].copy()
        # np.argmin selects the first source tile in exact ties.
        for i in np.flatnonzero(dist[:, 0] == dist[:, 1]):
            idx[i] = np.argmin(
                ((pos - self.corrected_nominal_positions[i]) ** 2).sum(1)
            )
        self.reference_idx = idx
        self.reference_positions = pos[idx]
        self.reference_aligner_positions = ref.positions[idx]

    def register_all(self):
        with ThreadPoolExecutor(self.workers) as pool:
            results = list(pool.map(self.register, range(self.metadata.num_images)))
        self.shifts, self.errors = map(np.array, zip(*results))


from pixels import plane
from prep_io import ordered_map


DARK_WARNING = (
    "BaSiCPy dark-field estimates can be unstable. Inspect the fitted profiles "
    "and corrected images against raw data and any measured controls."
)


def fit_profile(group, channel, count, device, *, dark_path=None):
    """Fit flat field alone by default. A dark path opts into joint estimation."""
    files = group["files"]
    import torch
    import torch.nn.functional as F
    from basicpy import BaSiC

    class BatchBasic(BaSiC):
        def _resize(self, Im, target_shape, method="bilinear"):
            if not isinstance(Im, np.ndarray) or Im.ndim != 4 or method != "bilinear":
                return super()._resize(Im, target_shape, method)
            size = target_shape[-2:]
            out = torch.empty(target_shape, dtype=torch.float32, device=self.device)
            step = max(1, (32 * 1024 * 1024) // (4 * np.prod(Im.shape[1:])))
            for i in range(0, len(Im), step):
                x = torch.from_numpy(Im[i : i + step].astype("float32", copy=False)).to(
                    self.device
                )
                out[i : i + step] = F.interpolate(
                    x, size, mode="bilinear", align_corners=True, antialias=True
                )
            return out

    if len(files) < 4:
        raise ValueError("Use four or more tiles for fitting, or turn correction off.")
    idx = np.linspace(0, len(files) - 1, min(len(files), count), dtype=int)
    # Each reader owns its TIFF handle. Fill a single stack in sample order.
    sample = np.empty((len(idx), *group["size"]), dtype=group["dtype"])
    for j, raw in enumerate(ordered_map(lambda i: plane(group, i, channel), idx)):
        sample[j] = raw
    if not sample.any():
        raise ValueError("Blank channel. Check markers or disable correction.")
    fit = BatchBasic(
        device=device, working_size=64, get_darkfield=dark_path is not None
    )
    fit.fit(sample)
    flat = fit.flatfield
    if not np.all(np.isfinite(flat)) or flat.min() < 0.05:
        raise ValueError(
            "Unstable flat-field profile. Inspect inputs or disable correction."
        )
    if dark_path is not None:
        dark = np.asarray(fit.darkfield, dtype=np.float32)
        if (
            dark.shape != tuple(group["size"])
            or not np.isfinite(dark).all()
            or np.abs(dark).max() > np.iinfo(group["dtype"]).max
        ):
            raise ValueError(
                "Unstable dark-field profile. Inspect inputs or disable dark-field fitting."
            )
        tf.imwrite(dark_path, dark)
    return flat, idx.tolist(), bool(fit._converge_flag)


class Grid(reg.Metadata):
    def __init__(self, group, cfg):
        self._positions = (
            np.asarray(group["stage"]) / cfg["pixel"]
            if group["stage"]
            else np.asarray(group["rc"], float)
            * np.rint(np.array(group["size"]) * (1 - cfg["overlap"] / 100))
        )
        self._size = np.array(group["size"])
        self._num_images = len(group["files"])
        self.num_channels = len(group["names"])
        self.pixel_size = cfg["pixel"]
        self.pixel_dtype = np.dtype(group["dtype"])

    _num_images = num_channels = pixel_size = pixel_dtype = None


class Reader(reg.Reader):
    def __init__(self, group, cfg):
        self.device = cfg.get("device", "cpu")
        self.metadata = Grid(group, cfg)
        self.files = group["files"]
        self.group = group
        self.anchor = cfg["anchor"]
        self.angle = 0.0
        capacity = max(
            2,
            int(
                192
                * 1024**2
                / (self.metadata.size.prod() * self.metadata.pixel_dtype.itemsize)
            ),
        )
        self.cached = lru_cache(maxsize=capacity)(self.load)

    def load(self, series, c):
        img = plane(self.group, series, c)
        if self.angle:
            from cycle_rotation import rotate

            return rotate(img, self.angle)
        return img

    def read(self, series, c):
        return self.cached(series, c) if c == self.anchor else self.load(series, c)


def align(groups, cfg, folder, log, parent=None, *, moving_anchor=None):
    ref = None
    shape = None
    audit = []
    start = 0
    if parent:
        import copy

        from sklearn.linear_model import LinearRegression

        start = len(parent.groups)
        shape = [parent.h, parent.w]
        audit = copy.deepcopy(parent.meta["alignment"])
        entry = audit[0]
        reader = Reader(groups[0], cfg)
        ref = FastEdge(
            reader,
            channel=cfg["anchor"],
            max_shift=cfg["shift"],
            filter_sigma=1,
            do_make_thumbnail=True,
        )
        ref.reader = reader
        ref.workers = cfg["workers"]
        if "affine" in entry:
            log("align", "Restoring the original reference geometry")
            ref.positions = parent.positions[0].copy()
            ref.lr = LinearRegression()
            ref.lr.coef_ = np.asarray(entry["affine"][0])
            ref.lr.intercept_ = np.asarray(entry["affine"][1])
            ref.lr.n_features_in_ = 2
            ref.make_thumbnail()
        else:
            log("align", "Verifying legacy reference geometry")
            ref._neighbors_graph = neighbors(
                reader.metadata.positions, reader.metadata.size
            )
            ref.run()
            if not np.allclose(ref.positions, parent.positions[0], rtol=0, atol=1e-6):
                raise ValueError("Legacy reference positions could not be reproduced.")
            entry["affine"] = [ref.lr.coef_.tolist(), ref.lr.intercept_.tolist()]
            ref.positions = parent.positions[0].copy()
    fit_dark = cfg.get("fit_dark", False)
    if fit_dark:
        log("warning", DARK_WARNING)
    for j, group in enumerate(groups[start:], start=start):
        records = []
        tag = f"Cycle {j + 1}"
        if cfg["correction"] == "fit":
            import torch

            torch.set_num_threads(min(4, cfg["workers"]))
            for i, name in enumerate(group["names"]):
                log("correct", f"{tag} · fitting {name}")
                base = f"flat_{j + 1:02d}_{i + 1:02d}"
                flat, idx, converged = fit_profile(
                    group,
                    i,
                    cfg["samples"],
                    cfg["device"],
                    dark_path=folder / (base + "_dark.tif") if fit_dark else None,
                )
                tf.imwrite(folder / (base + ".tif"), flat)
                records.append(
                    dict(
                        marker=name,
                        sample_indices=idx,
                        converged=converged,
                        fit_dark=fit_dark,
                    )
                )

                if not converged:
                    log(
                        "warning",
                        f"{tag} · {name} fit reached its iteration limit. Inspect the profile.",
                    )
        # A later panel can move the DNA marker without changing the fixed
        # reference reader or the channel order of any acquisition.
        anchor = (
            moving_anchor if parent and moving_anchor is not None else cfg["anchor"]
        )
        reader = Reader(group, {**cfg, "anchor": anchor})
        log("align", f"{tag} · registering {len(reader.files)} tiles")
        params = dict(channel=anchor, max_shift=cfg["shift"], filter_sigma=1)
        info = dict(cycle=j + 1, files=list(map(str, reader.files)), profiles=records)
        if anchor != cfg["anchor"]:
            info["anchor"] = anchor
        if ref is None:
            a = FastEdge(reader, do_make_thumbnail=len(groups) > 1, **params)
            # Bypass the unbounded ASHLAR cache in favor of our bounded reader.
            a.reader = reader
            a.workers = cfg["workers"]
            a._neighbors_graph = neighbors(
                reader.metadata.positions, reader.metadata.size
            )
            if not nx.is_connected(a.neighbors_graph):
                raise ValueError(
                    "The grid is disconnected. Check row/column indices and overlap."
                )
            a.run()
            ref = a
            shape = list(map(int, a.mosaic_shape))
            k = nx.number_connected_components(a.spanning_tree)
            info.update(
                affine=[a.lr.coef_.tolist(), a.lr.intercept_.tolist()],
                edges=a.neighbors_graph.size(),
                components=k,
                accepted=sum(int(np.isfinite(v[1])) for v in a._cache.values()),
            )
            if k > 1:
                log(
                    "warning",
                    f"{k} separate tile groups. Inspect seams and the reference channel.",
                )
        else:
            a = FastLayer(reader, ref, **params)
            a.rotation_mode = cfg.get("rotation", "off")
            a.workers = cfg["workers"]
            a.run()
            info.update(
                offset_yx=a.cycle_offset.tolist(),
                predicted_tiles=int(a.discard.sum()),
                estimated=np.flatnonzero(a.discard).tolist(),
            )
            if a.rotation_mode != "off":
                r = info["rotation"] = a.rotation
                angle = r["angle_deg"]
                detail = "" if angle is None else f" {angle:+.4f}°"
                level = (
                    "warning"
                    if r["status"] in ("detected", "inconclusive")
                    else "align"
                )
                log(
                    level,
                    f"{tag} · rotation {r['status']}{detail} · {r['valid']}/{r['sampled']} usable tiles",
                )
            if a.discard.any():
                log(
                    "warning",
                    f"{tag} · ASHLAR used predicted positions for {a.discard.sum()} tiles.",
                )
        if not np.isfinite(a.positions).all():
            raise ValueError("Invalid alignment coordinates")
        info["positions_yx"] = a.positions.tolist()
        audit.append(info)
        if j:
            reader.cached.cache_clear()
    ref.reader.cached.cache_clear()
    return shape, audit
