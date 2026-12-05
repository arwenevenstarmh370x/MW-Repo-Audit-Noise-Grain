"""Step 3: does the generator predict the noise of the 2014 "drone" video?

  python3 tools/drone_test.py search --frame 994 --offsets 0:2048      # about 5 minutes
  python3 tools/drone_test.py scan --offset 36 --step 7                 # about 6 minutes
The video is videos/drone.mp4; --video takes another copy.

Measured noise: the Cb plane (640x360) of the video, crop x 81-558, y 5-354 (the picture area), band-passed
(Gaussian 0.6 - Gaussian 2.5 px), minus its mean over frames 0-1488 (removes the scene and the screen-fixed overlay),
with the overlay's pixels masked.
Prediction for video frame f and an offset o: raw noise with frame index f + o and Random Seed 0 on a 1920x1080 grain
layer whose origin is the frame origin, shown at 2/3 (one Cb pixel = 3 grain pixels): blurred (--sigma grain px; search
1.2, scan 0.8, the values of the original runs), reduced
to the Cb grid, band-passed like the video.
search: one frame, every offset; three channel weights are fitted anew for each offset (and a +-1 px shift), so every
        wrong offset has the same freedom. Each wrong offset is a control.
scan:   one 5x5 x 3-channel filter fitted on frames 994 and 1026 at the given offset, then frozen; every step-th frame of
        0-1488 is scored at the offset and at control offsets, except frames with the noise phase of the fit frames
        ((frame + offset) mod 32 the same); then Random Seed, layer position and frames 1193-1198. A step of 7 covers
        all 32 noise phases; a step of 16 (the first run) covers only 2.
"""
import os
import sys
import argparse
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402
from common import VIDEOS, check_file, decode_yuv, dog, ncc  # noqa: E402

CROP = (81, 5, 478, 350)            # Cb plane: x, y, w, h
LAST = 1488                         # end of the first (normal-zoom) section
BAND = (0.6, 2.5)


def residuals(video, keep):
    """Band-passed Cb crops of the frames in `keep`, minus the mean over frames 0-LAST, overlay pixels masked."""
    x, y, w, h = CROP
    acc = np.zeros((h, w), np.float64)
    kept = {}
    n = 0
    for i, Y, U, V in decode_yuv(video, LAST + 1):
        r = dog(U[y:y + h, x:x + w], *BAND)
        acc += r
        n += 1
        if i in keep:
            kept[i] = r
    mean = acc / n
    mask = np.abs(mean) > 5.0 * np.median(np.abs(mean)) + 1e-6
    out = {}
    for i, r in kept.items():
        r = r - mean
        r[mask] = 0.0
        out[i] = r
    return out


def predicted(F, seed, rows, sigma=0.8, x_shift=0.0, y_shift=0.0, k=3):
    """Three band-passed raw-noise channels on the Cb grid for crop rows r0..r1 (with an 8 px margin)."""
    x, y, cw, ch = CROP
    r0, r1 = rows
    m = 8
    X0, X1, Y0, Y1 = x - m, x + cw + m, y + r0 - m, y + r1 + m
    gx0 = int(np.floor((X0 * k + x_shift) / 32.0)) * 32
    gx1 = int(np.ceil((X1 * k + x_shift) / 32.0)) * 32
    gy0, gy1 = int(Y0 * k + y_shift), int(Y1 * k + y_shift)
    raw = gen.raw_noise(F, seed, gx0, gy0, gx1 - gx0, gy1 - gy0, 3).astype(np.float32)
    a = int(X0 * k + x_shift) - gx0
    raw = raw[:, a:a + int((X1 - X0) * k)]
    out = []
    for c in range(3):
        g = cv2.GaussianBlur(raw[..., c], (0, 0), sigma) if sigma > 0 else raw[..., c]
        out.append(dog(cv2.resize(g, (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_AREA), *BAND))
    return np.stack(out), m


def search(args, R):
    r0, r1 = 100, 200
    a, b = [int(v) for v in args.offsets.split(":")]
    f = args.frame
    target = R[f][r0:r1].astype(np.float64)
    target = (target - target.mean()).ravel()
    res = []
    for o in range(a, b):
        if (o - a) % 256 == 0 and o > a:
            print("  offsets up to %d of %d done" % (o - 1, b - 1), flush=True)
        P, m = predicted(f + o, 0, (r0, r1), sigma=args.sigma)
        best = (-1.0, 0, 0)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                Q = P[:, m + dy:m + dy + (r1 - r0), m + dx:m + dx + CROP[2]].reshape(3, -1).T.astype(np.float64)
                Q = Q - Q.mean(0)
                c, *_ = np.linalg.lstsq(Q, target, rcond=None)
                best = max(best, (ncc(Q @ c, target), dx, dy))
        res.append((o, *best))
    res = np.array(res)
    order = np.argsort(-res[:, 1])
    print("frame %d, %d offsets: median NCC %.3f, sd %.3f" % (f, len(res), np.median(res[:, 1]), res[:, 1].std()))
    for i in order[:5]:
        print("  offset %4d: NCC %.3f (shift %+d, %+d)" % (res[i, 0], res[i, 1], res[i, 2], res[i, 3]))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        np.savetxt(args.out, res, delimiter=",", fmt=["%d", "%.5f", "%d", "%d"], header="offset,ncc,dx,dy", comments="")


def scan(args, R):
    r0, r1, rad, off = 20, 330, 2, args.offset
    fit = (994, 1026)
    controls = (off - 1, off + 1, off - 32, off + 32, off + 64)

    def X(F, seed=0, xs=0.0, ys=0.0):
        Q, m = predicted(F, seed, (r0, r1), sigma=args.sigma, x_shift=xs, y_shift=ys)
        A = np.stack([Q[c, m + dy:m + dy + (r1 - r0), m + dx:m + dx + CROP[2]].ravel() for c in range(3)
                      for dy in range(-rad, rad + 1) for dx in range(-rad, rad + 1)], 1).astype(np.float64)
        return A - A.mean(0)

    def y(f):
        t = R[f][r0:r1].astype(np.float64).ravel()
        return t - t.mean()
    A = np.vstack([X(f + off) for f in fit])
    b = np.concatenate([y(f) for f in fit])
    coef = np.linalg.lstsq(A, b, rcond=None)[0]
    print("filter fitted on frames %s at offset %d: NCC %.3f (%d coefficients)" % (fit, off, ncc(A @ coef, b), len(coef)))
    rows = []
    fit_phases = {(f + off) % 32 for f in fit}
    test = sorted(k for k in R if k % args.step == 0 and (k + off) % 32 not in fit_phases)
    print("held-out frames: every %d-th of 0-%d, %d frames, %d noise phases (fit phase %s left out)" % (
        args.step, LAST, len(test), len({(k + off) % 32 for k in test}), sorted(fit_phases)))
    for f in test:
        rows.append([f] + [ncc(X(f + o) @ coef, y(f)) for o in (off,) + controls])
    rows = np.array(rows)
    hi = rows[:, 2:].max(1)
    print("held-out frames: %d; offset %d above all five controls %s in %d; median %.3f (min %.3f, max %.3f)" % (
        len(rows), off, controls, (rows[:, 1] > hi).sum(), np.median(rows[:, 1]), rows[:, 1].min(), rows[:, 1].max()))
    for k, c in enumerate(controls):
        print("  control offset %4d: median %.3f, max %.3f" % (c, np.median(rows[:, 2 + k]), rows[:, 2 + k].max()))
    fs = [f for f in (578, 960, 1300) if f in R]
    print("Random Seed (seed XOR frame index), mean NCC over frames %s:" % fs,
          "  ".join("%d:%.3f" % (sd, np.mean([ncc(X(f + off, seed=sd) @ coef, y(f)) for f in fs]))
                    for sd in (0, 1, 2, 3, 7, 16, 32, 64, 99)))
    for axis in ("x", "y"):
        print("layer shift in %s (grain px):" % axis, "  ".join(
            "%+d:%.3f" % (s, np.mean([ncc(X(f + off, xs=s if axis == "x" else 0, ys=s if axis == "y" else 0) @ coef, y(f))
                                      for f in fs])) for s in (-64, -16, -6, -3, 0, 3, 6, 16, 64)))
    print("frames 1193-1198 with the layer moved by 0 | -240 | +240 grain px (= 0, +160, -160 video px):")
    for f in range(1193, 1199):
        print("  frame %d: %+.3f | %+.3f | %+.3f" % (f, *[ncc(X(f + off, xs=s) @ coef, y(f)) for s in (0, -240, 240)]))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        np.savetxt(args.out, rows, delimiter=",", fmt="%.5f", comments="",
                   header="frame,offset%d,%s" % (off, ",".join("offset%d" % c for c in controls)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", default=os.path.join(VIDEOS, "drone.mp4"))
    ap.add_argument("--out", default="")
    sub = ap.add_subparsers(dest="mode", required=True)
    s1 = sub.add_parser("search")
    s1.add_argument("--frame", type=int, default=994)
    s1.add_argument("--offsets", default="0:2048")
    s1.add_argument("--sigma", type=float, default=1.2, help="blur of the predicted grain, grain px")
    s2 = sub.add_parser("scan")
    s2.add_argument("--offset", type=int, default=36)
    s2.add_argument("--step", type=int, default=7)
    s2.add_argument("--sigma", type=float, default=0.8, help="blur of the predicted grain, grain px")
    args = ap.parse_args()
    check_file(args.video)
    if args.mode == "search":
        R = residuals(args.video, {args.frame})
        search(args, R)
    else:
        keep = {f for f in range(0, LAST + 1, args.step)} | {994, 1026, 578, 960, 1300} | set(range(1193, 1199))
        R = residuals(args.video, keep)
        scan(args, R)


if __name__ == "__main__":
    main()
