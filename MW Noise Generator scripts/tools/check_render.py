"""Step 1: does the re-implemented generator reproduce After Effects' Add Grain?

  python3 tools/check_render.py                      # uses the render crops in data/render_samples
  python3 tools/check_render.py --seed0 my_render_seed0.mov --seed7 my_render_seed7.mov   # your own renders
  python3 tools/check_render.py ... --speed my_render_speed0p25.mov                        # optional Test C

Test A (no generator needed): Random Seed 7 at frame k must equal Random Seed 0 at frame k XOR 7.
Test B: fit ONE linear filter (raw noise channels -> each of R, G, B) on frame 0 of the seed-0 render, then predict
other frames. A wrong frame index is the control.
Test C (optional): Animation Speed 0.25, Animate Smoothly off: frame k must be frame index floor(k / 4). With your own render: Add Grain default on a flat solid, Viewing
Mode = Final Output, the layer at the comp origin, lossless or ProRes 4444 output (aftereffects/ has a script).
"""
import os
import sys
import argparse
import subprocess
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402
from common import DATA, ncc  # noqa: E402


def load(path, n):
    if path.endswith(".npz"):
        d = np.load(path)
        return d["rgb16"][:n].astype(np.float64), int(d["layer_x0"]), int(d["layer_y0"])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt",
                          "rgb48le", "-"], capture_output=True, check=True).stdout
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout.strip().split(",")
    w, h = int(out[0]), int(out[1])
    a = np.frombuffer(raw, np.uint16).reshape(-1, h, w, 3)
    return a[:, 64:192, 64:256].astype(np.float64), 64, 64     # the same window as the samples in data/


def design(noise, r, ys, xs):
    cols = [noise[np.ix_(ys + dy, xs + dx)][..., c].ravel()
            for c in range(noise.shape[2]) for dy in range(-r, r + 1) for dx in range(-r, r + 1)]
    return np.stack(cols, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed0", default=os.path.join(DATA, "render_samples", "addgrain_seed0_frames0-47.npz"))
    ap.add_argument("--seed7", default=os.path.join(DATA, "render_samples", "addgrain_seed7_frames0-15.npz"))
    ap.add_argument("--speed", default="", help="render with Animation Speed 0.25, Animate Smoothly off")
    ap.add_argument("--radius", type=int, default=3)
    args = ap.parse_args()

    A, ax0, ay0 = load(args.seed0, 48)
    B, _, _ = load(args.seed7, 16)
    print("Test A: seed-7 frame k against all seed-0 frames 0-%d (green channel)" % (len(A) - 1))
    ok = 0
    for k in range(min(len(B), 16)):
        scores = [ncc(B[k, ..., 1], A[j, ..., 1]) for j in range(len(A))]
        best = int(np.argmax(scores))
        ok += best == (k ^ 7)
        print("  seed 7 frame %2d: best match seed-0 frame %2d (NCC %.3f); predicted %2d" % (k, best, scores[best], k ^ 7))
    print("  %d of %d frames match the prediction k XOR 7" % (ok, min(len(B), 16)))

    print("Test B: generator + one linear filter fitted on frame 0")
    h, w = A.shape[1:3]
    pad, r = 32, args.radius
    W = ((w + 2 * pad) // 32 + 1) * 32
    x0 = (ax0 - pad) // 32 * 32
    dx0 = ax0 - x0
    ys, xs = np.arange(pad, pad + h - 0)[r:-r][::2], np.arange(dx0, dx0 + w)[r:-r]

    def X(F):
        nz = gen.raw_noise(F, 0, x0, ay0 - pad, W, h + 2 * pad, 3)
        return design(nz, r, ys, xs)
    X0 = X(0)
    coefs = []
    for c in range(3):
        y = A[0, ..., c][np.ix_(ys - pad, xs - dx0)].ravel()
        coefs.append(np.linalg.lstsq(X0, y - y.mean(), rcond=None)[0])
        print("  fit on frame 0, channel %s: NCC %.3f" % ("RGB"[c], ncc(X0 @ coefs[-1], y)))
    worst, ctl_max = 1.0, 0.0
    for f in (1, 7, 31, 32, 33, 47):
        if f >= len(A):
            continue
        Xf, Xw = X(f), X(f + 1)
        res = [ncc(Xf @ coefs[c], A[f, ..., c][np.ix_(ys - pad, xs - dx0)].ravel()) for c in range(3)]
        ctl = [ncc(Xw @ coefs[c], A[f, ..., c][np.ix_(ys - pad, xs - dx0)].ravel()) for c in range(3)]
        print("  held-out frame %2d: NCC R %.3f G %.3f B %.3f | control (frame index + 1): %.3f %.3f %.3f" % (f, *res, *ctl))
        worst, ctl_max = min(worst, min(res)), max(ctl_max, max(abs(v) for v in ctl))

    if args.speed:
        S, _, _ = load(args.speed, 160)
        print("Test C: Animation Speed 0.25 render, green channel, filter of Test B")
        for k in (1, 3, 4, 7, 63, 64, 127, 128, 131, 159):
            if k >= len(S):
                continue
            yk = S[k, ..., 1][np.ix_(ys - pad, xs - dx0)].ravel()
            print("  frame %3d: frame index %2d (floor(k/4)) NCC %.3f | frame index %3d (k) NCC %.3f" % (
                k, k // 4, ncc(X(k // 4) @ coefs[1], yk), k, ncc(X(k) @ coefs[1], yk)))
    else:
        print("Test C: not run (it needs your own render with Animation Speed 0.25: --speed FILE)")
    passed = ok == min(len(B), 16) and worst >= 0.90 and ctl_max <= 0.10
    print("%s: Test A %d of %d; Test B lowest held-out NCC %.3f, largest control %.3f" % (
        "PASS" if passed else "FAIL", ok, min(len(B), 16), worst, ctl_max))


if __name__ == "__main__":
    main()
