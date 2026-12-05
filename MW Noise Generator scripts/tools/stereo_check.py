"""Is the stereo satellite video one picture made into two? Compare its two eyes with the 2D rendition.

  python3 tools/stereo_check.py                                 # frames 80, 320, 1000, 1400; seconds
  python3 tools/stereo_check.py --frames 600,768 --out out/stereo.csv

videos/satellite.mp4 holds two views side by side, each 640 x 720 (left eye x 0-639, right eye x 640-1279).
videos/satellite_2d.mp4 holds one view of 1280 x 720. See docs/STEREO.md. For each frame f:
  1. Frame alignment, on the noise: the band-passed 2D picture (squeezed 2:1 across) against left-eye frames f-1, f
     and f+4 (a new picture starts every 4 frames, so f-1 and f+4 belong to other pictures when f is a multiple of 4).
  2. Left eye against the squeezed 2D picture, at sideways shifts from -1 to +1 px: the best shift and its NCC.
  3. Right eye against the squeezed 2D picture, in bands of 40 rows: the sideways shift that fits each band (a scan
     from -4 to +14 px in steps of 0.25 px, refined to 0.05 px), the NCC after that shift, and the NCC with no shift.
     d > 0 means the right-eye picture lies to the right of the left-eye picture (farther than the screen). For a
     band where one shift does not fit (NCC below 0.8), the left, middle and right thirds are fitted separately.
  4. The lit columns of each eye (the black side masks).
  5. Fine detail across: the picture minus its own 2:1 squeeze, stretched back (RMS grey levels), for the 2D copy and for
     the left eye stretched to 1280. A 2D copy made from the half-width eye would hold no more than the eye does.
All NCC values are on band-passed pictures (Gaussian 1 px minus Gaussian 6 px), so they include the fine grain.
"""
import os
import sys
import argparse
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import VIDEOS, check_file, decode_gray, dog, ncc  # noqa: E402

M = 40            # margin left out at each edge (eye px)


def shifted(img, dx):
    return cv2.warpAffine(img, np.float32([[1, 0, dx], [0, 1, 0]]), (img.shape[1], img.shape[0]),
                          flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def fit_shift(flat, right, ys, xs):
    """Best sideways shift of the flat picture onto the right eye inside rows ys, columns xs: (shift, NCC)."""
    def score(dx):
        return ncc(shifted(flat, dx)[ys, xs], right[ys, xs])
    best = max((score(dx), dx) for dx in np.arange(-4.0, 14.01, 0.25))
    best = max([best] + [(score(dx), dx) for dx in np.arange(best[1] - 0.25, best[1] + 0.26, 0.05)])
    return best[1], best[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stereo", default=os.path.join(VIDEOS, "satellite.mp4"))
    ap.add_argument("--flat", default=os.path.join(VIDEOS, "satellite_2d.mp4"))
    ap.add_argument("--frames", default="80,320,1000,1400")
    ap.add_argument("--band", type=int, default=40)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    check_file(a.stereo)
    check_file(a.flat)
    frames = [int(v) for v in a.frames.split(",")]
    need = sorted({f + k for f in frames for k in (-1, 0, 4)})
    S, D = decode_gray(a.stereo, need), decode_gray(a.flat, frames)
    rows = []
    for f in frames:
        flat = dog(cv2.resize(D[f], (640, 720), interpolation=cv2.INTER_AREA), 1, 6)
        left = {k: dog(S[f + k][:, :640], 1, 6) for k in (-1, 0, 4)}
        right = dog(S[f][:, 640:], 1, 6)
        inner = (slice(M, 720 - M), slice(M, 640 - M))
        al = {k: ncc(flat[inner], left[k][inner]) for k in (-1, 0, 4)}
        print("frame %d" % f)
        print("  1. 2D frame %d against left-eye frame %d: NCC %.3f; against frame %d (picture before): %.3f; "
              "frame %d (picture after): %.3f" % (f, f, al[0], f - 1, al[-1], f + 4, al[4]))
        best = max(((ncc(cv2.warpAffine(flat, np.float32([[1, 0, s], [0, 1, 0]]), (640, 720))[inner], left[0][inner]), s)
                    for s in np.arange(-1.0, 1.01, 0.25)))
        print("  2. left eye = 2D squeezed 2:1, best sideways shift %+.2f px, NCC %.3f" % (best[1], best[0]))
        print("  3. right eye against the 2D picture, by band of rows:")
        print("       rows      shift d (px)   NCC after shift   NCC with no shift")
        flat32 = flat.astype(np.float32)
        for y0 in range(M, 720 - M, a.band):
            ys, xs = slice(y0, y0 + a.band), slice(M, 640 - M)
            dx, r1 = fit_shift(flat32, right, ys, xs)
            r0 = ncc(flat[ys, xs], right[ys, xs])
            line = "       %3d-%3d   %+7.2f        %6.3f            %6.3f" % (y0, y0 + a.band - 1, dx, r1, r0)
            thirds = []
            if r1 < 0.8:
                edges = np.linspace(M, 640 - M, 4).astype(int)
                thirds = [fit_shift(flat32, right, ys, slice(edges[i], edges[i + 1])) for i in range(3)]
                line += "   thirds: " + ", ".join("%+.2f px (NCC %.3f)" % t for t in thirds)
            rows.append((f, y0, y0 + a.band - 1, dx, r1, r0, min([t[1] for t in thirds], default=np.nan)))
            print(line)
        lit = [(S[f][:, e * 640:(e + 1) * 640].mean(0) > 4).nonzero()[0] for e in (0, 1)]
        lit2 = (D[f].mean(0) > 4).nonzero()[0]
        print("  4. lit columns: left eye %d-%d, right eye %d-%d (eye px); 2D picture %d-%d" % (
            lit[0][0], lit[0][-1], lit[1][0], lit[1][-1], lit2[0], lit2[-1]))
    print("5. detail finer than 640 columns (RMS grey levels): 2D copy | left eye stretched to 1280 | 2D vertical, same "
          "scale")
    for f in frames:
        d = D[f][40:680, 80:1200].astype(np.float64)
        back = lambda a, ax: cv2.resize(cv2.resize(a, (a.shape[1] // 2, a.shape[0]) if ax == 1 else (a.shape[1], a.shape[0] // 2),
                                                   interpolation=cv2.INTER_AREA), (a.shape[1], a.shape[0]),
                                        interpolation=cv2.INTER_LINEAR)
        e = cv2.resize(S[f][:, :640].astype(np.float64), (1280, 720), interpolation=cv2.INTER_LINEAR)[40:680, 80:1200]
        print("   frame %4d: %.2f | %.2f | %.2f" % (f, (d - back(d, 1)).std(), (e - back(e, 1)).std(), (d - back(d, 0)).std()))
    r = np.array(rows)
    good = r[r[:, 4] >= 0.8]
    bad = r[r[:, 4] < 0.8]
    print("bands where one shift fits (NCC 0.8 or more): %d of %d; median NCC %.3f after the shift, %.3f with no shift" % (
        len(good), len(r), np.median(good[:, 4]), np.median(good[:, 5])))
    if len(bad):
        print("other bands: %d; fitted by thirds, the worst third of each has NCC from %.3f to %.3f (median %.3f)" % (
            len(bad), np.nanmin(bad[:, 6]), np.nanmax(bad[:, 6]), np.nanmedian(bad[:, 6])))
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        np.savetxt(a.out, r, delimiter=",", fmt=["%d", "%d", "%d", "%.3f", "%.4f", "%.4f", "%.4f"], comments="",
                   header="frame,row0,row1,shift_d,ncc_after_shift,ncc_no_shift,worst_third_ncc")


if __name__ == "__main__":
    main()
