"""Drone frames 1083 and 1132 (00:45 and 00:47): which frame's grain does each part of frame 1083 carry?

  python3 tools/paste_check.py --out out/paste_check.csv --png out/paste_check.png      # under a minute

The airliner of frame 1083 is the airliner of frame 1132, shrunk to 0.86x and pasted in (see docs/PASTE.md). The
generator predicts the grain of every frame: frame f carries frame index f + 36 (Random Seed 0). So frame 1083 should
carry index 1119 where it is its own picture, and index 1168 (frame 1132's grain), shrunk and moved with the airliner,
where the pasted part is. This tool predicts both and measures, place by place, which one the video holds.

Measured grain: as in drone_test.py (Cb plane, band-pass, mean of frames 0-1488 subtracted, overlay masked).
Predictions: one 5 x 5 x 3 filter fitted on frames 994 and 1026 (as drone_test.py scan), applied to the generator's
raw noise for the frame index; the pasted prediction is warped with the paste transform before the band-pass.
Paste transform (frame 1132 -> frame 1083, full-resolution luma pixels, pixel centers at integers):
  x_1083 = s (cos r x_1132 - sin r y_1132) + tx,  y_1083 = s (sin r x_1132 + cos r y_1132) + ty
  s = 0.85964, r = -0.012163 deg, tx = 76.396, ty = 16.024 (fitted on the airliner's pixels, not on the grain).
Zones: distance from the airliner's outline in frame 1083 (luma above 65, the largest bright part), in luma pixels.
Controls: frame 1084 (the next frame, no paste), and frame indices 1167, 1169 (neighbor noise pictures) and 1232
(the same noise picture with the strips in another order) for the pasted prediction.
"""
import os
import sys
import argparse
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402
import drone_test as D  # noqa: E402
from common import VIDEOS, check_file, decode_gray, dog, ncc  # noqa: E402

OFFSET = 36
T = (0.85964, np.radians(-0.012163), 76.396, 16.024)
ZONES = [(0, 40), (40, 80), (80, 110), (110, 150), (150, 250), (250, 2000)]


def raw_on_grid(F, sigma=0.8, k=3):
    """Generator noise for frame index F, blurred and area-averaged to the Cb crop grid (with margin m), 3 channels,
    NOT band-passed. Same geometry as drone_test.predicted."""
    x, y, cw, ch = D.CROP
    m = 8
    X0, X1, Y0, Y1 = x - m, x + cw + m, y - m, y + ch + m
    gx0 = int(np.floor(X0 * k / 32.0)) * 32
    gx1 = int(np.ceil(X1 * k / 32.0)) * 32
    raw = gen.raw_noise(F, 0, gx0, Y0 * k, gx1 - gx0, (Y1 - Y0) * k, 3).astype(np.float32)
    a = X0 * k - gx0
    raw = raw[:, a:a + (X1 - X0) * k]
    return np.stack([cv2.resize(cv2.GaussianBlur(raw[..., c], (0, 0), sigma), (X1 - X0, Y1 - Y0),
                                interpolation=cv2.INTER_AREA) for c in range(3)]), m


def fit_filter(R):
    """The 5 x 5 x 3 filter of drone_test.py scan, fitted on frames 994 and 1026 at the offset."""
    rad, ys = 2, slice(0, D.CROP[3])
    A, b = [], []
    for f in (994, 1026):
        U, m = raw_on_grid(f + OFFSET)
        Q = np.stack([dog(U[c], *D.BAND) for c in range(3)])
        A.append(np.stack([Q[c, m + dy:m + dy + D.CROP[3], m + dx:m + dx + D.CROP[2]].ravel() for c in range(3)
                           for dy in range(-rad, rad + 1) for dx in range(-rad, rad + 1)], 1))
        t = R[f][ys].astype(np.float64).ravel()
        b.append(t - t.mean())
    A = np.vstack(A)
    coef = np.linalg.lstsq(A - A.mean(0), np.concatenate(b), rcond=None)[0]
    return coef.reshape(3, 5, 5).astype(np.float32)


def filtered(F, K):
    """Unband-passed predicted grain for index F on the crop grid with margin: sum of the 3 filtered channels."""
    U, m = raw_on_grid(F)
    return sum(cv2.filter2D(U[c], -1, K[c], borderType=cv2.BORDER_CONSTANT) for c in range(3)), m


def crop_matrix(T):
    """The paste transform in Cb-crop-with-margin coordinates (frame 1132 -> frame 1083)."""
    s, r, tx, ty = T
    Tm = np.array([[s * np.cos(r), -s * np.sin(r), tx], [s * np.sin(r), s * np.cos(r), ty], [0, 0, 1]])
    m = 8
    x0, y0 = D.CROP[0] - m, D.CROP[1] - m
    L = np.array([[2, 0, 2 * x0 + 0.5], [0, 2, 2 * y0 + 0.5], [0, 0, 1]])   # crop-with-margin -> luma
    return (np.linalg.inv(L) @ Tm @ L)[:2].astype(np.float32)


def band(img, m):
    return dog(img, *D.BAND)[m:m + D.CROP[3], m:m + D.CROP[2]]


def local_ncc(a, b, w, s=8.0):
    g = lambda z: cv2.GaussianBlur(z.astype(np.float32), (0, 0), s)
    W = g(w) + 1e-6
    ma, mb = g(w * a) / W, g(w * b) / W
    cab = g(w * a * b) / W - ma * mb
    va, vb = g(w * a * a) / W - ma * ma, g(w * b * b) / W - mb * mb
    return cab / np.sqrt(np.maximum(va * vb, 1e-12))


def zones(video, f):
    """Distance (luma px) from the airliner outline in frame f, on the Cb crop grid; and the airliner mask."""
    Y = decode_gray(video, [f])[f]
    m = (Y > 65).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    air = (lab == big).astype(np.uint8)
    dist = cv2.distanceTransform(1 - air, cv2.DIST_L2, 5)
    x, y, cw, ch = D.CROP
    d = cv2.resize(dist, (640, 360), interpolation=cv2.INTER_AREA)[y:y + ch, x:x + cw]
    a = cv2.resize(air.astype(np.float32), (640, 360), interpolation=cv2.INTER_AREA)[y:y + ch, x:x + cw] > 0.01
    return d, a


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", default=os.path.join(VIDEOS, "drone.mp4"))
    ap.add_argument("--out", default="")
    ap.add_argument("--png", default="")
    a = ap.parse_args()
    check_file(a.video)
    R = D.residuals(a.video, {994, 1026, 1083, 1084, 1132})
    K = fit_filter(R)
    M = crop_matrix(T)
    valid = {f: (R[f] != 0).astype(np.float32) for f in R}          # overlay pixels were set to 0

    def own(f):
        U, m = filtered(f + OFFSET, K)
        return band(U, m)

    def pasted(F):
        U, m = filtered(F, K)
        h, w = U.shape
        return band(cv2.warpAffine(U, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT), m)

    dist, air = zones(a.video, 1083)
    preds = {"own 1119": own(1083), "pasted 1168": pasted(1168), "pasted 1167": pasted(1167),
             "pasted 1169": pasted(1169), "pasted 1232": pasted(1232)}
    rows = []
    print("frame 1083 against each prediction, by distance from the airliner outline (luma px); airliner body left out")
    print("  zone        pixels " + " ".join("%12s" % k for k in preds))
    for lo, hi in ZONES:
        z = (dist >= lo) & (dist < hi) & ~air & (valid[1083] > 0)
        vals = [ncc(R[1083][z], p[z]) for p in preds.values()]
        rows.append([1083, lo, hi, int(z.sum())] + vals)
        print("  %4d-%-5d %7d " % (lo, hi, z.sum()) + " ".join("%12.3f" % v for v in vals))
    print("control, frame 1084 (no paste): own index 1120 and frame 1132's grain carried the same way")
    p_own84, p_cross84 = own(1084), preds["pasted 1168"]
    for lo, hi in ZONES:
        z = (dist >= lo) & (dist < hi) & ~air & (valid[1084] > 0)
        v1, v2 = ncc(R[1084][z], p_own84[z]), ncc(R[1084][z], p_cross84[z])
        rows.append([1084, lo, hi, int(z.sum()), v1, v2, np.nan, np.nan, np.nan])
        print("  %4d-%-5d %7d %12.3f %12.3f" % (lo, hi, z.sum(), v1, v2))
    print("frame 1132 (the source) against its own grain, index 1168, by distance from its own airliner")
    d32, a32 = zones(a.video, 1132)
    p32 = own(1132)
    for lo, hi in ZONES:
        z = (d32 >= lo) & (d32 < hi) & ~a32 & (valid[1132] > 0)
        v = ncc(R[1132][z], p32[z])
        rows.append([1132, lo, hi, int(z.sum()), v, np.nan, np.nan, np.nan, np.nan])
        print("  %4d-%-5d %7d %12.3f" % (lo, hi, z.sum(), v))
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        np.savetxt(a.out, np.array(rows), delimiter=",", fmt="%.4f", comments="",
                   header="frame,dist_lo,dist_hi,pixels," + ",".join(k.replace(" ", "_") for k in preds))
    if a.png:
        lo_own = local_ncc(R[1083], preds["own 1119"], valid[1083])
        lo_cross = local_ncc(R[1083], preds["pasted 1168"], valid[1083])
        Y = decode_gray(a.video, [1083])[1083]
        x, y, cw, ch = D.CROP
        base = cv2.resize(Y, (640, 360), interpolation=cv2.INTER_AREA)[y:y + ch, x:x + cw] / 255.0
        img = np.dstack([base] * 3) * 0.45
        own_w = np.clip((lo_own - 0.15) / 0.5, 0, 1)[..., None]
        cross_w = np.clip((lo_cross - 0.15) / 0.5, 0, 1)[..., None]
        img = img * (1 - 0.7 * np.maximum(own_w, cross_w)) + 0.7 * (own_w * np.array([0.92, 0.55, 0.15]) +
                                                                     cross_w * np.array([0.15, 0.45, 0.95]))
        img = cv2.resize(np.clip(img, 0, 1), (cw * 2, ch * 2), interpolation=cv2.INTER_NEAREST)
        os.makedirs(os.path.dirname(os.path.abspath(a.png)), exist_ok=True)
        cv2.imwrite(a.png, (img * 255).astype(np.uint8))
        print("map: %s (blue: frame 1083's own grain, index 1119; orange: frame 1132's grain, index 1168, carried by "
              "the pasted airliner)" % a.png)


if __name__ == "__main__":
    main()
