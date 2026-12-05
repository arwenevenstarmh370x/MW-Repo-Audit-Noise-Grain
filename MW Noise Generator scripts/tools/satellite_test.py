"""Step 4: does the generator predict the noise of the 2014 "satellite" video?

  python3 tools/satellite_test.py search --pictures 13:29:2 --stripe -3        # about 15 minutes
  python3 tools/satellite_test.py holdout --key 29 --sv 2.05 --offset 2074    # about 25 minutes
The video is the 2D copy videos/satellite_2d.mp4, the closest copy of the upload that is available. --view eye uses
the left eye of the stereo copy videos/satellite.mp4 instead (the same picture squeezed to half width; a check).
Geometry values are in left-eye pixels (640 across); on the 2D copy x coordinates are doubled. --video takes another
copy.

Measured noise: the 2D copy (1280 x 720), or with --view eye the left eye (x 0-639) of the stereo copy, at the first
frame of each picture (frame 4g; the video shows a new picture every 4 frames), minus the temporal median of its hold
(a stretch where the background photo stands still), band-passed (Gaussian 1 - Gaussian 6 left-eye px; on the 2D copy
twice as wide across, so the band is the same in scene units). The airliner track is data/satellite_airliner_track.csv.
Earlier measurements (pattern analysis): the noise layer moves with the airliner; its stripes are 39.8 left-eye px
wide with edges at airliner x + 21 + 40 c; blocks of 32 pictures start at picture 31. A patch is the inner 24 px of one
stripe (8-32 px from its left edge), rows 30-689, rows near the airliner left out.
Prediction: raw noise of one 32-px column (column key K, noise picture (g + 1) mod 32, Random Seed 0), Add Grain's
default filter (data/addgrain_default_filter.json), luma mix, resampled to eye pixels (39.8/32 across, sv px per grain
row down), band-passed like the video.
search:  one stripe in several pictures of ONE block (same key in all), the layer shifted between pictures by the
         airliner track; all 2,048 keys; vertical scale sv from a list; every vertical offset. Every wrong key is a control.
holdout: with the key, scale and offset found, the XOR rule key(stripe c, block b) = (A + c) XOR (H0 + b): H0 from other
         stripes of block 0, then keys predicted for blocks 1-4 with nothing fitted, against N random keys each
         (distinct, never the predicted key, random seed 7). Each score is the best of 5 vertical positions (+-2 px)
         around the fixed geometry, for the prediction and for every control alike.
"""
import os
import sys
import argparse
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402
from common import DATA, VIDEOS, check_file, decode_gray, dog, grain_rgb, load_filter  # noqa: E402

# Pictures in which the background photo stands still. Six starts corrected on 2026-11-29 (GitHub issue 1, DrestinBlack):
# the first picture of those holds still had the end of a camera pan (60, 112, 147, 196, 213, 284 were 59, 110, 146,
# 195, 212, 283).
HOLDS = [(0, 51), (60, 99), (112, 139), (147, 186), (196, 206), (213, 276), (284, 327), (329, 356), (364, 409)]
STRIPE, S0, NY = 39.8, 21.0, 1600
XS = 1          # view pixels per left-eye pixel across: 1 for the left eye of the stereo copy, 2 for the 2D copy
LAYER = "airliner"   # "airliner": the noise layer moves with the airliner; "frame": it stays fixed to the frame
REF = None           # with LAYER "frame": the airliner place (x, y) that fixes the layer, the first picture's
XSHIFT = 0.0         # with LAYER "frame": sideways position of the strip edges, left-eye px (scan 0-39.8)
_cache = {}


def bp(img):
    """Band-pass Gaussian(1) - Gaussian(6) in left-eye pixels: on the 2D copy the widths across are doubled, so the
    band is the same in scene units. With XS = 1 this is common.dog(img, 1.0, 6.0)."""
    out = []
    for s in (1.0, 6.0):
        k, kx = int(2 * np.ceil(3 * s) + 1), int(2 * np.ceil(3 * s * XS) + 1)
        out.append(cv2.GaussianBlur(img.astype(np.float32), (kx, k), sigmaX=s * XS, sigmaY=s, borderType=cv2.BORDER_REFLECT))
    return out[0] - out[1]


def track():
    t = np.genfromtxt(os.path.join(DATA, "satellite_airliner_track.csv"), delimiter=",", names=True, dtype=None,
                      encoding="utf-8")
    return {int(r["g"]): (float(r["x"]), float(r["y"])) for r in t}


def hold_residual(video, g):
    for a, b in HOLDS:
        if a <= g <= b:
            if (a, b) not in _cache:
                pics = decode_gray(video, [4 * k for k in range(a, b + 1)], crop=(0, 0, 640 * XS, 720))
                med = np.median(np.stack(list(pics.values())), 0)
                _cache[(a, b)] = {f // 4: bp(p - med) for f, p in pics.items()}
            return _cache[(a, b)][g]
    return None


def patch(video, g, c, tr):
    xa, ya = tr.get(g, (np.nan, np.nan))
    res = hold_residual(video, g)
    if res is None or not np.isfinite(xa):
        return None
    lx, ly = (xa, ya) if LAYER == "airliner" else REF
    edge = XS * (lx + S0 + XSHIFT + STRIPE * c)   # in view pixels
    x0 = int(round(edge + 8 * XS))
    if x0 < 2 * XS or x0 + 24 * XS > 638 * XS:
        return None
    rows = np.arange(30, 690)
    keep = np.abs(rows - ya) > 70 if abs(XS * xa - (x0 + 12 * XS)) < 90 * XS else np.ones(len(rows), bool)
    return res[rows][:, x0:x0 + 24 * XS].astype(np.float64), keep, x0 - edge, ly


def lum_column(K, low, filt):
    raw = gen.column(low, 0, K, -256, NY + 256)
    pad = np.zeros((raw.shape[0], 48, 3), np.float32)
    pad[:, 8:40] = raw
    g = grain_rgb(pad, filt)
    return np.ascontiguousarray((0.299 * g[..., 0] + 0.587 * g[..., 1] + 0.114 * g[..., 2])[:, 8:40])


def to_eye(lum, sv, xoff):
    ne = int(lum.shape[0] * sv)
    gy = (np.arange(ne, dtype=np.float32) + 0.5) / sv - 0.5
    gx = (np.arange(24 * XS, dtype=np.float32) + xoff + 0.5) * 32.0 / (STRIPE * XS) - 0.5
    mx, my = np.meshgrid(gx, gy)
    return bp(cv2.remap(lum, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)).astype(np.float64)


def series(P, keep, Q):
    """For every vertical offset t of Q: the weighted numerator and variance terms of NCC(P, Q[t:t+h])."""
    h = P.shape[0]
    w = keep.astype(np.float64)[:, None] * np.ones((1, P.shape[1]))
    Pm = (P - (P * w).sum() / w.sum()) * w
    n = Q.shape[0] - h + 1
    num, s1, s2 = np.zeros(n), np.zeros(n), np.zeros(n)
    L = 1 << int(np.ceil(np.log2(Q.shape[0] + h)))
    for j in range(P.shape[1]):
        fq, fw = np.fft.rfft(Q[:, j], L), np.fft.rfft(w[::-1, j], L)
        num += np.fft.irfft(fq * np.fft.rfft(Pm[::-1, j], L), L)[h - 1:h - 1 + n]
        s1 += np.fft.irfft(fq * fw, L)[h - 1:h - 1 + n]
        s2 += np.fft.irfft(np.fft.rfft(Q[:, j] ** 2, L) * fw, L)[h - 1:h - 1 + n]
    return num, np.maximum(s2 - s1 ** 2 / w.sum(), 1e-12), float((Pm ** 2).sum())


def joint(parts, K, filt, svs):
    """Best joint NCC over sv and offset. parts: list of (P, keep, xoff, y_airliner, noise picture)."""
    cols = {}
    best = (-1.0, 0.0, 0)
    y0 = parts[0][3]
    d = [int(round(p[3] - y0)) for p in parts]
    for sv in svs:
        acc = None
        for (P, keep, xoff, ya, low), dg in zip(parts, d):
            if low not in cols:
                cols[low] = lum_column(K, low, filt)
            num, var, pe = series(P, keep, to_eye(cols[low], sv, xoff))
            if acc is None:
                lo, hi = max(d), len(num) + min(d)
                acc = [np.zeros(hi - lo), np.zeros(hi - lo), 0.0, lo]
            t = np.arange(acc[3], acc[3] + len(acc[0]))
            acc[0] += num[t - dg]
            acc[1] += var[t - dg]
            acc[2] += pe
        r = acc[0] / np.sqrt(acc[2] * acc[1])
        k = int(np.argmax(r))
        if r[k] > best[0]:
            best = (float(r[k]), sv, int(acc[3] + k))
    return best


def fixed(parts, keyfun, filt, sv, t_ref, y_ref, slack=2):
    """Joint NCC at a FIXED geometry: offset of a picture = t_ref - round(y_airliner - y_ref), +-slack px."""
    cols, best = {}, -1.0
    for s in range(-slack, slack + 1):
        n_ = v_ = p_ = 0.0
        for (P, keep, xoff, ya, low, g) in parts:
            K = keyfun(g)
            if (K, low) not in cols:
                cols[(K, low)] = lum_column(K, low, filt)
            Q = to_eye(cols[(K, low)], sv, xoff)
            t = t_ref - int(round(ya - y_ref)) + s
            h = P.shape[0]
            if t < 0 or t + h > Q.shape[0]:
                continue
            w = keep.astype(np.float64)[:, None] * np.ones((1, P.shape[1]))
            Pm = (P - (P * w).sum() / w.sum()) * w
            Qw = Q[t:t + h]
            Qm = (Qw - (Qw * w).sum() / w.sum()) * w
            n_ += (Pm * Qm).sum()
            v_ += (Qm ** 2).sum()
            p_ += (Pm ** 2).sum()
        if v_ > 0:
            best = max(best, n_ / np.sqrt(v_ * p_))
    return best


def gather(video, gs, c, tr, with_g=False):
    out = []
    for g in gs:
        p = patch(video, g, c, tr)
        if p is not None:
            out.append(p + ((g + 1) % 32,) + ((g,) if with_g else ()))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", choices=["2d", "eye"], default="2d",
                    help="2d: the 2D copy (default); eye: the left eye of the stereo copy (half the samples across)")
    ap.add_argument("--video", default="", help="default: videos/satellite_2d.mp4, or videos/satellite.mp4 for --view eye")
    ap.add_argument("--layer", choices=["airliner", "frame"], default="airliner",
                    help="control: 'frame' fixes the noise layer to the frame (at the first picture's place) instead of "
                         "moving it with the airliner")
    ap.add_argument("--x-shift", type=float, default=0.0, help="with --layer frame: strip edge position, left-eye px")
    ap.add_argument("--out", default="")
    sub = ap.add_subparsers(dest="mode", required=True)
    s1 = sub.add_parser("search")
    s1.add_argument("--pictures", default="13:29:2", help="first:last:step, inclusive, inside one block")
    s1.add_argument("--stripe", type=int, default=-3)
    s1.add_argument("--sv", default="2.05,2.49")
    s1.add_argument("--keys", default="0:2048")
    s2 = sub.add_parser("holdout")
    for a, d in (("--key", 29), ("--stripe", -3), ("--offset", 2074), ("--ref-picture", 13), ("--controls", 200)):
        s2.add_argument(a, type=int, default=d)
    s2.add_argument("--sv", type=float, default=2.05)
    args = ap.parse_args()
    global XS, LAYER, XSHIFT, REF
    XS = 2 if args.view == "2d" else 1
    LAYER, XSHIFT = args.layer, args.x_shift
    if not args.video:
        args.video = os.path.join(VIDEOS, "satellite_2d.mp4" if XS == 2 else "satellite.mp4")
    check_file(args.video)
    print("view: %s (%d view pixel(s) per left-eye pixel across)" % (args.view, XS))
    tr, filt = track(), load_filter()

    if args.mode == "search":
        a, b, st = [int(v) for v in args.pictures.split(":")]
        gs = list(range(a, b + 1, st))
        REF = tr[gs[0]]
        print("noise layer: %s%s" % (LAYER, "" if LAYER == "airliner" else
              " (fixed at the airliner place of picture %d, strip edges shifted %.1f px)" % (gs[0], XSHIFT)))
        if len({(g + 1) // 32 for g in gs}) != 1:
            raise SystemExit("the pictures span more than one block of 32")
        parts = gather(args.video, gs, args.stripe, tr)
        print("pictures %s, stripe %d: %d patches" % (gs, args.stripe, len(parts)), flush=True)
        svs = [float(v) for v in args.sv.split(",")]
        k0, k1 = [int(v) for v in args.keys.split(":")]
        rows = []
        for K in range(k0, k1):
            rows.append((K, *joint(parts, K, filt, svs)))
            if K % 256 == 255:
                print("  keys up to %d done" % K, flush=True)
        rows = np.array(rows)
        o = np.argsort(-rows[:, 1])
        print("all %d keys: median NCC %.3f, sd %.3f" % (len(rows), np.median(rows[:, 1]), rows[:, 1].std()))
        for i in o[:5]:
            print("  key %4d: NCC %.3f (sv %.2f, offset %d)" % (rows[i, 0], rows[i, 1], rows[i, 2], rows[i, 3]))
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            np.savetxt(args.out, rows, delimiter=",", fmt=["%d", "%.5f", "%.3f", "%d"], header="key,ncc,sv,offset",
                       comments="")
        return

    REF = tr[args.ref_picture]
    y_ref = tr[args.ref_picture][1]
    rng = np.random.default_rng(7)
    gs0 = list(range(13, 30, 2))
    base = gather(args.video, gs0, args.stripe, tr, with_g=True)
    print("check, the found key at the fixed geometry: NCC %.3f" % fixed(base, lambda g: args.key, filt, args.sv,
                                                                       args.offset, y_ref), flush=True)
    stripes = [-5, -4, -2, -1, 1]
    total = np.zeros(64)
    for c in stripes:
        parts = gather(args.video, gs0, c, tr, with_g=True)
        sc = np.array([fixed(parts, lambda g, H=H, c=c: (((args.key ^ H) - args.stripe) + c) ^ H, filt, args.sv,
                             args.offset, y_ref) for H in range(64)])
        total += sc
        o = np.argsort(-sc)
        print("block 0, stripe %+d: best H0 %s, NCC %s" % (c, list(o[:3]), [round(float(sc[i]), 4) for i in o[:3]]),
              flush=True)
    H0 = int(np.argmax(total))
    A = (args.key ^ H0) - args.stripe
    print("H0 = %d, A = %d: frame index of picture g = 32 x H0 + 1 + g in block 0" % (H0, A))
    print("blocks 1-4, nothing fitted: predicted key NCC | %d random keys at the same geometry" % args.controls)
    wins = tests = 0
    for b, gs in [(1, range(31, 52, 2)), (2, range(63, 95, 3)), (3, range(95, 127, 3)), (4, range(127, 159, 3))]:
        for c in (-4, -3, -2, -1, 1, 2):
            parts = gather(args.video, list(gs), c, tr, with_g=True)
            if len(parts) < 3:
                continue
            key = (A + c) ^ (H0 + b)
            pred = fixed(parts, lambda g, key=key: key, filt, args.sv, args.offset, y_ref)
            others = np.setdiff1d(np.arange(2048), [key])
            ctrl = [fixed(parts, lambda g, K=int(K): K, filt, args.sv, args.offset, y_ref)
                    for K in rng.choice(others, args.controls, replace=False)]
            above = sum(pred > x for x in ctrl)
            tests += 1
            wins += above == len(ctrl)
            print("  block %d, stripe %+d, %2d pictures: key %4d NCC %.3f | random median %.3f, max %.3f; above %d of %d"
                  % (b, c, len(parts), (A + c) ^ (H0 + b), pred, np.median(ctrl), max(ctrl), above, len(ctrl)), flush=True)
    print("predicted key above every random key in %d of %d tests" % (wins, tests))


if __name__ == "__main__":
    main()
