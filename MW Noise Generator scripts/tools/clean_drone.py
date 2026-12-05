"""Take the Add Grain noise out of the 2014 drone video: the generator's own grain, subtracted from each channel.

docs/CLEAN.md explains the method and shows the results. In short: the grain of each frame is the output of
tools/addgrain_noise.py (Random Seed 0, frame index = video frame + 36, a 1920 x 1080 layer shown at 2/3 scale, the
three channels summed, blurred by a Gaussian of about 8 video px; docs/SHARED.md). It was added to a gray picture
before the false-color palette was applied. So how strongly it shows in luma (Y), Cb (U) and Cr (V) depends on where
a pixel is on the palette. This program reads each pixel's place on the palette (its position t), measures how much
each channel changes for one unit of the generator's grain at each position, and subtracts that from each channel.

Steps (each writes into --out, default out/clean):
  palette      rebuild the palette curve from the video (the median U and V for each luma level, on flat parts of
               every 3rd frame of 0-1488), and compare it with data/drone_palette_curve.csv, the curve that the other
               steps use. -> palette_check.txt
  fit          the response of each channel to the grain, by palette position, on the flat parts of every 7th frame,
               and a scale factor for each frame. -> grain_fit.json
  check        the fine detail before and after, its size and its correlation with the grain, on the fit frames
               (every 7th from 0) and on held-out frames that no fit used (every 7th from 3). -> grain_check.json
  compression  FatPhil's test: the compressed size of six frames before and after the subtraction, and after the
               subtraction of the grain of another frame. -> compression_test.csv, compression_test.txt
  clean        every frame 0-1488. -> cleaned.mp4 (color), cleaned_gray.mp4 (the palette position after cleaning,
               25-135 as black to white), grain.mp4 (what was subtracted from Cb: mid-gray 0, 20 gray levels for each
               level of Cb, brighter = more subtracted), comparison_noise.mp4
  figures      the figures of docs/CLEAN.md (needs matplotlib: python3 -m pip install matplotlib). -> figures/
  all          palette, fit, check and compression (not clean or figures)

  python3 tools/clean_drone.py all            # about 4 minutes on a recent laptop
  python3 tools/clean_drone.py clean          # about 3 minutes, after fit
  python3 tools/clean_drone.py figures        # after fit and check

The stabilized version of cleaned.mp4 is made in the repository MH370x-Camera-Shake (docs/STABILIZE.md there).
"""
import os
import sys
import csv
import json
import argparse
import subprocess
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import addgrain_noise as gen  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(common.VIDEOS, "drone.mp4")
CURVE = os.path.join(common.DATA, "drone_palette_curve.csv")
END = 1488                        # the last frame used: 1:02 at 24 frames a second
OFFSET = 36                       # frame index of the generator = video frame + 36
SIGMA = 4.0                       # Gaussian blur, px of the color planes (8 video px)
CROP = (81, 5, 478, 350)          # picture area in the color planes, as in drone_test.py: x, y, w, h
JUMP = {1195: 80, 1196: -80}      # the grain layer is moved by +160 and -160 video px (80 color px) in these frames
W, H = 1280, 720
FS = W * H * 3 // 2
COMPRESSION_FRAMES = (100, 460, 620, 1006, 1110, 1390)


# ------------------------------------------------------------------------------------------- the palette position
class Palette:
    """The false-color palette as a curve in (Y, U, V), and the position t of a color along it: the arc length, in
    8-bit YUV units, of the nearest point of the curve. The curve (data/drone_palette_curve.csv) is the median U and V
    for each luma level Y from 18 to 175 (the hot red end above 175 is not used), measured on flat 2 x 2 blocks of
    every 3rd frame of 0-1488 and of two later stretches (frames 2370-2544 and 2612-2900), with the screen overlay
    masked; the step palette measures it again from frames 0-1488 alone, without the mask."""

    def __init__(self, path=CURVE):
        c = np.genfromtxt(path, delimiter=",", names=True)
        yd = np.linspace(18, 175, 4000)
        self.P = np.column_stack([yd, np.interp(yd, c["Y"], c["U"]), np.interp(yd, c["Y"], c["V"])])
        self.S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(self.P, axis=0), axis=1))])
        self.tmax = float(self.S[-1])
        self.keys = np.zeros(0, np.int64)      # colors seen so far (luma to 1/4 level, U, V), sorted
        self.t = np.zeros(0, np.float32)
        self.d = np.zeros(0, np.float32)

    def lookup(self, Yb, U, V):
        """Position t and distance from the curve, for colors at the resolution of the color planes."""
        key = (np.round(Yb * 4).astype(np.int64) << 16) | (U.astype(np.int64) << 8) | V.astype(np.int64)
        uk, inv = np.unique(key.ravel(), return_inverse=True)
        if len(self.keys):
            pos = np.minimum(np.searchsorted(self.keys, uk), len(self.keys) - 1)
            new = uk[self.keys[pos] != uk]
        else:
            new = uk
        if len(new):
            q = np.column_stack([(new >> 16) / 4.0, (new >> 8) & 255, new & 255]).astype(np.float64)
            k = np.empty(len(new), np.int64)
            dd = np.empty(len(new))
            for s in range(0, len(new), 512):           # nearest point of the curve, exactly, 512 colors at a time
                diff = q[s:s + 512, None, :] - self.P[None]
                d2 = (diff * diff).sum(-1)
                kk = d2.argmin(1)
                k[s:s + 512], dd[s:s + 512] = kk, np.sqrt(d2[np.arange(len(kk)), kk])
            allk = np.concatenate([self.keys, new])
            order = np.argsort(allk, kind="stable")
            self.keys = allk[order]
            self.t = np.concatenate([self.t, self.S[k].astype(np.float32)])[order]
            self.d = np.concatenate([self.d, dd.astype(np.float32)])[order]
        pos = np.searchsorted(self.keys, uk)
        return self.t[pos][inv].reshape(Yb.shape), self.d[pos][inv].reshape(Yb.shape)

    def yuv(self, t):
        """Y, U, V of the palette at positions t."""
        t = np.clip(t, 0, self.tmax)
        return tuple(np.interp(t, self.S, self.P[:, k]).astype(np.float32) for k in range(3))


PAL = None


def palette():
    global PAL
    if PAL is None:
        PAL = Palette()
    return PAL


# ------------------------------------------------------------------------------------------- the grain
_STRIPS = {}


def strip(phase, key):
    """Intensity (the sum of the three raw channels) of one 32-px column of the grain layer."""
    k = (phase, key)
    if k not in _STRIPS:
        _STRIPS[k] = gen.column(phase, 0, key, 0, 1080, 3).sum(2).astype(np.float32)
    return _STRIPS[k]


def grain(frame):
    """The generator's grain for a video frame, on the grid of the color planes (360 x 640): the 1920 x 1080 layer's
    intensity, averaged over the 3 x 3 layer px of each color px (the layer is shown at 2/3), blurred by SIGMA.
    The layer restarts its random numbers every 32 px, so column c of frame index F is the column of frame phase
    F mod 32 with the key (8 + c) XOR (F >> 5) (docs/ALGORITHM.md)."""
    F = frame + OFFSET
    layer = np.empty((1080, 1920), np.float32)
    for c in range(60):
        layer[:, 32 * c:32 * c + 32] = strip(F & 31, (8 + c) ^ (F >> 5))
    g = layer.reshape(360, 3, 640, 3).mean(axis=(1, 3))
    if frame in JUMP:
        g = np.roll(g, JUMP[frame], axis=1)
    return cv2.GaussianBlur(g, (0, 0), SIGMA)


# ------------------------------------------------------------------------------------------- video
def yuv_frames(path, n):
    """Yield (index, Y, U, V) for frames 0..n-1 in decode order, the planes as stored in the file (8 bit)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
                          "-frames:v", str(n), "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    try:
        for i in range(n):
            b = p.stdout.read(FS)
            if len(b) < FS:
                return
            a = np.frombuffer(b, np.uint8)
            yield (i, a[:W * H].reshape(H, W), a[W * H:W * H + W * H // 4].reshape(H // 2, W // 2),
                   a[W * H + W * H // 4:].reshape(H // 2, W // 2))
    finally:
        p.stdout.close()
        p.wait()


def luma_half(Y):
    return Y.astype(np.float32).reshape(360, 2, 640, 2).mean(axis=(1, 3))


def t_plane(Y, U, V):
    return palette().lookup(luma_half(Y), U, V)


PIC = np.zeros((360, 640), np.float32)
PIC[:, 80:560] = 1.0                     # the picture area; the black side bars are outside it
_PICB = {}


def hp(x, s=16.0):
    """High-pass inside the picture area: x minus a Gaussian background that ignores the black side bars."""
    if s not in _PICB:
        _PICB[s] = np.maximum(cv2.GaussianBlur(PIC, (0, 0), s), 1e-3)
    return (x - cv2.GaussianBlur(x * PIC, (0, 0), s) / _PICB[s]) * PIC


def flat(t, limit=7.0):
    """Pixels whose neighborhood varies no more than grain does (local RMS of the high-passed t below `limit`): sky,
    and the flat inside of the wing or the airliner; not edges."""
    h = hp(t)
    return np.sqrt(cv2.GaussianBlur(h * h, (0, 0), 4.0)) < limit


BINS = np.array([0, 42, 50, 58, 66, 76, 90, 105, 120, 420.0])   # palette-position bins of the response


def basis(t):
    """Hat functions on the bin centers: the response is piecewise linear in t."""
    cen = 0.5 * (BINS[:-1] + BINS[1:])
    B = np.zeros(t.shape + (len(cen),), np.float32)
    for k in range(len(cen)):
        lo = cen[k - 1] if k > 0 else -1e9
        hi = cen[k + 1] if k < len(cen) - 1 else 1e9
        up = np.clip((t - lo) / (cen[k] - lo), 0, 1) if k > 0 else np.ones_like(t)
        dn = np.clip((hi - t) / (hi - cen[k]), 0, 1) if k < len(cen) - 1 else np.ones_like(t)
        B[..., k] = np.minimum(up, dn)
    return B


def fit_pixels(t, off):
    """Pixels used to fit and to check: inside CROP and on the palette curve (the overlay lines are off it)."""
    x, y, w, h = CROP
    v = np.zeros(t.shape, bool)
    v[y:y + h, x:x + w] = True
    return v & (off < 6.0) & (t > 1.0) & (t < palette().tmax - 1.0)


def picture_pixels(t):
    """Pixels the grain is subtracted from: the whole picture area (video columns 160-1119, every row), overlay lines
    included. The black side bars are left alone."""
    v = np.zeros(t.shape, bool)
    v[:, 80:560] = True
    return v


# ------------------------------------------------------------------------------------------- steps
def step_palette(out):
    """Rebuild the curve from the video and compare it with the data file."""
    k3 = np.ones((3, 3), np.uint8)
    rng = lambda x: cv2.dilate(x, k3) - cv2.erode(x, k3)
    hist_n = np.zeros(256, np.int64)
    hist_u = np.zeros((256, 256), np.int64)
    hist_v = np.zeros((256, 256), np.int64)
    for i, Y, U, V in yuv_frames(VIDEO, END + 1):
        if i % 3:
            continue
        yb, u, v = luma_half(Y), U.astype(np.float32), V.astype(np.float32)
        m = (rng(yb) < 6) & (rng(u) < 6) & (rng(v) < 6)
        m[:, :82] = False
        m[:, 558:] = False
        m &= yb > 17
        yi = np.floor(yb[m]).astype(int)
        np.add.at(hist_n, yi, 1)
        np.add.at(hist_u, (yi, U[m].astype(int)), 1)
        np.add.at(hist_v, (yi, V[m].astype(int)), 1)
        if i % 300 == 0:
            print("palette: frame %d" % i, flush=True)

    def median(h):
        c = np.cumsum(h)
        n = c[-1]
        a, b = np.searchsorted(c, (n - 1) // 2 + 1), np.searchsorted(c, n // 2 + 1)
        return 0.5 * (a + b)

    ref = np.genfromtxt(CURVE, delimiter=",", names=True)
    diffs, lines = [], ["Y,U_rebuilt,V_rebuilt,n,U_data,V_data"]
    for y, u0, v0 in zip(ref["Y"], ref["U"], ref["V"]):
        y = int(y)
        if hist_n[y] < 20:
            continue
        u1, v1 = median(hist_u[y]), median(hist_v[y])
        diffs.append(max(abs(u1 - u0), abs(v1 - v0)))
        lines.append("%d,%.1f,%.1f,%d,%.1f,%.1f" % (y, u1, v1, hist_n[y], u0, v0))
    diffs = np.array(diffs)
    ok = diffs.max() <= 1.5
    open(os.path.join(out, "palette_check.csv"), "w").write("\n".join(lines) + "\n")
    msg = ("palette: the curve rebuilt from the video against data/drone_palette_curve.csv: %d luma levels, largest "
           "difference %.1f levels of U or V, %d above 1 (%s: at most 1.5)" % (len(diffs), diffs.max(), (diffs > 1).sum(),
                                                                              "PASS" if ok else "FAIL"))
    print(msg)
    open(os.path.join(out, "palette_check.txt"), "w").write(msg + "\n")


def step_fit(out, step=7):
    rows_A, rows_y, per_frame, rows_c, counts = [], [], [], {}, None
    for i, Y, U, V in yuv_frames(VIDEO, END + 1):
        if i % step:
            continue
        t, off = t_plane(Y, U, V)
        v = fit_pixels(t, off) & flat(t)
        g = grain(i)
        ht, hg = hp(t), hp(g)
        sel = v & (np.abs(ht) < 6 * 1.4826 * np.median(np.abs(ht[v])) + 1e-6)
        if sel.sum() < 2000:
            continue
        B = basis(t[sel]) * hg[sel][:, None]
        n_bin = (basis(t[sel]) > 0.5).sum(0)
        counts = n_bin if counts is None else counts + n_bin
        rows_A.append(B[::7])
        rows_y.append(ht[sel][::7])
        for c, plane in (("Y", luma_half(Y)), ("U", U.astype(np.float32)), ("V", V.astype(np.float32))):
            rows_c.setdefault(c, []).append(hp(plane)[sel][::7])
        per_frame.append(dict(frame=i, r=float(np.corrcoef(hg[sel], ht[sel])[0, 1]), pixels=int(sel.sum())))
        if i % 210 == 0:
            print("fit: frame %d" % i, flush=True)
    A, y = np.concatenate(rows_A), np.concatenate(rows_y)
    coef = np.linalg.lstsq(A, y, rcond=None)[0]
    cen = 0.5 * (BINS[:-1] + BINS[1:])
    # The grain is weaker in some stretches (the wide shot): one scale factor for each fit frame against the response
    # by position, smoothed over 5 fit frames (35 video frames).
    k = np.array([float(np.dot(Af @ coef, yf) / np.dot(Af @ coef, Af @ coef)) for Af, yf in zip(rows_A, rows_y)])
    ks = np.array([np.median(k[max(0, j - 2):j + 3]) for j in range(len(k))])
    for p_, kk, kks in zip(per_frame, k, ks):
        p_["scale"], p_["scale_smoothed"] = float(kk), float(kks)
    # The subtraction: each channel with its own measured response by palette position, the grain scaled by the
    # factor of the frame.
    resp_c = {}
    for c in ("Y", "U", "V"):
        Ac = np.concatenate([Af * kk for Af, kk in zip(rows_A, ks)])
        resp_c[c] = np.linalg.lstsq(Ac, np.concatenate(rows_c[c]), rcond=None)[0].tolist()
    res = dict(bins=BINS.tolist(), centers=cen.tolist(), response=coef.tolist(), response_channels=resp_c,
               pixels_per_bin=counts.tolist(), scale_frames=[p_["frame"] for p_ in per_frame], scale=ks.tolist(),
               per_frame=per_frame,
               note="t: palette position (arc length in 8-bit YUV units). grain unit: the generator's intensity (sum of "
                    "3 channels) averaged to the color grid and blurred by %.1f color px. response: t units per grain "
                    "unit. response_channels: 8-bit levels of Y, U, V per grain unit." % SIGMA)
    json.dump(res, open(os.path.join(out, "grain_fit.json"), "w"), indent=1)
    rs = np.array([p["r"] for p in per_frame])
    sf = np.array(res["scale_frames"])
    print("fit: %d frames; correlation of the fine detail with the grain, per frame: median %.2f (%.2f to %.2f)" % (
        len(per_frame), np.median(rs), rs.min(), rs.max()))
    for c, name in (("Y", "luma"), ("U", "Cb"), ("V", "Cr")):
        print("fit: response of %-4s (8-bit levels per grain unit) at positions %s" % (name, ", ".join(
            "%.0f: %+.1f" % (a, b) for a, b in zip(cen, resp_c[c]))))
    print("fit: scale of the grain by frame: frames 0-329 median %.2f, 330-449 %.2f, 450-1488 %.2f" % tuple(
        np.median(ks[(sf >= a) & (sf <= b)]) for a, b in ((0, 329), (330, 449), (450, 1488))))


def load_model(out):
    """The fitted model: response in t, a function frame -> scale factor, and each channel's response."""
    p = os.path.join(out, "grain_fit.json")
    if not os.path.exists(p):
        sys.exit("no %s: run the step fit first (python3 tools/clean_drone.py fit)" % p)
    f = json.load(open(p))
    sf, sc = np.array(f["scale_frames"], float), np.array(f["scale"], float)
    rc = {c: np.array(v, np.float32) for c, v in f["response_channels"].items()}
    return np.array(f["response"], np.float32), (lambda i: float(np.interp(i, sf, sc))), rc


def clean_frame(i, Y, U, V, model, grain_frame=None):
    """Subtract the grain of `grain_frame` (default: the frame itself) from each channel, with that channel's response
    at the pixel's palette position and the frame's scale. Returns the new Y, U, V; t before and after; the Cb part
    of what was subtracted (8-bit levels); and the flat fit pixels."""
    _, scale, rc = model
    t, off = t_plane(Y, U, V)
    v = picture_pixels(t)
    g = grain(i if grain_frame is None else grain_frame) * scale(i)
    B = basis(t)
    sub = {c: np.where(v, (B * rc[c]).sum(-1) * g, 0.0).astype(np.float32) for c in ("Y", "U", "V")}
    Yn = np.clip(np.round(Y - cv2.resize(sub["Y"], (W, H), interpolation=cv2.INTER_LINEAR)), 0, 255).astype(np.uint8)
    Un = np.clip(np.round(U - sub["U"]), 0, 255).astype(np.uint8)
    Vn = np.clip(np.round(V - sub["V"]), 0, 255).astype(np.uint8)
    tc, _ = t_plane(Yn, Un, Vn)
    return Yn, Un, Vn, t, tc, sub["U"], fit_pixels(t, off) & flat(t)


def step_check(out, step=7):
    """The fine detail before and after on the fit frames (every 7th from 0: in-sample, because the responses and
    the factor of each frame were fitted there) and on held-out frames (every 7th from 3, which no fit used; their
    factor is interpolated between the fit frames)."""
    model = load_model(out)
    rows = []
    for i, Y, U, V in yuv_frames(VIDEO, END + 1):
        if i % step not in (0, 3):
            continue
        Yn, Un, Vn, t, tc, sub, v0 = clean_frame(i, Y, U, V, model)
        t2, off2 = t_plane(Yn, Un, Vn)
        v = v0 & fit_pixels(t2, off2)
        g = hp(grain(i))
        hb, ha = hp(t), hp(t2)
        if v.sum() < 2000:
            continue
        sd = lambda x: float(np.sqrt(np.mean(x[v] ** 2)))
        rows.append(dict(frame=i, set="fit" if i % step == 0 else "held-out", sd_before=sd(hb), sd_after=sd(ha),
                         r_before=float(np.corrcoef(hb[v], g[v])[0, 1]), r_after=float(np.corrcoef(ha[v], g[v])[0, 1])))
        if i % 210 == 0:
            print("check: frame %d" % i, flush=True)
    json.dump(rows, open(os.path.join(out, "grain_check.json"), "w"), indent=1)
    for name in ("fit", "held-out"):
        rs = [r for r in rows if r["set"] == name]
        rb, ra = np.median([r["r_before"] for r in rs]), np.median([r["r_after"] for r in rs])
        vb, va = np.median([r["sd_before"] ** 2 for r in rs]), np.median([r["sd_after"] ** 2 for r in rs])
        lo, hi = min(r["r_after"] for r in rs), max(r["r_after"] for r in rs)
        print("check: %s frames (%d): correlation of the fine detail with the grain: median %.2f before, %.2f after "
              "(after: %.2f to %.2f). Variance of the fine detail: median %.2f before, %.2f after (%.0f %% of the "
              "variance, %.0f %% of the RMS removed)" % (name, len(rs), rb, ra, lo, hi, vb, va, 100 * (1 - va / vb),
                                                         100 * (1 - np.sqrt(va / vb))))


# ---- FatPhil's compression test
def sizes(img):
    """Compressed sizes in bytes: PNG (lossless, level 9), WebP lossless, JPEG at quality 95 and 90 (OpenCV)."""
    return dict(png=len(cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1]),
                webp_lossless=len(cv2.imencode(".webp", img, [cv2.IMWRITE_WEBP_QUALITY, 101])[1]),
                jpeg95=len(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]),
                jpeg90=len(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1]))


DCT_BANDS = {"DC": (0, 0), "low": (1, 2), "mid": (3, 6), "high": (7, 14)}


def dct_bits(img):
    """Entropy (bits) of the 8 x 8 DCT coefficients (orthonormal, rounded to integers), summed over all blocks, by
    frequency band u + v."""
    h, w = (img.shape[0] // 8) * 8, (img.shape[1] // 8) * 8
    a = img[:h, :w].astype(np.float32) - 128.0
    blocks = a.reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    q = np.round(np.stack([cv2.dct(b) for b in blocks])).astype(np.int64)
    n = q.shape[0]
    bits = {}
    for name, (lo, hi) in DCT_BANDS.items():
        total = 0.0
        for u in range(8):
            for v in range(8):
                if lo <= u + v <= hi:
                    _, cnt = np.unique(q[:, u, v], return_counts=True)
                    p = cnt / n
                    total += -(p * np.log2(p)).sum() * n
        bits[name] = total
    return bits


def step_compression(out, frames=COMPRESSION_FRAMES):
    model = load_model(out)
    rows = []
    x0, x1 = 160, 1120                       # the picture area of the luma; half of it in the color planes
    for i, Y, U, V in yuv_frames(VIDEO, max(frames) + 1):
        if i not in frames:
            continue
        cleaned = {j: clean_frame(i, Y, U, V, model, grain_frame=j)[:3] for j in (i, i + 1, i + 7)}
        for ci, (cname, plane, a, b) in enumerate((("luma", Y, x0, x1), ("Cb", U, x0 // 2, x1 // 2), ("Cr", V, x0 // 2, x1 // 2))):
            orig = np.ascontiguousarray(plane[:, a:b])
            clean = cleaned[i][ci][:, a:b]
            noise = np.clip(orig.astype(np.int16) - clean.astype(np.int16) + 128, 0, 255).astype(np.uint8)
            for name, img in (("image", orig), ("grain", noise), ("image - grain", clean),
                              ("image - grain(f+1)", cleaned[i + 1][ci][:, a:b]),
                              ("image - grain(f+7)", cleaned[i + 7][ci][:, a:b])):
                img = np.ascontiguousarray(img)
                rows.append(dict(frame=i, channel=cname, what=name, **sizes(img),
                                 **{"dct_bits_" + k: v for k, v in dct_bits(img).items()}))
        print("compression: frame %d" % i, flush=True)
    with open(os.path.join(out, "compression_test.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    lines = ["Compressed size of the picture area, bytes: luma 960 x 720 px, Cb and Cr 480 x 360 px. 'grain' is the change",
             "that the cleaning makes in that plane (+128). DCT: entropy of the rounded 8 x 8 DCT coefficients, kbit, by",
             "band u + v: low 0-2 (DC included), mid 3-6, high 7-14.", "",
             "%-6s %-5s %-20s %9s %9s %9s %9s %9s %9s %9s" % ("frame", "plane", "", "PNG", "WebP-LL", "JPEG95", "JPEG90",
                                                               "DCT low", "DCT mid", "DCT high")]
    for r in rows:
        lines.append("%-6d %-5s %-20s %9d %9d %9d %9d %9.1f %9.1f %9.1f" % (
            r["frame"], r["channel"], r["what"], r["png"], r["webp_lossless"], r["jpeg95"], r["jpeg90"],
            (r["dct_bits_DC"] + r["dct_bits_low"]) / 1000, r["dct_bits_mid"] / 1000, r["dct_bits_high"] / 1000))
        if r["what"] == "image - grain(f+7)":
            lines.append("")
    # the counts: for each plane and measure, in how many frames the right grain makes the plane smaller, and in how
    # many it gives a smaller result than both wrong grains
    get = lambda r, m: (r["dct_bits_DC"] + r["dct_bits_low"]) if m == "dct_low" else r["dct_bits_" + m[4:]] if m.startswith("dct_") else r[m]
    lines.append("Counts over the %d frames: smaller than the image / smaller than both wrong grains" % len(frames))
    for cname in ("luma", "Cb", "Cr"):
        parts = []
        for m in ("png", "webp_lossless", "jpeg95", "jpeg90", "dct_low", "dct_mid", "dct_high"):
            sm = wn = 0
            for f_ in frames:
                z = {r["what"]: get(r, m) for r in rows if r["frame"] == f_ and r["channel"] == cname}
                sm += z["image - grain"] < z["image"]
                wn += z["image - grain"] < min(z["image - grain(f+1)"], z["image - grain(f+7)"])
            parts.append("%s %d/%d" % (m, sm, wn))
        lines.append("counts %-4s %s" % (cname, "  ".join(parts)))
    txt = "\n".join(lines)
    open(os.path.join(out, "compression_test.txt"), "w").write(txt + "\n")
    print("\n".join(lines[-4:]))


# ---- the videos
def writer(path, w, h, fmt):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", fmt, "-s", "%dx%d" % (w, h),
                             "-r", "24", "-i", "-", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt",
                             "yuv420p", "-movflags", "+faststart", path], stdin=subprocess.PIPE)


def yuv_to_rgb(Y, U, V):
    return cv2.cvtColor(np.concatenate([Y.ravel(), U.ravel(), V.ravel()]).reshape(H * 3 // 2, W), cv2.COLOR_YUV2RGB_I420)


def gray8(t, lo, hi):
    return np.clip((t - lo) / (hi - lo) * 255, 0, 255).astype(np.uint8)


def label(img, text, x, y, scale=0.8):
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)


def step_clean(out):
    model = load_model(out)
    out_c = writer(os.path.join(out, "cleaned.mp4"), W, H, "yuv420p")
    out_g = writer(os.path.join(out, "cleaned_gray.mp4"), 640, 360, "rgb24")
    out_n = writer(os.path.join(out, "grain.mp4"), 640, 360, "rgb24")
    out_cmp = writer(os.path.join(out, "comparison_noise.mp4"), 1920, 1080, "rgb24")
    for i, Y, U, V in yuv_frames(VIDEO, END + 1):
        Yn, Un, Vn, t, tc, sub, _ = clean_frame(i, Y, U, V, model)
        out_c.stdin.write(np.concatenate([Yn.ravel(), Un.ravel(), Vn.ravel()]).tobytes())
        out_g.stdin.write(np.repeat(gray8(tc, 25, 135)[:, :, None], 3, 2).tobytes())
        out_n.stdin.write(np.repeat(np.clip(128 + sub * 20, 0, 255).astype(np.uint8)[:, :, None], 3, 2).tobytes())
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        canvas[40:580, :960] = cv2.resize(yuv_to_rgb(Y, U, V), (960, 540), interpolation=cv2.INTER_AREA)
        canvas[40:580, 960:] = cv2.resize(yuv_to_rgb(Yn, Un, Vn), (960, 540), interpolation=cv2.INTER_AREA)
        # enlarged detail: the palette position (gray) of the middle of the picture, 20 units from black to white
        cy, cx = 180, 320
        med = float(np.median(t[cy - 60:cy + 60, cx - 120:cx + 120]))
        for img, xo in ((gray8(t, med - 10, med + 10), 0), (gray8(tc, med - 10, med + 10), 960)):
            crop = img[cy - 60:cy + 60, cx - 120:cx + 120]
            canvas[620:1060, xo + 40:xo + 920] = np.repeat(cv2.resize(crop, (880, 440), interpolation=cv2.INTER_NEAREST)[:, :, None], 3, 2)
        canvas[40:1080, 958:962] = 255
        label(canvas, "Original", 16, 29)
        label(canvas, "Grain removed (the generator's grain, subtracted from each channel)", 976, 29)
        label(canvas, "frame %4d   %6.2f s     below: palette position (gray), middle of the picture, 20 units from "
                      "black to white, enlarged" % (i, i / 24.0), 16, 608, 0.6)
        out_cmp.stdin.write(canvas.tobytes())
        if i % 200 == 0:
            print("clean: frame %d" % i, flush=True)
    for p in (out_c, out_g, out_n, out_cmp):
        p.stdin.close()
        p.wait()
    print("clean: wrote cleaned.mp4, cleaned_gray.mp4, grain.mp4 and comparison_noise.mp4 in %s" % out)


# ---- figures
def step_figures(out):
    try:
        import matplotlib
    except ImportError:
        sys.exit("figures: needs matplotlib (python3 -m pip install matplotlib)")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch
    fdir = os.path.join(out, "figures")
    os.makedirs(fdir, exist_ok=True)
    pal = palette()
    f = json.load(open(os.path.join(out, "grain_fit.json")))
    cen, rt = np.array(f["centers"]), np.array(f["response"])
    rc = {c: np.array(v) for c, v in f["response_channels"].items()}
    keep = (cen > 30) & (cen < 130)
    TEXT, MUTED = "#222222", "#555555"

    # 1. the response of each channel against the palette's slope
    def slope(c, t):
        k = {"Y": 0, "U": 1, "V": 2}[c]
        return pal.yuv(t + 0.5)[k] - pal.yuv(t - 0.5)[k]
    tt = np.linspace(42, 105, 200)
    fig, ax = plt.subplots(figsize=(11, 6.4))
    fig.subplots_adjust(left=0.1, right=0.98, top=0.9, bottom=0.35)
    cols = {"Y": "#555555", "U": "#257de0", "V": "#d03535"}
    names = {"Y": "luma", "U": "Cb (blue difference)", "V": "Cr (red difference)"}
    ratio = {}
    for c in ("U", "V", "Y"):
        meas = np.interp(tt, cen[keep], rc[c][keep])
        pred = np.interp(tt, cen[keep], rt[keep]) * slope(c, tt)
        m = (tt >= 45) & (tt <= 85)
        ratio[c] = float(np.median(pred[m] / meas[m]))
        ax.plot(tt, meas, color=cols[c], lw=2.4, label=names[c] + ", measured")
        ax.plot(tt, pred, color=cols[c], lw=1.6, ls=(0, (5, 3)), label=names[c] + ", palette slope")
    ax.axhline(0, color="#888888", lw=0.8)
    ax.set_xlim(42, 105)
    ax.set_xlabel("position along the palette (t, arc length in 8-bit YUV units). The sky lies at 40-110, most of it at 40-90.", fontsize=11)
    ax.set_ylabel("change of the channel (8-bit levels)\nfor one unit of the generator's grain", fontsize=11)
    ax.grid(color="#e6e6e6", lw=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(frameon=False, fontsize=10, ncol=3, loc="upper left", bbox_to_anchor=(-0.08, -0.15))
    ax.set_title("How strongly the grain shows in each channel of the drone video, by place on the palette", loc="left",
                 fontsize=12.5, fontweight="bold")
    fig.text(0.02, 0.025, ("Fitted on flat pixels of every 7th frame. Solid: measured. Dashed: what moving the pixel along the palette curve predicts.\n"
                           "In the middle of the sky (positions 45-85) that gets Cb about right, but is about %.0f %% too steep for luma and %.0f %% for Cr,\n"
                           "so the first version over-corrected those two; the final cleaning uses the measured lines. A typical grain value is about\n"
                           "+-0.04 unit: about 3 levels in Cb, 0.7 in Cr and 0.4 in luma. In the sky, where the generator's value is high, luma and Cb go\n"
                           "down and Cr goes up (on the bright wing Cb and Cr reverse).") % (100 * (ratio["Y"] - 1), 100 * (ratio["V"] - 1)),
             fontsize=9.6, color=MUTED)
    fig.savefig(os.path.join(fdir, "clean_response_by_channel.png"), dpi=110, facecolor="white")
    plt.close(fig)
    print("figures: palette slope / measured response, positions 45-85: luma %.2f, Cb %.2f, Cr %.2f" % (ratio["Y"], ratio["U"], ratio["V"]))

    # 2. the palette and the first version's idea
    def rgb(t):
        y, u, v = pal.yuv(np.asarray(t, float))
        r = 1.164 * (y - 16) + 1.596 * (v - 128)
        g = 1.164 * (y - 16) - 0.392 * (u - 128) - 0.813 * (v - 128)
        b = 1.164 * (y - 16) + 2.017 * (u - 128)
        return np.clip(np.stack([r, g, b], -1) / 255, 0, 1)
    fig = plt.figure(figsize=(15, 8.3))
    fig.text(0.05, 0.965, "The first version: read each pixel's position on the color ramp, take the grain off the position, color the pixel again",
             fontsize=14, fontweight="bold", color=TEXT, va="top")
    fig.text(0.05, 0.915, "The drone video is a gray (heat) picture colored with a fixed ramp, and the grain was added to the gray picture before the coloring. The ramp below was\n"
                          "measured from the video itself: the typical color at each brightness. A pixel's position on it (t, arc length in 8-bit YUV units) stands in for\n"
                          "its gray value. The final version keeps the position, but subtracts from luma, Cb and Cr each its own measured amount (the response figure).",
             fontsize=10.5, color=MUTED, va="top")
    ax = fig.add_axes([0.05, 0.62, 0.90, 0.12])
    T = np.linspace(0, pal.tmax, 1200)
    ax.imshow(rgb(T)[None, :, :], aspect="auto", extent=[0, pal.tmax, 0, 1])
    ax.set_yticks([])
    ax.set_xlim(0, pal.tmax)
    ax.set_xlabel("position along the palette (t): cold end 0, hot end %.0f (the end of the measured ramp).   The two white marks are the examples below." % pal.tmax,
                  fontsize=10.5, color=MUTED)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    for lo, hi, lab in ((40, 110, "sky (40-110, most of it 40-90)"),
                        (150, 400, "bright wing and airliner (150-400; median about 340-360 in frames 100 and 1110)")):
        ax.plot([lo, hi], [1.12, 1.12], color="#444444", lw=6, solid_capstyle="butt", clip_on=False)
        ax.text((lo + hi) / 2, 1.28, lab, ha="center", fontsize=10, color=TEXT, clip_on=False)
    for t0, d, x0, title, note in ((60, 3, 0.05, "A sky pixel", "The grain of a frame moves sky pixels about 3 positions up or down (RMS)."),
                                   (350, 1, 0.55, "A pixel on the bright wing", "The same grain moves bright pixels about 1 position (RMS).")):
        ax.plot([t0, t0], [0.15, 0.85], color="white", lw=2.2)
        a2 = fig.add_axes([x0, 0.27, 0.40, 0.26])
        a2.set_xlim(0, 10)
        a2.set_ylim(0, 6)
        a2.axis("off")
        a2.text(0, 5.7, "%s (at t %d in the video)" % (title, t0 + d), fontsize=11.5, fontweight="bold", color=TEXT)
        a2.add_patch(plt.Rectangle((0.2, 2.2), 2.4, 2.2, color=rgb(t0 + d), ec="#333333"))
        a2.add_patch(plt.Rectangle((7.4, 2.2), 2.4, 2.2, color=rgb(t0), ec="#333333"))
        a2.text(1.4, 4.75, "1. in the video", ha="center", fontsize=10, color=MUTED)
        a2.text(1.4, 1.7, "t = %d" % (t0 + d), ha="center", fontsize=10.5, color=TEXT)
        a2.text(8.6, 4.75, "3. colored again", ha="center", fontsize=10, color=MUTED)
        a2.text(8.6, 1.7, "t = %d" % t0, ha="center", fontsize=10.5, color=TEXT)
        a2.text(5.0, 4.75, "2. position minus the grain's effect", ha="center", fontsize=10, color=MUTED)
        a2.text(5.0, 3.3, "%d  -  %d  =  %d" % (t0 + d, d, t0), ha="center", va="center", fontsize=12.5, color=TEXT)
        for xa, xb in ((2.7, 3.5), (6.5, 7.3)):
            a2.add_patch(FancyArrowPatch((xa, 3.3), (xb, 3.3), arrowstyle="-|>", mutation_scale=14, color="#777777"))
        dd = np.round(255 * (rgb(t0 + d) - rgb(t0))) + 0.0
        a2.text(0, 1.0, "the grain had added: red %+.0f, green %+.0f, blue %+.0f (8-bit levels); cleaning takes it off" % tuple(dd),
                fontsize=9.8, color=TEXT)
        a2.text(0, 0.35, note, fontsize=9.6, color=MUTED, va="top")
    a3 = fig.add_axes([0.05, 0.03, 0.90, 0.14])
    a3.axis("off")
    a3.text(0, 0.95, "Why read the position at all?", fontsize=11.5, color=TEXT, va="top", fontweight="bold")
    a3.text(0, 0.62, "The same grain changes the color in different ways at different places on the ramp: in the sky mostly blue, on the bright wing mostly red.\n"
                     "So both versions read each pixel's position first. The grain's effect on the position is the generator's value at the pixel times a measured response.\n"
                     "The color swatches look the same: the grain is subtle in color, and strong only in its pattern.", fontsize=10.5, color=MUTED, va="top")
    fig.savefig(os.path.join(fdir, "clean_palette.png"), dpi=110, facecolor="white")
    plt.close(fig)

    # 3. two frames: original, the grain, cleaned, with an enlarged detail
    model = load_model(out)
    stills = {1006: ((48, 150, 42, 70), "top-left corner"), 620: ((305, 190, 42, 84), "plain sky at the lower left")}
    for i, Y, U, V in yuv_frames(VIDEO, max(stills) + 1):
        if i not in stills:
            continue
        Yn, Un, Vn, t, tc, sub, _ = clean_frame(i, Y, U, V, model)
        fl, hb, ha, gr = flat(t), hp(t), hp(tc), hp(grain(i))
        (cy, cx, hh, hw), note = stills[i]
        sl = (slice(cy - hh, cy + hh), slice(cx - hw, cx + hw))
        med = float(np.median(t[sl]))
        medp = float(np.median(t[:, 80:560]))
        m = fl[sl]
        fig, axs = plt.subplots(2, 3, figsize=(18, 9.4))
        fig.subplots_adjust(left=0.01, right=0.99, top=0.87, bottom=0.02, wspace=0.04, hspace=0.14)
        axs[0, 0].imshow(t[:, 80:560], cmap="gray", vmin=medp - 8, vmax=medp + 8)
        axs[0, 0].set_title("Original, frame %d, as gray (palette position %.0f to %.0f)" % (i, medp - 8, medp + 8), fontsize=11.5)
        axs[0, 1].imshow(sub[:, 80:560], cmap="gray", vmin=-8, vmax=8)
        axs[0, 1].set_title("The noise: the generator's grain for this frame, as it was\nsubtracted from the Cb plane (8-bit levels, -8 black to +8 white)", fontsize=11.5)
        axs[0, 2].imshow(tc[:, 80:560], cmap="gray", vmin=medp - 8, vmax=medp + 8)
        axs[0, 2].set_title("Grain removed from the whole picture, same gray scale", fontsize=11.5)
        for ax in axs[0]:
            ax.add_patch(plt.Rectangle((cx - hw - 80, cy - hh), 2 * hw, 2 * hh, fill=False, ec="#ffd400", lw=1.6))
        axs[1, 0].imshow(t[sl], cmap="gray", vmin=med - 8, vmax=med + 8, interpolation="nearest")
        axs[1, 0].set_title("Detail (yellow box, %s), before" % note, fontsize=11)
        axs[1, 1].imshow(sub[sl], cmap="gray", vmin=-8, vmax=8, interpolation="nearest")
        axs[1, 1].set_title("The grain in the detail", fontsize=11)
        axs[1, 2].imshow(tc[sl], cmap="gray", vmin=med - 8, vmax=med + 8, interpolation="nearest")
        axs[1, 2].set_title("Detail after, same scale", fontsize=11)
        for ax in axs.ravel():
            ax.set_xticks([])
            ax.set_yticks([])
        fig.suptitle("MH370 drone video, frame %d: the Add Grain noise (Random Seed 0, frame index %d, 2/3 scale, blurred 8 px), "
                     "subtracted from the whole picture" % (i, i + OFFSET), fontsize=13, x=0.01, ha="left", fontweight="bold", y=0.985)
        fig.text(0.01, 0.935, "In the yellow box only (flat pixels, as palette position): fine-detail variance %.1f before, %.1f after (%.0f %% removed); "
                              "correlation with the grain %+.2f before, %+.2f after. What remains is mostly the codec's block pattern." % (
                                  hb[sl][m].var(), ha[sl][m].var(), 100 * (1 - ha[sl][m].var() / hb[sl][m].var()),
                                  np.corrcoef(hb[sl][m], gr[sl][m])[0, 1], np.corrcoef(ha[sl][m], gr[sl][m])[0, 1]), fontsize=11)
        fig.savefig(os.path.join(fdir, "clean_frame_%d.png" % i), dpi=100)
        plt.close(fig)

    # 4. the check over the clip
    rows = json.load(open(os.path.join(out, "grain_check.json")))
    fr = np.array([r["frame"] for r in rows])
    fig, axs = plt.subplots(2, 1, figsize=(14, 6.4), sharex=True)
    axs[0].plot(fr, [r["r_before"] for r in rows], color="#9a9a9a", lw=1.2, label="original")
    axs[0].plot(fr, [r["r_after"] for r in rows], color="#257de0", lw=1.2, label="grain removed")
    axs[0].set_ylabel("correlation of the picture's\nfine detail with the grain")
    axs[0].axhline(0, color="#888888", lw=0.6)
    axs[0].legend(frameon=False, loc="center left", bbox_to_anchor=(0.02, 0.68), ncol=2)
    axs[1].plot(fr, [r["sd_before"] for r in rows], color="#9a9a9a", lw=1.2)
    axs[1].plot(fr, [r["sd_after"] for r in rows], color="#257de0", lw=1.2)
    axs[1].set_ylabel("fine detail, RMS\n(palette units)")
    axs[1].set_xlabel("video frame (every 7th frame from 0, where the responses were fitted, and every 7th from 3, which no fit used)")
    for ax in axs:
        ax.grid(color="#e6e6e6", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.suptitle("The drone video's fine detail before and after subtracting the generator's grain (flat pixels, as palette position)",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(os.path.join(fdir, "clean_check.png"), dpi=110)
    plt.close(fig)
    print("figures: wrote clean_response_by_channel.png, clean_palette.png, clean_frame_620.png, clean_frame_1006.png, "
          "clean_check.png in %s" % fdir)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", nargs="?", default="all", choices=["palette", "fit", "check", "compression", "clean", "figures", "all"])
    ap.add_argument("--out", default=os.path.join(ROOT, "out", "clean"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cv2.setNumThreads(4)
    common.check_file(VIDEO)
    if a.step in ("palette", "all"):
        step_palette(a.out)
    if a.step in ("fit", "all"):
        step_fit(a.out)
    if a.step in ("check", "all"):
        step_check(a.out)
    if a.step in ("compression", "all"):
        step_compression(a.out)
    if a.step == "clean":
        step_clean(a.out)
    if a.step == "figures":
        step_figures(a.out)


if __name__ == "__main__":
    main()
