import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import gpu_runtime as g


class Response(io.BytesIO):
    def geturl(self):
        return "https://download-r2.pytorch.org/test"


class WindowsRuntime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        info = dict(build="cu126", reason="")
        for name, val in dict(
            BUNDLED=True,
            ACTIVE=None,
            _session=info,
            _progress={"state": "idle"},
            CACHE=Path(temp.name),
        ).items():
            cm = patch.object(g, name, val)
            cm.start()
            self.addCleanup(cm.stop)
        self.addCleanup(g._cancel.clear)
        # Tiny representative wheel. The native workflow verifies both actual binaries.
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as z:
            for path in (
                "torch/__init__.py",
                "torch/lib/torch_cuda.dll",
                "torch/lib/torch_cpu.dll",
                "x.pth",
            ):
                z.writestr(path, b"fixture")
        self.data = f.getvalue()
        cm = patch.dict(
            g.WHEELS, {"cu126": (len(self.data), hashlib.sha256(self.data).hexdigest())}
        )
        cm.start()
        self.addCleanup(cm.stop)

    def test_build_selection(self):
        self.assertEqual(g.select_build(7, 12060)[0], "cu126")
        self.assertEqual(g.select_build(8, 13000)[0], "cu126")
        self.assertEqual(g.select_build(12, 12080)[0], "cu128")
        self.assertIsNone(g.select_build(12, 12060)[0])
        self.assertIsNone(g.select_build(8, 11080)[0])

    def test_missing_driver_and_consent(self):
        with patch.object(g.urllib.request, "urlopen") as download:
            with self.assertRaises(ValueError):
                g.request("gpuInstall", {})
            with patch.object(
                g, "detect", return_value=dict(build=None, reason="no driver")
            ):
                g.bootstrap()
            with self.assertRaises(ValueError):
                g.request("gpuInstall", dict(consent=True))
            download.assert_not_called()
            self.assertFalse(g.status()["active"])

    def test_reject_broken_download_and_cancel(self):
        with patch.object(
            g.urllib.request, "urlopen", return_value=Response(b"x" * len(self.data))
        ):
            with self.assertRaisesRegex(ValueError, "checksum"):
                g.install("cu126")
        with patch.object(
            g.urllib.request, "urlopen", return_value=Response(self.data)
        ):
            g.request("gpuCancel", {})
            with self.assertRaises(InterruptedError):
                g.install("cu126")
        self.assertEqual(list(g.CACHE.iterdir()), [])

    def test_probe_failure_keeps_clean_cpu(self):
        with (
            patch.object(g.urllib.request, "urlopen", return_value=Response(self.data)),
            patch.object(g, "_probe", side_effect=RuntimeError("bad GPU")),
        ):
            with self.assertRaisesRegex(RuntimeError, "bad GPU"):
                g.install("cu126")
        self.assertEqual(list(g.CACHE.iterdir()), [])
        self.assertEqual(g.worker_setup(), "")

    def test_activation_and_fallback(self):
        with (
            patch.object(
                g.urllib.request, "urlopen", return_value=Response(self.data)
            ) as get,
            patch.object(g, "_probe"),
        ):
            path = g.install("cu126")
            self.assertFalse((path / "x.pth").exists())
            self.assertTrue(g.ready(path, "cu126"))
            self.assertEqual(g.install("cu126"), path)
            self.assertEqual(get.call_count, 1)
        with (
            patch.object(
                g, "detect", side_effect=lambda: dict(build="cu126", reason="")
            ),
            patch.object(g.sys, "path", list(g.sys.path)),
        ):
            with patch.object(g, "_probe", side_effect=RuntimeError("bad GPU")):
                g.bootstrap()
                self.assertFalse(g.status()["active"])
                self.assertIn("fallback", g.status()["reason"])
            with patch.object(g, "_probe") as probe:
                g.bootstrap(force_cpu=True)
                probe.assert_not_called()
                g.bootstrap()
                self.assertEqual(g.sys.path[0], str(path))
                self.assertIn(repr(str(path)), g.worker_setup())
                self.assertTrue(g.status()["active"])
