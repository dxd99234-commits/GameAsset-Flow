"""Single transparent character, RTMPose-m body7, COCO 17. No network fallback."""

import hashlib
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from .character_rig import COCO

MODEL = "rtmpose-m_body7_256x192.onnx"
SHA256 = "5c0a4bf67953e6d2ac43ce15e77dc9d5d354ae18430a47d2c5963a7bc5683e3c"


@lru_cache(maxsize=1)
def _session(path: Path, mtime_ns: int, size: int):
    import onnxruntime as ort

    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise ValueError("unexpected RTMPose-m model checksum")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _prepare(image):
    if image.mode != "RGBA":
        raise ValueError("RTMPose requires RGBA foreground")
    bbox = image.getchannel("A").point(lambda a: 255 if a >= 8 else 0).getbbox()
    if not bbox:
        raise ValueError("empty foreground")
    x0, y0, x1, y1 = bbox
    scale = max((x1-x0)/192, (y1-y0)/256)*1.25
    ox = (x0+x1)/2 - 96*scale
    oy = (y0+y1)/2 - 128*scale
    canvas = Image.new("RGB", image.size, (232, 232, 232))
    canvas.paste(image, mask=image.getchannel("A"))
    crop = canvas.transform((192, 256), Image.Transform.AFFINE, (scale, 0, ox, 0, scale, oy),
                            Image.Resampling.BILINEAR, fillcolor=(232, 232, 232))
    pixels = np.asarray(crop, dtype=np.float32)
    pixels -= np.array((123.675, 116.28, 103.53), dtype=np.float32)
    pixels /= np.array((58.395, 57.12, 57.375), dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None]), (ox, oy, scale)


def _decode(simcc_x, simcc_y, transform):
    if (simcc_x.shape != (1, 17, 384) or simcc_y.shape != (1, 17, 512)
            or not np.isfinite(simcc_x).all() or not np.isfinite(simcc_y).all()):
        raise ValueError("expected finite RTMPose COCO-17 SimCC outputs")
    ox, oy, scale = transform
    xs = simcc_x[0].argmax(axis=1)*scale/2 + ox
    ys = simcc_y[0].argmax(axis=1)*scale/2 + oy
    scores = np.minimum(simcc_x[0].max(axis=1), simcc_y[0].max(axis=1))
    return {k: (round(float(x), 3), round(float(y), 3), round(float(score), 6))
            for k, x, y, score in zip(COCO, xs, ys, scores, strict=True)}


def detect_pose(image: Image.Image, model_path: Path):
    pixels, transform = _prepare(image)
    path = Path(model_path)
    stat = path.stat()
    session = _session(path, stat.st_mtime_ns, stat.st_size)
    outputs = session.run(["simcc_x", "simcc_y"], {"input": pixels})
    return _decode(*outputs, transform)
