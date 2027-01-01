"""Generate a disposable native-resolution Cellpose preview in the selected crop."""

import base64
import io
import tempfile
from pathlib import Path

import numpy as np
import tifffile as tf
from PIL import Image
from scipy.ndimage import maximum_filter, minimum_filter

from segment import segment
from virtual import display


class Crop:
    def __init__(self, v, x, y):
        self.v = v
        self.w, self.h = min(512, v.w), min(512, v.h)
        self.x = max(0, min(int(x) - self.w // 2, v.w - self.w))
        self.y = max(0, min(int(y) - self.h // 2, v.h - self.h))
        self.names, self.settings, self.verify = v.names, v.settings, v.verify

    def read(self, c, x, y, w, h):
        return self.v.read(c, self.x + x, self.y + y, w, h)


def preview(v, point, options, log=print):
    window = Crop(v, *(point or (v.w // 2, v.h // 2)))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "trial"
        seg = segment(window, path, log=log, **options)
        mask = tf.imread(path / "labels.tif")
        image = window.read(options["channel"], 0, 0, window.w, window.h)
        gray = display(image, seg["normalization"][0])[0]
        color = np.stack((gray // 2, gray * 0.8, gray), axis=-1).astype("uint8")
        edges = (mask > 0) & (minimum_filter(mask, 3) != maximum_filter(mask, 3))
        color[edges] = [255, 240, 98]
        stream = io.BytesIO()
        Image.fromarray(color).save(stream, "PNG")
        return dict(
            data=base64.b64encode(stream.getvalue()).decode(),
            objects=seg["count"],
            rect=[window.x, window.y, window.w, window.h],
        )
