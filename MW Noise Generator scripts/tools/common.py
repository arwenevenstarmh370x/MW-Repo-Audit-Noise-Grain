"""Shared helpers: the Add Grain filter, band-pass, video decoding, checksums."""
import os
import json
import hashlib
import subprocess
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
VIDEOS = os.path.join(os.path.dirname(HERE), "videos")

# SHA-256 of the copies the results were measured on (see docs/SOURCES.md)
KNOWN = {
    "f11499cc30c23b6ab3cc3284bf601597c16f243e828b55d93a039fbecc07d251": "drone video (YouTube copy, 1280x720, 3,282 frames)",
    "e657503400d3207f80d582cf3cd258dbe9da2315e9fd90f74940bbdbbe54dd55": "satellite video (YouTube stereo copy, 1280x720, 2,959 frames)",
    "02b487529131a7a2e9edd5fd87cc3ce1f0f8681cff3a7572da3172c57688f494": "satellite video (YouTube 2D copy, 1280x720, 2,959 frames)",
}


def check_file(path, expect=None):
    h = hashlib.sha256(open(path, "rb").read()).hexdigest()
    name = KNOWN.get(h)
    if name:
        print("input %s: SHA-256 matches the %s" % (os.path.basename(path), name))
    else:
        print("input %s: SHA-256 %s is NOT the copy the results were measured on; frame numbers, scores and the "
              "geometry may differ" % (os.path.basename(path), h))
    return h


def load_filter(path=None):
    d = json.load(open(path or os.path.join(DATA, "addgrain_default_filter.json")))
    return [[np.asarray(d["coef"][c][k], np.float32) for k in range(3)] for c in range(3)]


def grain_rgb(raw, filt):
    """Add Grain's default filter applied to raw noise (h, w, 3) -> R, G, B grain (h, w, 3)."""
    raw = raw.astype(np.float32)
    return np.stack([sum(cv2.filter2D(raw[..., k], -1, filt[c][k], borderType=cv2.BORDER_CONSTANT) for k in range(3))
                     for c in range(3)], -1)


def gauss(img, s):
    if s <= 0:
        return img.astype(np.float32)
    k = int(2 * np.ceil(3 * s) + 1)
    return cv2.GaussianBlur(img.astype(np.float32), (k, k), s, borderType=cv2.BORDER_REFLECT)


def dog(img, s1, s2):
    """Band-pass: Gaussian(s1) - Gaussian(s2)."""
    return gauss(img, s1) - gauss(img, s2)


def ncc(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout.strip().split(",")
    return int(out[0]), int(out[1])


def decode_yuv(path, count):
    """Yield (index, Y, U, V) for frames 0..count-1, decoded in order (yuv420p, 8 bit)."""
    w, h = probe(path)
    ysz, csz = w * h, (w // 2) * (h // 2)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "yuv420p", "-frames:v", str(count), "-"], stdout=subprocess.PIPE)
    i = 0
    try:
        while i < count:
            buf = p.stdout.read(ysz + 2 * csz)
            if len(buf) < ysz + 2 * csz:
                break
            a = np.frombuffer(buf, np.uint8)
            yield i, a[:ysz].reshape(h, w), a[ysz:ysz + csz].reshape(h // 2, w // 2), a[ysz + csz:].reshape(h // 2, w // 2)
            i += 1
    finally:
        p.stdout.close()
        p.wait()


def decode_gray(path, frames, crop=None):
    """Luma of the given frame numbers (decoded by number with ffmpeg select). crop = (x, y, w, h)."""
    sel = "+".join("eq(n\\,%d)" % f for f in frames)
    vf = "select=" + sel + (",crop=%d:%d:%d:%d" % (crop[2], crop[3], crop[0], crop[1]) if crop else "")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    w, h = (crop[2], crop[3]) if crop else probe(path)
    a = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)
    return {f: a[k] for k, f in enumerate(sorted(frames))}
