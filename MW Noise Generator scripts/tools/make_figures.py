"""Make the explanation figures in docs/figures/ (needs matplotlib: python3 -m pip install matplotlib).

  python3 tools/make_figures.py --search out/drone_search.csv --scan out/drone_scan.csv \
      --holdout out/satellite-holdout.txt --outdir docs/figures                            # about a minute

  strips.png      how the grain repeats: the strip order of one noise picture in successive blocks of 32 frames
  offsets.png     all 2,048 frame offsets tried on drone frame 994 (needs the CSV of drone_test.py search)
  strength.png    every held-out test: the 206 drone frames of drone_test.py scan (its CSV) and the 24 satellite
                  tests of satellite_test.py holdout (its printed output, as tools/run.sh saves it)
  grain.png       measured grain beside the generator's prediction and a control, for held-out drone frame 960
  paste.png       frames 1132 and 1083, and the map of whose grain frame 1083 holds
"""
import os
import re
import sys
import argparse
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402
import drone_test as D  # noqa: E402
import paste_check as P  # noqa: E402
from common import VIDEOS, decode_gray, dog, ncc  # noqa: E402

os.environ.setdefault("MPLCONFIGDIR", os.path.join(os.environ.get("TMPDIR", "/tmp"), "mpl"))
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

SMOOTH = float(os.environ.get("GRAIN_SMOOTH", "3.5"))   # display smoothing of grain.png, Cb px
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#dddddd"
CMAP = LinearSegmentedColormap.from_list("div", [BLUE, "#f3f3f3", ORANGE])
plt.rcParams.update({"font.size": 11, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})


def strips(path):
    n = 16
    rows = [(0, "one block of 32 frames: one of the 32 noise pictures, its strips in order"),
            (1, "the same noise picture 32 frames later: strip c now holds strip c XOR 1"),
            (2, "64 frames later: strip c holds strip c XOR 2"),
            (3, "96 frames later: strip c holds strip c XOR 3")]
    ramp = plt.get_cmap("Blues")(np.linspace(0.25, 0.95, n))
    fig, ax = plt.subplots(figsize=(10, 4.4), layout="constrained")
    for r, (u, label) in enumerate(rows):
        y = (len(rows) - 1 - r) * 1.35
        for c in range(n):
            src = c ^ u
            ax.add_patch(plt.Rectangle((c, y), 0.92, 0.9, color=ramp[src], lw=0))
            ax.text(c + 0.46, y + 0.45, str(src), ha="center", va="center", fontsize=9,
                    color="white" if src > 7 else INK)
        ax.text(0, y + 1.0, label, fontsize=10.5, color=INK, va="bottom")
    ax.set_xlim(-0.2, n + 0.2)
    ax.set_ylim(-1.3, len(rows) * 1.35 + 0.2)
    ax.axis("off")
    fig.suptitle("How the grain repeats: the same 32 noise pictures, with their 32-pixel strips in a new order",
                 fontsize=12.5, color=INK, x=0.02, ha="left")
    ax.text(0, -0.55, "16 strips shown. The number says which strip of the first block it holds. The new order "
            "follows the frame number\n(XOR with the number of the block). Camera noise is new random noise in every "
            "frame and never comes back like this.", fontsize=9.5, color=INK2, va="top")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def offsets(csv, path):
    d = np.genfromtxt(csv, delimiter=",", names=True)
    o, v = d["offset"].astype(int), d["ncc"]
    best = int(o[np.argmax(v)])
    others = v[o != best]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.vlines(o[o != best], 0, others, color="#9a9a9a", lw=0.6)
    ax.vlines([best], 0, [v.max()], color=BLUE, lw=2)
    ax.plot([best], [v.max()], "o", color=BLUE, ms=8)
    ax.annotate("video frame + %d: %.3f" % (best, v.max()), (best, v.max()), xytext=(best + 60, v.max() - 0.004),
                color=INK, fontsize=11, va="center")
    ax.axhline(others.max(), color=INK2, lw=0.8, ls="--")
    ax.text(1100, others.max() + 0.004, "best of the other 2,047: %.3f; median %.3f" % (others.max(), np.median(others)),
            color=INK2, fontsize=10)
    ax.set_xlim(-20, 2068)
    ax.set_ylim(0, v.max() * 1.18)
    ax.set_xlabel("frame offset tried (After Effects frame number minus video frame number)")
    ax.set_ylabel("match with the measured grain (NCC)")
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_title("Drone frame 994: all 2,048 frame offsets of the generator tried, one fits", loc="left", fontsize=12.5,
                 color=INK)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


HOLD = re.compile(r"block (\d), stripe ([+-]\d),\s+\d+ pictures: key\s+\d+ NCC ([-\d.]+) \| random median ([-\d.]+), "
                  r"max ([-\d.]+); above (\d+) of (\d+)")


def strength(scan_csv, holdout_txt, path):
    d = np.genfromtxt(scan_csv, delimiter=",", names=True)
    names = d.dtype.names
    f, right = d["frame"], d[names[1]]
    wrong = np.stack([d[n] for n in names[2:]], 1)
    won = int((right > wrong.max(1)).sum())
    with open(holdout_txt) as fh:
        rows = [m.groups() for m in HOLD.finditer(fh.read())]
    if not rows:
        sys.exit("no test lines of satellite_test.py holdout in %s" % holdout_txt)
    blk = np.array([int(r[0]) for r in rows])
    pred, med, best = (np.array([float(r[k]) for r in rows]) for k in (2, 3, 4))
    swon = sum(int(r[5]) == int(r[6]) for r in rows)
    light = "#b8b8b8"

    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True, gridspec_kw={"width_ratios": [3, 1.15]},
                               layout="constrained")
    a.vlines(f, wrong.min(1), wrong.max(1), color=light, lw=1.6)
    a.plot(f, right, "o", color=BLUE, ms=3.6, mec="none")
    a.axhline(0, color=INK2, lw=0.6)
    a.set_xlim(-15, 1503)
    a.set_xlabel("drone video frame")
    a.set_ylabel("match with the measured grain (NCC)")
    a.grid(axis="y", color=GRID, lw=0.6)
    a.set_title("Drone video: %d frames that no fit used" % len(f), loc="left", fontsize=12, color=INK)
    a.text(0.01, 0.98, "blue: the generator's setting, video frame + 36\ngray: the five wrong settings, same frame",
           transform=a.transAxes, va="top", fontsize=10, color=INK2)
    a.text(0.99, 0.98, "the setting wins in %d of %d frames" % (won, len(f)), transform=a.transAxes, va="top",
           ha="right", fontsize=11, color=INK, fontweight="bold")

    x = np.arange(len(rows)) + 0.8 * (blk - blk.min())
    b.vlines(x, med, best, color=light, lw=3)
    b.plot(x, pred, "o", color=BLUE, ms=5, mec="none")
    b.axhline(0, color=INK2, lw=0.6)
    for k in np.unique(blk):
        b.text(x[blk == k].mean(), -0.055, "block %d" % k, ha="center", va="top", fontsize=9, color=INK2)
    b.set_xticks([])
    b.set_xlim(x.min() - 1, x.max() + 1)
    b.grid(axis="y", color=GRID, lw=0.6)
    b.set_title("Satellite video: %d tests, nothing fitted" % len(rows), loc="left", fontsize=12, color=INK)
    b.text(0.02, 0.98, "blue: the predicted key\ngray: %s random keys\n(median to best)" % rows[0][6],
           transform=b.transAxes, va="top", fontsize=10, color=INK2)
    b.text(0.98, 0.25, "wins in %d of %d" % (swon, len(rows)), transform=b.transAxes, va="bottom", ha="right",
           fontsize=11, color=INK, fontweight="bold")
    a.set_ylim(-0.075, max(right.max(), pred.max()) * 1.22)
    fig.suptitle("Every test that no fit used: the generator's setting beats every wrong one", x=0.01, ha="left",
                 fontsize=13, color=INK)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("strength.png: drone %d of %d frames, satellite %d of %d tests" % (won, len(f), swon, len(rows)))


def raw_on_grid(F, seed, sigma=0.8, k=3):
    x, y, cw, ch = D.CROP
    m = 8
    X0, X1, Y0, Y1 = x - m, x + cw + m, y - m, y + ch + m
    gx0 = int(np.floor(X0 * k / 32.0)) * 32
    gx1 = int(np.ceil(X1 * k / 32.0)) * 32
    raw = gen.raw_noise(F, seed, gx0, Y0 * k, gx1 - gx0, (Y1 - Y0) * k, 3).astype(np.float32)
    raw = raw[:, X0 * k - gx0:X0 * k - gx0 + (X1 - X0) * k]
    return np.stack([cv2.resize(cv2.GaussianBlur(raw[..., c], (0, 0), sigma), (X1 - X0, Y1 - Y0),
                                interpolation=cv2.INTER_AREA) for c in range(3)]), m


def grain(video, R, K, path, f=960):
    def pred(seed):
        U, m = raw_on_grid(f + P.OFFSET, seed)
        return P.band(sum(cv2.filter2D(U[c], -1, K[c], borderType=cv2.BORDER_CONSTANT) for c in range(3)), m)
    meas, p0, p8 = R[f], pred(0), pred(8)
    valid = meas != 0
    y0, x0, h, w = 110, 150, 120, 180
    sl = (slice(y0, y0 + h), slice(x0, x0 + w))
    sm = lambda a: cv2.GaussianBlur(a.astype(np.float32), (0, 0), SMOOTH)
    z = lambda a: (a - a.mean()) / a.std()
    panels = [("MEASURED in the 2014 video\n ", meas, ORANGE),
              ("PREDICTED by the generator\n(Random Seed 0, frame + 36)", p0, BLUE),
              ("CONTROL: other random numbers\n(Random Seed 8)", p8, INK2)]
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.3), layout="constrained")
    for ax, (title, img, col) in zip(axs, panels):
        a = z(sm(img)[sl])
        ax.imshow(a, cmap=CMAP, vmin=-2.6, vmax=2.6, interpolation="bicubic")
        r = "\n " if img is meas else "\nmatch %.3f here; %.3f over the frame" % (
            ncc(sm(meas)[sl], sm(img)[sl]), ncc(meas[valid], img[valid]))
        ax.set_title(title + r, fontsize=10.5, color=col, loc="left")
        ax.set_xticks([])
        ax.set_yticks([])
    fig.suptitle("Drone frame %d (no fit used it): the generator's grain is the grain in the video" % f,
                 fontsize=12.5, color=INK, x=0.01, ha="left")
    fig.supxlabel("The color grain of one part of the frame (Cb channel), scene removed, all three smoothed alike "
                  "(%.1f px) so that the eye can compare them.\n'Here': this part; 'over the frame': the whole "
                  "picture, unsmoothed. The control is the same computation with other random numbers." % SMOOTH,
                  fontsize=9.5, color=INK2, x=0.01, ha="left")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def paste(video, R, K, path):
    M = P.crop_matrix(P.T)
    valid = (R[1083] != 0).astype(np.float32)
    u_own, m = P.filtered(1083 + P.OFFSET, K)
    u_src, _ = P.filtered(1132 + P.OFFSET, K)
    h, w = u_src.shape
    own = P.band(u_own, m)
    pasted = P.band(cv2.warpAffine(u_src, M, (w, h), flags=cv2.INTER_LINEAR), m)
    lo_own = P.local_ncc(R[1083], own, valid)
    lo_cross = P.local_ncc(R[1083], pasted, valid)
    x, y, cw, ch = D.CROP
    Y = decode_gray(video, [1083, 1132])
    pic = {f: Y[f][2 * y:2 * (y + ch), 2 * x:2 * (x + cw)] for f in Y}
    base = cv2.resize(Y[1083], (640, 360), interpolation=cv2.INTER_AREA)[y:y + ch, x:x + cw] / 255.0
    img = np.dstack([base] * 3) * 0.45
    ow = np.clip((lo_own - 0.15) / 0.5, 0, 1)[..., None]
    cr = np.clip((lo_cross - 0.15) / 0.5, 0, 1)[..., None]
    b = np.array([0x25, 0x7d, 0xe0]) / 255.0
    o = np.array([0xf4, 0x72, 0x30]) / 255.0
    img = np.clip(img * (1 - 0.75 * np.maximum(ow, cr)) + 0.75 * (ow * b + cr * o), 0, 1)
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.0), layout="constrained")
    axs[0].imshow(pic[1132], cmap="gray")
    axs[0].set_title("Frame 1132 (00:47)", loc="left", fontsize=11, color=INK)
    axs[1].imshow(pic[1083], cmap="gray")
    axs[1].set_title("Frame 1083 (00:45): the same airliner, 0.86x", loc="left", fontsize=11, color=INK)
    axs[2].imshow(img, interpolation="bicubic")
    axs[2].set_title("Frame 1083: whose grain is where?", loc="left", fontsize=11, color=INK)
    axs[2].legend(handles=[Patch(color=o, label="frame 1132's grain, shrunk with the airliner"),
                           Patch(color=b, label="frame 1083's own grain")],
                  loc="lower left", fontsize=9, framealpha=0.85)
    for a in axs:
        a.set_xticks([])
        a.set_yticks([])
    fig.suptitle("The airliner at 00:45 is a copy of the one at 00:47, pasted in with the grain around it",
                 fontsize=12.5, color=INK, x=0.01, ha="left")
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default=os.path.join(VIDEOS, "drone.mp4"))
    ap.add_argument("--search", default="", help="CSV of drone_test.py search (for offsets.png)")
    ap.add_argument("--scan", default="", help="CSV of drone_test.py scan (for strength.png, with --holdout)")
    ap.add_argument("--holdout", default="", help="saved output of satellite_test.py holdout (for strength.png)")
    ap.add_argument("--outdir", default=os.path.join("out", "figures"))
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    strips(os.path.join(a.outdir, "strips.png"))
    if a.search:
        offsets(a.search, os.path.join(a.outdir, "offsets.png"))
    if a.scan and a.holdout:
        strength(a.scan, a.holdout, os.path.join(a.outdir, "strength.png"))
    R = D.residuals(a.video, {960, 994, 1026, 1083, 1132})
    K = P.fit_filter(R)
    grain(a.video, R, K, os.path.join(a.outdir, "grain.png"))
    paste(a.video, R, K, os.path.join(a.outdir, "paste.png"))
    print("figures in", a.outdir)


if __name__ == "__main__":
    main()
