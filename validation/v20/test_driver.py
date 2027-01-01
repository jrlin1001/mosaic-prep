"""Check Windows CUDA driver data conversions without claiming hardware execution."""

import ctypes
import unittest
from unittest.mock import patch

import gpu_runtime as gpu


class Driver:
    def __init__(self, major, minor, api, devices=1):
        self.attributes = {75: major, 76: minor}
        self.api = api
        self.devices = devices

    def cuInit(self, flags):
        return int(flags != 0)

    def cuDriverGetVersion(self, out):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = self.api
        return 0

    def cuDeviceGetCount(self, out):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = self.devices
        return 0

    def cuDeviceGet(self, out, ordinal):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = ordinal
        return 0

    def cuDeviceGetAttribute(self, out, key, index):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = self.attributes[key]
        return index

    def cuDeviceGetName(self, out, n, index):
        out.value = b"Test GPU"
        return index

    def cuDeviceTotalMem_v2(self, out, index):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_size_t))[0] = 16 * 2**30
        return index


class Discovery(unittest.TestCase):
    def probe(self, driver):
        with patch.object(ctypes, "WinDLL", create=True, return_value=driver) as dll:
            info = gpu.detect()
            dll.assert_called_once_with("nvcuda.dll", winmode=0x800)
            return info

    def test_driver_values(self):
        for major, minor, api, build in [
            (7, 5, 12060, "cu126"),
            (8, 9, 12080, "cu126"),
            (12, 0, 12080, "cu128"),
        ]:
            with self.subTest(major=major):
                info = self.probe(Driver(major, minor, api))
                self.assertEqual(info["name"], "Test GPU")
                self.assertEqual(info["memory_mb"], 16384)
                self.assertEqual(info["capability"], f"{major}.{minor}")
                self.assertEqual(info["driver_api"], api)
                self.assertEqual(info["build"], build)

    def test_driver_without_devices(self):
        self.assertIsNone(self.probe(Driver(8, 0, 12060, 0))["build"])

    def test_no_offer_for_old_driver(self):
        info = self.probe(Driver(12, 0, 12060))
        self.assertIn("Update", info["reason"])
        self.assertIsNone(info["build"])

    def test_failed_initialization(self):
        driver = Driver(8, 0, 12060)
        driver.cuInit = lambda flags: 100
        self.assertIsNone(self.probe(driver)["build"])
