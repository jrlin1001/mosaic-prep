import numpy as np
import tifffile as tf


def plane(g, i, c):
    return tf.imread(g["files"][i], key=g["pages"][i][c], maxworkers=1)


def profile(path, c, shape):
    val = tf.imread(path, key=c).astype("float32")
    if val.shape != tuple(shape) or not np.isfinite(val).all():
        raise ValueError("Invalid illumination profile " + str(path))
    return val
