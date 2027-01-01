"""Known landmarks, synthetic color conversion, nonrigid fields and identity tests."""

import json
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import multimodal as mm


def quiet(*args):
    pass


def nuclei(seed=8):
    h, w = 296, 364
    g = np.random.default_rng(seed)
    fixed = np.zeros((h, w), np.uint8)
    for _ in range(410):
        x, y = g.integers((8, 8), (w - 8, h - 8))
        cv2.ellipse(
            fixed,
            (int(x), int(y)),
            tuple(map(int, g.integers(2, 8, 2))),
            float(g.integers(180)),
            0,
            360,
            int(g.integers(85, 238)),
            -1,
        )
    return cv2.GaussianBlur(fixed, (0, 0), 0.9)


def brightfield(gray):
    # Synthetic stain-like contrast with independent, smooth eosin-like signal.
    y, x = np.mgrid[: gray.shape[0], : gray.shape[1]]
    stain = gray / 255.0
    other = 0.3 * (1 + np.sin(0.016 * x + 0.036 * y))
    od = stain[:, :, None] * [1.25, 1.42, 0.52] + other[:, :, None] * [0.09, 0.86, 0.24]
    return np.rint(255 * np.exp(-od)).astype("uint8")


class Registration(unittest.TestCase):
    def setUp(self):
        self.fixed = nuclei()
        self.h, self.w = self.fixed.shape
        self.test = np.array(
            [[75.0, 101.0], [207.0, 67.0], [154.0, 229.0], [270.0, 180.0]]
        )

    def synthetic(self, m):
        # m maps reference to moving. Registration should recover its inverse.
        shifted = cv2.warpAffine(self.fixed, m, (self.w + 36, self.h + 20))
        return shifted, self.test @ m[:, :2].T + m[:, 2]

    def test_rgb_hematoxylin_rotation_different_size_and_reverse_mapping(self):
        m = cv2.getRotationMatrix2D((180.0, 148.0), 32, 1.13)
        m[:, 2] += [5.5, -3.75]
        moved, pts = self.synthetic(m)
        he = brightfield(moved)
        r = mm.register(
            self.fixed.astype("uint16") * 211, he, mode="similarity", log=quiet
        )
        json.dumps(r, allow_nan=False)
        self.assertGreaterEqual(len(r["fixed_points"]), 6)
        self.assertGreater(r["score"], 0.8)
        self.assertGreater(np.mean(r["confidence"]), 0.6)
        self.assertLess(r["landmark_rms_px"], 2.0)
        np.testing.assert_allclose(mm.map_points(r, pts), self.test, atol=0.6)
        np.testing.assert_allclose(
            mm.map_points(r, self.test, inverse=True), pts, atol=0.6
        )
        self.assertEqual(mm.warp(r, he).shape, (*self.fixed.shape, 3))

    def test_affine_inversion_and_shear(self):
        m = np.array([[1.05, 0.09, -11.25], [-0.08, 1.04, 14.4]])
        moved, pts = self.synthetic(m)
        r = mm.register(self.fixed, 255 - moved, mode="affine", log=quiet)
        self.assertTrue(r["inverted"])
        np.testing.assert_allclose(mm.map_points(r, pts), self.test, atol=0.6)
        self.assertGreater(r["score"], 0.9)

    def test_manual_scale_and_affine(self):
        for kind in ("rigid", "similarity", "affine"):
            with self.subTest(kind=kind):
                m = cv2.getRotationMatrix2D((180.0, 148.0), -9, 0.8)
                if kind == "affine":
                    m[0, 1] += 0.07
                n = 3 if kind == "affine" else 2
                moved, pts = self.synthetic(m)
                r = mm.register(
                    self.fixed,
                    moved,
                    mode=kind,
                    scale=1.25,
                    fixed_points=self.test[:n],
                    moving_points=pts[:n],
                    log=quiet,
                )
                self.assertLess(r["landmark_rms_px"], 1e-8)
                np.testing.assert_allclose(mm.map_points(r, pts), self.test, atol=1e-8)

    def test_rigid_fixed_scale_and_phase_fallback(self):
        m = np.array([[1.0, 0, 7], [0.0, 1.0, -5]])
        moved = cv2.warpAffine(self.fixed, m, (self.w, self.h))
        for fallback in [False, True]:
            with self.subTest(fallback=fallback):
                with (
                    patch("multimodal._matches", return_value=None)
                    if fallback
                    else patch("multimodal._phase", return_value=[])
                ):
                    r = mm.register(self.fixed, moved, mode="rigid", log=quiet)
                self.assertAlmostEqual(np.linalg.det(r["matrix"]), 1)
                self.assertEqual("phase" in r["method"], fallback)
                self.assertEqual(bool(r["warnings"]), fallback)
                np.testing.assert_allclose(
                    mm.map_points(r, [135, 72]), [128, 77], atol=0.5
                )
                mask = np.zeros_like(moved, dtype=np.uint32)
                mask[72, 135] = 4000000001
                ids = mm.warp(r, mask, labels=True)
                self.assertEqual(ids[77, 128], 4000000001)
                self.assertEqual(np.count_nonzero(ids), 1)

    def test_deformable_inverse_consistency_and_bound(self):
        y, x = np.indices(self.fixed.shape, np.float32)
        ex = x + 3.8 * np.sin(y * 2 * np.pi / self.h)
        ey = y + 3.1 * np.sin(x * 2 * np.pi / self.w)
        moved = cv2.remap(self.fixed, ex, ey, cv2.INTER_LINEAR)
        p = self.test.astype(int)
        expected = np.column_stack([arr[p[:, 1], p[:, 0]] for arr in (ex, ey)])
        r = mm.register(self.fixed, moved, mode="deformable", log=quiet)
        self.assertIsNotNone(r["displacement"])
        json.dumps(r, allow_nan=False)
        self.assertGreater(r["score"], r["affine_score"] + 0.04)
        xy = mm.map_points(r, p)
        self.assertLess(np.linalg.norm(xy - expected, axis=1).mean(), 2.1)
        np.testing.assert_allclose(mm.map_points(r, xy, inverse=True), p, atol=1e-5)
        grid = np.asarray(r["displacement"])
        self.assertLessEqual(
            mm._check_grid(grid, self.fixed.shape), mm.MAX_SLOPE + 1e-6
        )
        grid[0, 0, 0] = 500
        with self.assertRaisesRegex(ValueError, "fold"):
            mm.map_points(dict(r, displacement=grid), self.test)

    def test_reject_unrelated_empty_or_degenerate_landmarks(self):
        for image in [self.fixed * 0, nuclei(56), self.fixed[:8, :]]:
            with self.assertRaises(ValueError):
                mm.register(self.fixed, image, log=quiet)
        for points in [
            [[0, 0], [1, 0], [5, 0]],
            [[1, 2], [1, 2], [12, 45]],
            [[1, 1], [20, 20]],
            [[5, 4], [45, 2], [2, -2]],
        ]:
            with self.assertRaises(ValueError):
                mm.register(
                    self.fixed,
                    self.fixed,
                    fixed_points=points,
                    moving_points=self.test[:3],
                    log=quiet,
                )
        with self.assertRaises(ValueError):
            mm.register(
                self.fixed,
                self.fixed,
                fixed_points=self.test,
                moving_points=self.test[[0, 2, 1, 3]],
                log=quiet,
            )
        with self.assertRaises(ValueError):
            mm.register(self.fixed, self.fixed, scale=np.nan, log=quiet)


if __name__ == "__main__":
    unittest.main()
