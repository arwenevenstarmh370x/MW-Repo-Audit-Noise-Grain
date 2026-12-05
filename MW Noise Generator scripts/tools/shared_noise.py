"""The same noise in the drone and the satellite video, compared directly (docs/SHARED.md).

Five steps. Each one writes a JSON file to --out (default out/), and the later steps read the earlier ones:

  python3 tools/shared_noise.py search   # which satellite pictures can be placed in drone frame g - 35 (no generator)
  python3 tools/shared_noise.py pairs    # the found pairs: one rigid map each, the same blur on both sides, the score
  python3 tools/shared_noise.py free     # each picture against ALL drone frames 0-1488, with no pair rule
  python3 tools/shared_noise.py index    # the satellite noise alone against the generator: which frame index?
  python3 tools/shared_noise.py late     # the drone noise where those pictures land: why some were not found
  python3 tools/shared_noise.py all      # the five, one after the other

Indices (docs/SHARED.md): satellite picture g has frame index g + 1, drone frame f has index f + 36, so picture g and
drone frame g - 35 have the same index. Only `pairs` (the column "with the generator") and `index` use the generator.

The noise of a drone frame: its Cb plane (the picture area) minus the mean of the 8 frames on each side; the screen
overlay and the pixels with a blurred luma of 42 or more are left out. The noise of a satellite picture (2D copy): the
picture minus the median of the 6 pictures on each side in the same still view; the airliner, the bright clouds and
the flat areas are left out. A satellite picture is placed in a drone frame by one rigid map: it is shrunk by K (drone
video px for each satellite px across; down K x 1.213, the shape of its grain layer), turned by an angle, and shifted.

search  For every picture 35-409 with at least 8 neighbor pictures in its view: K (12 values) and the angle (7 values)
        are scanned, and at each the satellite noise (blurred 4 Cb px, high-passed) is searched at every position of
        drone frame g - 35 and of the frames 2 and 4 before and after. The excess of frame g - 35 over the best of the
        other four counts. A picture is FOUND when its excess is above the largest excess of any of the other frames
        (frames that cannot match) in the whole run. This step assumes the pair rule.
pairs   For each found picture: K and the angle refined (+-0.008, +-2 deg) against frame g - 35, then both noises on
        the same pixels, the same Gaussian blur on both (5.66 Cb px = 11.3 px of the drone video) and the same high-pass;
        the score is their correlation. The same map with the 5 drone frames before and after gives the other scores.
        With the generator: both noises against the prediction for that index (Random Seed 0, the drone's grid), and
        against the prediction of index + 40 (a control). --png writes one picture for each pair.
free    For each picture of the still views with g >= 35 and at least 6 neighbors in its view: the satellite noise
        (blurred 4 Cb px, high-passed) at every position of EVERY drone frame 0-1488. K and the angle of each picture
        come from the OTHER found pictures of its view (a straight line fitted against the picture number), so that
        frame g - 35 gets no head start. A frame's score is its best correlation over all positions.
index   The drone video is left out. For a few pictures, the satellite noise is matched at every place of a wide
        field of the generator's noise on the drone's grid (128 strips), for the indices g + 1 + 32 k (the same noise
        image; another k puts the strips in another order) and, as controls, indices with other noise images.
late    For each picture of `index` whose best index is g + 1: in drone frame g - 35, in the box where the satellite
        noise lands, the drone noise against the generator's prediction, how much the brightness changes over the 17
        frames of its background, the slow (scene) part of the noise and the valid share; the same in the frame that
        `free` put first, when that is a relative (the same noise image at another place).

Run times on one laptop (Apple M-series, 6 worker processes for free and index): search about 15 minutes, pairs about
5, free about 4, index about 8, late about 1. The numbers in docs/SHARED.md and docs/EXPECTED.md are those of this tool.
"""
import os
import sys
import json
import time
import argparse
import multiprocessing as mp
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import addgrain_noise as gen  # noqa: E402
import satellite_test as S  # noqa: E402
import drone_test as D  # noqa: E402
from common import decode_yuv, check_file  # noqa: E402

S.XS = 2                                   # the 2D copy: view px for each left-eye px across
ASPECT = 2.4875 / 2.05                     # the satellite grain layer: stretched 1.213 times more across than down
BLUR, BG, DARK, NB, SUPPORT = 4.0, 16.0, 42.0, 8, 0.7   # drone blur and high-pass (Cb px), luma limit, frames, support
AIR = (120, 50)                            # half-size of the box left out around the airliner, 2D px
PAIR_BLUR = 5.66                           # the same blur on both sides in `pairs`, Cb px (11.3 px of the video)
KS = [0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24, 0.255, 0.268, 0.28, 0.30, 0.33]
ANGLES = [-10, -6, -3, 0, 3, 6, 10]
LAGS = (0, -4, -2, 2, 4)                   # the drone frames of `search`: g - 35 and four that cannot match
FIELD = (0, 1365, 0, 450)                  # Cb x0, x1, y0, y1 of the generator field of `index`
SAT = os.path.join(ROOT, "videos", "satellite_2d.mp4")
DRONE = os.path.join(ROOT, "videos", "drone.mp4")


# ----------------------------------------------------------------------------------------------- shared helpers

def ncc(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-30))


def nblur(z, v, s):
    """Gaussian blur of the valid pixels only."""
    if s <= 0:
        return np.where(v, z, 0).astype(np.float32)
    return cv2.GaussianBlur((z * v).astype(np.float32), (0, 0), s) / np.maximum(cv2.GaussianBlur(v.astype(np.float32), (0, 0), s), 1e-3)


def hp(z, v, s):
    return np.where(v, z - nblur(z, v.astype(np.float32), s), 0)


def hold_of(g):
    return next(((p, q) for p, q in S.HOLDS if p <= g <= q), None)


def nbrs(g):
    h = hold_of(g)
    return [] if h is None else [q for q in range(g - 6, g + 7) if q != g and h[0] <= q <= h[1]]


class Videos:
    """The decoded pictures and frames that a step needs."""

    def __init__(self):
        check_file(SAT)
        check_file(DRONE)
        self.tr = S.track()
        self.pitch = S.STRIPE * S.XS / 32.0
        self.sat, self.cb, self.lu = {}, {}, {}
        self.Xg, self.Rg = np.meshgrid(np.arange(1280.0), np.arange(720.0))

    def load_sat(self, pictures):
        pictures = set(pictures)
        for i, Y, U, V in decode_yuv(SAT, 4 * max(pictures) + 1):
            if i % 4 == 0 and i // 4 in pictures:
                self.sat[i // 4] = Y.copy()

    def load_drone(self, frames):
        """Cb and luma (on the Cb grid) of the given frames, picture area; the mask of the screen overlay."""
        cx, cy, cw, ch = D.CROP
        frames = set(frames)
        acc, n = np.zeros((ch, cw)), 0
        for i, Y, U, V in decode_yuv(DRONE, D.LAST + 1):
            u_ = U[cy:cy + ch, cx:cx + cw].astype(np.float32)
            acc += u_ - cv2.GaussianBlur(u_, (0, 0), 16.0)
            n += 1
            if i in frames:
                self.cb[i] = u_
                self.lu[i] = cv2.resize(Y.astype(np.float32), (U.shape[1], U.shape[0]), interpolation=cv2.INTER_AREA)[cy:cy + ch, cx:cx + cw]
        ov = np.abs(acc / n) > 5.0 * np.median(np.abs(acc / n)) + 1e-6
        self.overlay = cv2.dilate(ov.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0

    def drone_grain(self, f):
        nb = [q for q in range(f - NB, f + NB + 1) if q != f and q in self.cb]
        return self.cb[f] - np.mean([self.cb[q] for q in nb], 0)

    def drone_valid(self, f):
        return ~self.overlay & (cv2.GaussianBlur(self.lu[f], (0, 0), 3) < DARK)

    def drone_side(self, f):
        """The drone noise as the template searches see it: blurred 4 Cb px, high-passed, zero where not valid."""
        v = self.drone_valid(f)
        return np.where(v, hp(nblur(self.drone_grain(f), v.astype(np.float32), BLUR), v, BG), 0).astype(np.float32)

    def sat_res(self, g):
        """The picture minus the median of the 6 pictures on each side in its view, and the pixels that can be used."""
        back = np.median(np.stack([self.sat[q] for q in nbrs(g)]).astype(np.float32), 0)
        res = self.sat[g].astype(np.float32) - back
        lim = 6 * 1.4826 * np.median(np.abs(res - np.median(res)))
        sd = np.sqrt(np.maximum(cv2.GaussianBlur(res * res, (0, 0), 6) - cv2.GaussianBlur(res, (0, 0), 6) ** 2, 0))
        Xg, Rg = self.Xg, self.Rg
        bad = (back >= 232) | (sd < 0.45 * np.median(sd)) | (np.abs(res) > lim) | (Rg > 696) | (Rg < 4) | (Xg < 4) | (Xg > 1275)
        if g in self.tr and np.isfinite(self.tr[g][0]):
            bad |= (np.abs(Xg - S.XS * self.tr[g][0]) < AIR[0]) & (np.abs(Rg - self.tr[g][1]) < AIR[1])
        return np.clip(res, -lim, lim), ~(cv2.dilate(bad.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)


def shrink(res, sv, K):
    """The satellite noise at the drone's scale (Cb px), blurred 4 Cb px and high-passed, and its valid pixels."""
    kx, ky = K / 2, K * ASPECT / 2
    sw, sh = int(round(1280 * kx)), int(round(720 * ky))
    s0 = cv2.resize(np.where(sv, res, 0).astype(np.float32), (sw, sh), interpolation=cv2.INTER_AREA)
    v0 = cv2.resize(sv.astype(np.float32), (sw, sh), interpolation=cv2.INTER_AREA)
    ok0 = v0 > 0.9
    return hp(nblur(s0 / np.maximum(v0, 0.3), ok0.astype(np.float32), BLUR), ok0, BG), ok0, (sw, sh, kx, ky)


def turn(s0, ok0, ang):
    sh, sw = s0.shape
    if not ang:
        return s0, ok0, None
    M = cv2.getRotationMatrix2D((sw / 2.0, sh / 2.0), ang, 1.0)
    s1 = cv2.warpAffine(s0, M, (sw, sh), flags=cv2.INTER_LINEAR)
    ok1 = cv2.warpAffine(ok0.astype(np.float32), M, (sw, sh), flags=cv2.INTER_LINEAR) > 0.95
    return s1, ok1, M


def template(res, sv, K, ang):
    s0, ok0, _ = shrink(res, sv, K)
    M = cv2.getRotationMatrix2D((s0.shape[1] / 2.0, s0.shape[0] / 2.0), ang, 1.0)
    s1 = cv2.warpAffine(s0, M, (s0.shape[1], s0.shape[0]), flags=cv2.INTER_LINEAR)
    ok1 = cv2.warpAffine(ok0.astype(np.float32), M, (s0.shape[1], s0.shape[0]), flags=cv2.INTER_LINEAR) > 0.95
    return np.ascontiguousarray(np.where(ok1, s1, 0).astype(np.float32))


def generator_on(F, lxx, lyy):
    """The generator's intensity (sum of the three raw channels) for frame index F on a grid of layer places."""
    gx0, gx1 = int(np.floor(lxx.min() / 32) - 4) * 32, int(np.ceil(lxx.max() / 32) + 4) * 32
    gy0, gy1 = int(lyy.min()) - 120, int(lyy.max()) + 120
    raw = gen.raw_noise(F, 0, gx0, gy0, gx1 - gx0, gy1 - gy0, 3).astype(np.float32).sum(2)
    return -cv2.remap(cv2.blur(raw, (3, 3)), (lxx - gx0).astype(np.float32), (lyy - gy0).astype(np.float32), cv2.INTER_LINEAR)


def loo_map(g, pairs):
    """K and the angle at picture g from the OTHER found pictures of its view."""
    h = hold_of(g)
    oth = [p for p in pairs if h[0] <= p["g"] <= h[1] and p["g"] != g]
    if not oth:
        return None
    gg = np.array([p["g"] for p in oth], float)
    if len(oth) >= 3 and np.ptp(gg) > 0:
        return (float(np.polyval(np.polyfit(gg, [p["K"] for p in oth], 1), g)),
                float(np.polyval(np.polyfit(gg, [p["angle"] for p in oth], 1), g)))
    return float(np.median([p["K"] for p in oth])), float(np.median([p["angle"] for p in oth]))


def read(out, name, step):
    p = os.path.join(out, name)
    if not os.path.exists(p):
        sys.exit("%s not found: run `python3 tools/shared_noise.py %s` first" % (p, step))
    return json.load(open(p))


def stamp():
    return dict(opencv=cv2.__version__, numpy=np.__version__, python=sys.version.split()[0])


# ----------------------------------------------------------------------------------------------- search

def cmd_search(a):
    t0 = time.time()
    V = Videos()
    todo = [g for g in range(35, 410) if len(nbrs(g)) >= 8]
    if a.only:
        todo = [int(x) for x in a.only.split(",")]
    V.load_sat(sorted({q for g in todo for q in nbrs(g) + [g]}))
    # Frames f - 11 to f + 11 for each picture, as in the run of docs/SHARED.md. The background of frame f +- 4 is the
    # mean of the decoded frames among its 8 on each side; where no neighbor picture decodes f +- 12, it has 15, not 16.
    V.load_drone(sorted({q for g in todo for q in range(g - 35 - 3 - NB, g - 35 + 3 + NB + 1) if q >= 0}))
    print("search: %d pictures (those of 35-409 with 8 or more neighbor pictures in their view); decoded in %.0f s" % (
        len(todo), time.time() - t0), flush=True)
    rows = []
    for g in todo:
        f = g - 35
        res, sv = V.sat_res(g)
        if sv.mean() < 0.3:
            continue
        Dz = {q: (V.drone_side(f + q) if f + q >= 0 and f + q in V.cb else None) for q in LAGS}
        if any(z is None for z in Dz.values()):
            continue
        Sc = {q: np.full((len(KS), len(ANGLES)), np.nan) for q in LAGS}
        for ik, K in enumerate(KS):
            s0, ok0, _ = shrink(res, sv, K)
            for ia, ang in enumerate(ANGLES):
                s1, ok1, _ = turn(s0, ok0, ang)
                if ok1.mean() < 0.25:
                    continue
                t = np.where(ok1, s1, 0).astype(np.float32)
                for q, z in Dz.items():
                    Sc[q][ik, ia] = float(cv2.matchTemplate(z, t, cv2.TM_CCOEFF_NORMED).max())
        ex = {}
        for q in LAGS:                      # excess of one drone frame over the other four, at the same K and angle
            e = Sc[q] - np.nanmax(np.stack([Sc[x] for x in LAGS if x != q]), 0)
            i = np.unravel_index(np.nanargmax(e), e.shape)
            ex[q] = (float(e[i]), KS[i[0]], ANGLES[i[1]], float(Sc[q][i]))
        rows.append(dict(g=g, f=f, view=list(hold_of(g)), excess=ex[0][0], K=ex[0][1], angle=ex[0][2], score=ex[0][3],
                         null=[ex[q][0] for q in LAGS if q != 0], valid=float(sv.mean())))
        print("  picture %3d, frame %3d: excess %+.3f (score %+.3f at K %.3f, angle %+d) | the 4 other frames: %s" % (
            g, f, ex[0][0], ex[0][3], ex[0][1], ex[0][2], " ".join("%+.3f" % ex[q][0] for q in LAGS if q != 0)), flush=True)
    null = np.array([v for x in rows for v in x["null"]])
    T = float(null.max())
    for x in rows:
        x["found"] = bool(x["excess"] > T)
    nf = sum(x["found"] for x in rows)
    json.dump(dict(stamp(), threshold=T, tested=len(rows), found=nf, rows=rows),
              open(os.path.join(a.out, "shared_noise_search.json"), "w"), indent=1)
    print("\n%d values of the frames that cannot match: median %+.3f, largest %+.3f (the threshold)." % (len(null), np.median(null), T))
    print("view: tested, found")
    for h in S.HOLDS:
        r = [x for x in rows if tuple(x["view"]) == h]
        if r:
            print("  %3d-%3d: %2d, %2d" % (h[0], h[1], len(r), sum(x["found"] for x in r)))
    print("search: %d pictures tested, %d found (threshold %.3f); %.0f s" % (len(rows), nf, T, time.time() - t0))


# ----------------------------------------------------------------------------------------------- pairs

def panel(z, use, pw, ph):
    g = np.clip(127.5 + (z - z[use].mean()) / z[use].std() * 51, 0, 255)
    k = min(pw / z.shape[1], ph / z.shape[0])
    sz = (int(round(z.shape[1] * k)), int(round(z.shape[0] * k)))
    g = cv2.resize(g.astype(np.float32), sz, interpolation=cv2.INTER_CUBIC)
    u = cv2.resize(use.astype(np.uint8), sz, interpolation=cv2.INTER_NEAREST) > 0
    out = np.repeat(np.clip(g, 0, 255)[..., None], 3, 2).astype(np.uint8)
    out[~u] = (112, 76, 58)
    box = np.full((ph, pw, 3), 24, np.uint8)
    y0, x0 = (ph - sz[1]) // 2, (pw - sz[0]) // 2
    box[y0:y0 + sz[1], x0:x0 + sz[0]] = out
    return box


def cmd_pairs(a):
    t0 = time.time()
    found = [x for x in read(a.out, "shared_noise_search.json", "search")["rows"] if x["found"]]
    cov = {x["g"]: x for x in found}
    todo = sorted(cov) if not a.only else [int(x) for x in a.only.split(",")]
    V = Videos()
    V.load_sat(sorted({q for g in todo for q in nbrs(g) + [g]}))
    V.load_drone(sorted({q for g in todo for q in range(g - 35 - 5 - NB, g - 35 + 5 + NB + 1) if q >= 0}))
    cx, cy, cw, ch = D.CROP
    lxx, lyy = np.meshgrid(3.0 * (cx + np.arange(cw)) + 1, 3.0 * (cy + np.arange(ch)) + 1)
    print("pairs: %d found pictures; decoded in %.0f s" % (len(todo), time.time() - t0), flush=True)
    if a.png:
        os.makedirs(a.png, exist_ok=True)

    def place(g, res, sv):
        """The rigid map of picture g into drone frame g - 35 (2 x 3, drone Cb crop px to satellite px)."""
        z = V.drone_side(g - 35)
        best = (-1.0,)
        for K in [cov[g]["K"] + d for d in (-0.008, -0.004, 0.0, 0.004, 0.008)]:
            s0, ok0, (sw, sh, kx, ky) = shrink(res, sv, K)
            for ang in [cov[g]["angle"] + d for d in (-2, -1, 0, 1, 2)]:
                M = cv2.getRotationMatrix2D((sw / 2.0, sh / 2.0), ang, 1.0)
                s1 = cv2.warpAffine(s0, M, (sw, sh), flags=cv2.INTER_LINEAR)
                ok1 = cv2.warpAffine(ok0.astype(np.float32), M, (sw, sh), flags=cv2.INTER_LINEAR) > 0.95
                r = cv2.matchTemplate(z, np.where(ok1, s1, 0).astype(np.float32), cv2.TM_CCOEFF_NORMED)
                _, mx, _, loc = cv2.minMaxLoc(r)
                if mx > best[0]:
                    best = (mx, K, ang, loc, M, kx, ky)
        mx, K, ang, loc, M, kx, ky = best
        T1 = np.array([[1, 0, -loc[0]], [0, 1, -loc[1]], [0, 0, 1.0]])
        T2 = np.vstack([cv2.invertAffineTransform(M), [0, 0, 1]])
        T3 = np.array([[1 / kx, 0, 0.5 / kx - 0.5], [0, 1 / ky, 0.5 / ky - 0.5], [0, 0, 1.0]])
        return (T3 @ T2 @ T1)[:2].astype(np.float32), K, ang, loc

    pairs = []
    inv = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    for g in todo:
        f = g - 35
        res, sv = V.sat_res(g)
        A, K, ang, loc = place(g, res, sv)
        s_on = cv2.warpAffine(nblur(res, sv.astype(np.float32), 0.87 * V.pitch), A, (cw, ch), flags=inv, borderValue=0)
        v_on = cv2.warpAffine(sv.astype(np.float32), A, (cw, ch), flags=inv, borderValue=0) > 0.95
        foot = cv2.warpAffine(np.ones((720, 1280), np.float32), A, (cw, ch), flags=inv, borderValue=0) > 0.5
        com = v_on & V.drone_valid(f)
        cf = com.astype(np.float32)
        use = com & (cv2.GaussianBlur(cf, (0, 0), PAIR_BLUR) > SUPPORT)
        if use.sum() < 0.2 * foot.sum():
            print("  picture %d: left out, only %.0f %% of the satellite frame can be used" % (g, 100.0 * use.sum() / foot.sum()))
            continue
        fld = lambda z: (lambda b: b - nblur(b, cf, BG))(nblur(z, cf, PAIR_BLUR))
        s_f, d_f = fld(s_on), fld(V.drone_grain(f))
        oth = [ncc(s_f[use], fld(V.drone_grain(f + lag))[use]) for lag in range(-5, 6)
               if lag != 0 and (f + lag) in V.cb and f + lag >= 0]
        g_f = fld(generator_on(f + 36, lxx, lyy))
        w_f = fld(generator_on(f + 36 + 40, lxx, lyy))
        p = dict(g=g, f=f, K=float(K), angle=float(ang), place=[int(loc[0]), int(loc[1])], score=ncc(s_f[use], d_f[use]),
                 other=max(oth), n_other=len(oth), drone_gen=ncc(d_f[use], g_f[use]), sat_gen=ncc(s_f[use], g_f[use]),
                 drone_wrong=ncc(d_f[use], w_f[use]), sat_wrong=ncc(s_f[use], w_f[use]), used=float(use.sum()) / float(foot.sum()))
        pairs.append(p)
        print("  picture %3d, frame %3d: K %.3f, angle %+.0f | pair %+.3f | other frames at most %+.3f | drone-generator %+.3f, "
              "satellite-generator %+.3f (index + 40: %+.3f, %+.3f) | %2.0f %% used" % (
                  g, f, K, ang, p["score"], p["other"], p["drone_gen"], p["sat_gen"], p["drone_wrong"], p["sat_wrong"], 100 * p["used"]),
              flush=True)
        if a.png:
            ys, xs = np.nonzero(foot)
            cut = lambda z: z[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            row = np.concatenate([panel(cut(z), cut(use), 400, 300) for z in (d_f, s_f, g_f)], 1)
            img = np.concatenate([np.full((40, row.shape[1], 3), 24, np.uint8), row], 0)
            for k, txt in enumerate(("drone frame %d" % f, "satellite picture %d   NCC %+.2f" % (g, p["score"]),
                                     "generator, index %d" % (f + 36))):
                cv2.putText(img, txt, (10 + 400 * k, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (235, 235, 235), 1, cv2.LINE_AA)
            cv2.imwrite(os.path.join(a.png, "pair_%03d.png" % g), img)
    sc, ot = np.array([p["score"] for p in pairs]), np.array([p["other"] for p in pairs])
    dg, sg = np.array([p["drone_gen"] for p in pairs]), np.array([p["sat_gen"] for p in pairs])
    wr = np.array([v for p in pairs for v in (p["drone_wrong"], p["sat_wrong"])])
    lead = sc - ot
    summ = dict(n=len(pairs), first=pairs[0]["g"], last=pairs[-1]["g"], median=float(np.median(sc)), lowest=float(sc.min()),
                highest=float(sc.max()), best_of_nearby=int((sc > ot).sum()), lead_min=float(lead.min()),
                lead_median=float(np.median(lead)), drone_gen=float(np.median(dg)), sat_gen=float(np.median(sg)),
                control_median=float(np.median(wr)), control_lo=float(np.percentile(wr, 2.5)), control_hi=float(np.percentile(wr, 97.5)))
    # Does the place of the satellite noise in the drone frame follow the airliner? A layer that moves with the airliner
    # moves the satellite frame's window on it, so the place shifts by (airliner x in 2D px) x K / 2 Cb px, with the
    # sign -1; a layer fixed to the satellite frame does not move it (slope 0). Found with no generator.
    summ["airliner"] = []
    print("\nthe place of each picture in its drone frame against the airliner's motion in the satellite picture, by view")
    print("(slope -1: the grain layer moves with the airliner; 0: it is fixed to the frame)")
    for h0, h1 in S.HOLDS:
        sel = [p for p in pairs if h0 <= p["g"] <= h1 and p["g"] in V.tr and np.isfinite(V.tr[p["g"]][0])]
        if len(sel) < 5:
            continue
        pred = np.array([S.XS * V.tr[p["g"]][0] * p["K"] / 2.0 for p in sel])
        px = np.array([p["place"][0] for p in sel], float)
        A = np.c_[pred - pred.mean(), np.ones(len(sel))]
        co = np.linalg.lstsq(A, px, rcond=None)[0]
        rms = float(np.sqrt(np.mean((A @ co - px) ** 2)))
        summ["airliner"].append(dict(view=[h0, h1], n=len(sel), slope=float(co[0]), rms=rms, moved=float(np.ptp(px))))
        print("  view %3d-%3d: %2d pictures, the place moves %5.1f Cb px; slope %+.2f, rest %.1f Cb px rms" % (
            h0, h1, len(sel), np.ptp(px), co[0], rms))
    json.dump(dict(stamp(), blur_px=2 * PAIR_BLUR, summary=summ, pairs=pairs), open(os.path.join(a.out, "shared_noise_pairs.json"), "w"), indent=1)
    print("\n%d pairs, pictures %d-%d; the same blur on both sides (%.1f px of the drone video)." % (len(pairs), summ["first"], summ["last"], 2 * PAIR_BLUR))
    print("drone frame g - 35 against satellite picture g: median %+.3f (%+.3f to %+.3f)" % (summ["median"], summ["lowest"], summ["highest"]))
    print("best of the drone frames within 5 frames in %d of %d; lead smallest %.3f, median %.3f" % (
        summ["best_of_nearby"], len(pairs), summ["lead_min"], summ["lead_median"]))
    print("against the generator's prediction: drone median %+.3f, satellite median %+.3f" % (summ["drone_gen"], summ["sat_gen"]))
    print("against the prediction for index + 40 (%d values): median %+.3f, 95 %% between %+.3f and %+.3f" % (
        len(wr), summ["control_median"], summ["control_lo"], summ["control_hi"]))
    print("pairs: %d pairs, median %+.3f, best of nearby frames in %d of %d; %.0f s" % (
        len(pairs), summ["median"], summ["best_of_nearby"], len(pairs), time.time() - t0))


# ----------------------------------------------------------------------------------------------- free

Z = None
TMPL = {}


def free_row(g):
    t = TMPL[g]
    row = np.empty(Z.shape[0], np.float32)
    at = np.empty((Z.shape[0], 2), np.int16)
    for q in range(Z.shape[0]):
        _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(Z[q], t, cv2.TM_CCOEFF_NORMED))
        row[q], at[q] = mx, loc
    return g, row, at


def cmd_free(a):
    global Z
    t0 = time.time()
    cv2.setNumThreads(1)                   # worker processes are forked; OpenCV's own threads can stall them
    pairs = read(a.out, "shared_noise_pairs.json", "pairs")["pairs"]
    found = {p["g"]: p for p in pairs}
    cand = sorted(found) if a.found_only else [g for h0, h1 in S.HOLDS for g in range(max(h0, 35), h1 + 1) if len(nbrs(g)) >= 6]
    if a.only:
        cand = [g for g in cand if g in {int(x) for x in a.only.split(",")}]
    jobs = {}
    for g in cand:
        m = (found[g]["K"], found[g]["angle"]) if a.own_fit else loo_map(g, pairs)
        if m is not None:
            jobs[g] = m
    V = Videos()
    V.load_sat(sorted({q for g in jobs for q in nbrs(g) + [g]}))
    for g, (K, ang) in jobs.items():
        res, sv = V.sat_res(g)
        TMPL[g] = template(res, sv, K, ang)
    V.sat.clear()
    n = D.LAST + 1
    V.load_drone(range(n))
    cx, cy, cw, ch = D.CROP
    Z = np.zeros((n, ch, cw), np.float32)
    for q in range(n):
        Z[q] = V.drone_side(q)
    V.cb.clear()
    V.lu.clear()
    print("free: %d pictures (K and angle %s), %d drone frames; ready in %.0f s" % (
        len(jobs), "of each pair's own fit" if a.own_fit else "from the other found pictures of the view", n, time.time() - t0), flush=True)
    gs = sorted(jobs)
    Sc = np.zeros((len(gs), n), np.float32)
    AT = np.zeros((len(gs), n, 2), np.int16)
    with mp.get_context("fork").Pool(a.workers) as pool:
        for k, (g, row, at) in enumerate(pool.imap(free_row, gs)):
            i = gs.index(g)
            Sc[i], AT[i] = row, at
            if (k + 1) % 25 == 0:
                print("  %d of %d pictures (%.0f s)" % (k + 1, len(gs), time.time() - t0), flush=True)
    np.savez_compressed(os.path.join(a.out, "shared_noise_free_scores.npz"), pictures=np.array(gs), scores=Sc, at=AT)
    rows = []
    for i, g in enumerate(gs):
        r, f = Sc[i], g - 35
        order = np.argsort(-r)
        rows.append(dict(g=g, f=f, found=g in found, K=jobs[g][0], angle=jobs[g][1], view=list(hold_of(g)),
                         best_frame=int(order[0]), best=float(r[order[0]]), at_rule=float(r[f]),
                         rank_of_rule=int(np.nonzero(order == f)[0][0]) + 1, next=float(np.delete(r, [f]).max()),
                         median=float(np.median(r)), place_rule=AT[i, f].tolist(), place_best=AT[i, order[0]].tolist()))
    same = lambda r: r["rank_of_rule"] != 1 and (r["best_frame"] - r["f"]) % 32 == 0
    summ = {}
    for name, sel in (("found", [r for r in rows if r["found"]]), ("not_found", [r for r in rows if not r["found"]])):
        if sel:
            summ[name] = dict(n=len(sel), rule_first=sum(r["rank_of_rule"] == 1 for r in sel), same_image_first=sum(same(r) for r in sel),
                              rule_top10=sum(r["rank_of_rule"] <= 10 for r in sel), at_rule_median=float(np.median([r["at_rule"] for r in sel])))
    allo = np.concatenate([np.delete(Sc[i], [g - 35]) for i, g in enumerate(gs)])
    summ.update(others_median=float(np.median(allo)), others_999=float(np.percentile(allo, 99.9)), others_max=float(allo.max()))
    json.dump(dict(stamp(), own_fit=a.own_fit, summary=summ, rows=rows), open(os.path.join(a.out, "shared_noise_free.json"), "w"), indent=1)
    print("\nframes with no match (every frame but g - 35): median %.3f, 99.9th percentile %.3f, largest %.3f" % (
        summ["others_median"], summ["others_999"], summ["others_max"]))
    print("a frame with the same noise image as g - 35 (one in 32) comes first by chance in about 3 % of pictures")
    for name in ("found", "not_found"):
        if name in summ:
            s = summ[name]
            print("%s pictures: %d; g - 35 first in %d; another frame with its noise image first in %d; g - 35 in the first 10 "
                  "in %d; score at g - 35: median %.3f" % (name.replace("_", " "), s["n"], s["rule_first"], s["same_image_first"],
                                                          s["rule_top10"], s["at_rule_median"]))
    for r in rows:
        if r["found"] and r["rank_of_rule"] != 1:
            print("  found picture %d: best frame %d (g - 35 %+d, %.3f); g - 35 has %.3f, rank %d" % (
                r["g"], r["best_frame"], r["best_frame"] - r["f"], r["best"], r["at_rule"], r["rank_of_rule"]))
    print("view: pictures, g - 35 first, its noise image first, median score at g - 35")
    for h in S.HOLDS:
        sel = [r for r in rows if r["view"] == list(h)]
        if sel:
            print("  %3d-%3d: %3d %3d %3d  %.3f" % (h[0], h[1], len(sel), sum(r["rank_of_rule"] == 1 for r in sel),
                                                    sum(same(r) for r in sel), np.median([r["at_rule"] for r in sel])))
    s = summ.get("found", {})
    print("free: %d pictures; of the %d found, g - 35 first in %d and its noise image first in %d; %.0f s" % (
        len(rows), s.get("n", 0), s.get("rule_first", 0), s.get("rule_first", 0) + s.get("same_image_first", 0), time.time() - t0))


# ----------------------------------------------------------------------------------------------- index

def gen_field(F):
    x0, x1, y0, y1 = FIELD
    X, Y = np.meshgrid(np.arange(x0, x1, dtype=np.float64), np.arange(y0, y1, dtype=np.float64))
    z = generator_on(F, 3.0 * X, 3.0 * Y).astype(np.float32)
    one = np.ones_like(z)
    z = nblur(z, one, BLUR)
    return np.ascontiguousarray(z - nblur(z, one, BG))


def index_job(arg):
    g, F = arg
    _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gen_field(F), TMPL[g], cv2.TM_CCOEFF_NORMED))
    return g, F, float(mx), [int(loc[0]), int(loc[1])]


def cmd_index(a):
    t0 = time.time()
    cv2.setNumThreads(1)
    pairs = read(a.out, "shared_noise_pairs.json", "pairs")["pairs"]
    found = {p["g"] for p in pairs}
    if a.pictures == "notfound":                  # every picture of `free` that `search` did not find (126; about an hour)
        gs = [r["g"] for r in read(a.out, "shared_noise_free.json", "free")["rows"] if not r["found"]]
        name = "shared_noise_index_notfound.json"
    else:
        gs = [int(x) for x in a.pictures.split(",")]
        name = "shared_noise_index.json"
    V = Videos()
    V.load_sat(sorted({q for g in gs for q in nbrs(g) + [g]}))
    maps = {}
    for g in gs:
        maps[g] = loo_map(g, pairs)
        res, sv = V.sat_res(g)
        TMPL[g] = template(res, sv, *maps[g])
    ctrl = [int(x) for x in a.controls.split(",")]
    jobs = [(g, g + 1 + 32 * k) for g in gs for k in range(-a.k, a.k + 1) if g + 1 + 32 * k >= 0]
    jobs += [(g, g + 1 + d) for g in gs for d in ctrl if g + 1 + d >= 0]
    print("index: %d pictures, %d template matches over a field of %d x %d Cb px (128 strips)" % (
        len(gs), len(jobs), FIELD[1] - FIELD[0], FIELD[3] - FIELD[2]), flush=True)
    res_ = {}
    with mp.get_context("fork").Pool(a.workers) as pool:
        for k, (g, F, mx, loc) in enumerate(pool.imap_unordered(index_job, jobs)):
            res_[(g, F)] = (mx, loc)
            if (k + 1) % 100 == 0:
                print("  %d of %d (%.0f s)" % (k + 1, len(jobs), time.time() - t0), flush=True)
    rows = []
    print("\npicture: best index (offset from g + 1, score, place in Cb px); g + 1; best other index with the same noise "
          "image; best control (another noise image)   (* = found by `search`)")
    for g in gs:
        same = {F: v for (gg, F), v in res_.items() if gg == g and (F - g - 1) % 32 == 0}
        ctl = {F: v for (gg, F), v in res_.items() if gg == g and (F - g - 1) % 32 != 0}
        best = max(same, key=lambda F: same[F][0])
        sec = max((F for F in same if F != best), key=lambda F: same[F][0])
        cb = max(ctl, key=lambda F: ctl[F][0])
        rows.append(dict(g=g, found=g in found, K=maps[g][0], angle=maps[g][1], best=best - g - 1, best_score=same[best][0],
                         best_place=same[best][1], at_rule=same[g + 1][0], place_rule=same[g + 1][1], second=sec - g - 1,
                         second_score=same[sec][0], control_best=ctl[cb][0], control_offset=cb - g - 1,
                         scores={str(F - g - 1): v[0] for F, v in sorted(same.items())}))
        print("  %3d%s: best %+5d (%.3f at %s); g + 1 %.3f; next %+5d (%.3f); control %.3f (%+d)" % (
            g, "*" if g in found else " ", best - g - 1, same[best][0], same[best][1], same[g + 1][0], sec - g - 1,
            same[sec][0], ctl[cb][0], cb - g - 1))
    n1 = sum(r["best"] == 0 for r in rows)
    clear = sum(r["best"] == 0 and r["best_score"] - r["control_best"] >= 0.05 for r in rows)
    json.dump(dict(stamp(), field=FIELD, rule_best=n1, rule_best_clear=clear, rows=rows), open(os.path.join(a.out, name), "w"), indent=1)
    print("index: g + 1 the best of the %d indices of its noise image in %d of %d pictures (by chance about %.0f); in %d of them "
          "at least 0.05 above every index with another noise image" % (2 * a.k + 1, n1, len(rows), len(rows) / (2 * a.k + 1.0), clear))
    print("index: g + 1 is the best index in %d of %d pictures; lowest lead over the next index %.3f; %.0f s" % (
        n1, len(rows), min(r["best_score"] - r["second_score"] for r in rows), time.time() - t0))


# ----------------------------------------------------------------------------------------------- late

def cmd_late(a):
    """The drone side at the place where each picture of `index` matches the generator: in drone frame g - 35 and in
    the frame that `free` put first, when that is a relative (the same noise image, another place)."""
    t0 = time.time()
    rows_i = read(a.out, "shared_noise_index.json", "index")["rows"]
    free = {r["g"]: r for r in read(a.out, "shared_noise_free.json", "free")["rows"]}
    cx, cy, cw, ch = D.CROP
    jobs = []
    for r in rows_i:
        if r["best"] != 0:
            continue
        g, f = r["g"], r["g"] - 35
        sw, sh = int(round(1280 * r["K"] / 2)), int(round(720 * r["K"] * ASPECT / 2))
        x0, y0 = r["place_rule"][0] - cx, r["place_rule"][1] - cy          # field (Cb) to crop coordinates
        jobs.append((g, f, x0, y0, sw, sh, "g - 35"))
        fr = free.get(g)
        if fr and fr["best_frame"] != f and (fr["best_frame"] - f) % 32 == 0:
            jobs.append((g, fr["best_frame"], fr["place_best"][0], fr["place_best"][1], sw, sh, "relative %+d" % (fr["best_frame"] - f)))
    V = Videos()
    V.load_drone(sorted({q for j in jobs for q in range(j[1] - NB, j[1] + NB + 1) if 0 <= q <= D.LAST}))
    X, Y = np.meshgrid(3.0 * (cx + np.arange(cw)) + 1, 3.0 * (cy + np.arange(ch)) + 1)
    one = np.ones((ch, cw), np.float32)
    out = []
    print("late: the drone noise in the box where the satellite noise lands (crop px)\n"
          "picture, frame: box | fit to the generator | brightness change over 17 frames (sd) | slow part of the noise (sd) | valid share")
    for g, f, x0, y0, sw, sh, what in jobs:
        sl = (slice(max(y0, 0), min(y0 + sh, ch)), slice(max(x0, 0), min(x0 + sw, cw)))
        v = V.drone_valid(f)
        z = V.drone_grain(f)
        dz = nblur(z, v, BLUR)
        dz = dz - nblur(dz, v, BG)
        gz = nblur(generator_on(f + 36, X, Y).astype(np.float32), one, BLUR)
        gz = gz - nblur(gz, one, BG)
        m = v[sl]
        lum = np.stack([cv2.GaussianBlur(V.lu[q], (0, 0), 3)[sl] for q in range(f - NB, f + NB + 1) if q in V.lu])
        row = dict(g=g, f=f, what=what, box=[int(x0), int(y0), sw, sh], fit=ncc(dz[sl][m], gz[sl][m]),
                   change=float(np.median(lum.std(0))), slow=float(cv2.GaussianBlur(z, (0, 0), 16)[sl].std()), valid=float(m.mean()))
        out.append(row)
        print("  %3d, %4d (%s): x %3d, y %3d | %+.3f | %.2f | %.2f | %.2f" % (g, f, what, x0, y0, row["fit"], row["change"], row["slow"], row["valid"]))
    late = [r for r in out if r["what"] == "g - 35" and hold_of(r["g"])[0] >= 284]
    early = [r for r in out if r["what"] == "g - 35" and hold_of(r["g"])[0] < 284]
    rel = [r for r in out if r["what"] != "g - 35"]
    summ = {}
    for name, sel in (("late_views", late), ("early_views", early), ("relatives", rel)):
        if sel:
            summ[name] = {k: [float(min(r[k] for r in sel)), float(max(r[k] for r in sel))] for k in ("fit", "change", "slow", "valid")}
            print("%s (%d boxes): fit %+.3f to %+.3f; change %.2f to %.2f; slow part %.2f to %.2f; valid %.2f to %.2f" % (
                (name.replace("_", " "), len(sel)) + tuple(v for k in ("fit", "change", "slow", "valid") for v in summ[name][k])))
    json.dump(dict(stamp(), summary=summ, rows=out), open(os.path.join(a.out, "shared_noise_late.json"), "w"), indent=1)
    print("late: %d boxes; %.0f s" % (len(out), time.time() - t0))


# ----------------------------------------------------------------------------------------------- main

STEPS = dict(search=cmd_search, pairs=cmd_pairs, free=cmd_free, index=cmd_index, late=cmd_late)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    ap.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("search")
    s.add_argument("--only", default="", help="comma-separated pictures, for a trial")
    s = sub.add_parser("pairs")
    s.add_argument("--only", default="")
    s.add_argument("--png", default="", help="a folder for one picture of each pair: drone, satellite, generator")
    s = sub.add_parser("free")
    s.add_argument("--only", default="")
    s.add_argument("--found-only", action="store_true", help="only the pictures that `search` found")
    s.add_argument("--own-fit", action="store_true", help="K and angle of each pair's own fit (gives frame g - 35 a head start)")
    s = sub.add_parser("index")
    s.add_argument("--pictures", default="39,90,160,230,232,290,293,300,310,320,385,390,395,402,405",
                   help="comma-separated pictures (the default: 15 chosen by hand before the run to cover the views), or "
                        "'notfound': every picture of `free` that `search` did not find (126; about an hour; writes "
                        "shared_noise_index_notfound.json)")
    s.add_argument("--k", type=int, default=20, help="indices g + 1 + 32 k for k = -K..K")
    s.add_argument("--controls", default="-7,-5,-3,-2,-1,1,2,3,5,7,16", help="index offsets with other noise images")
    sub.add_parser("late")
    sub.add_parser("all")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    print("opencv %s, numpy %s" % (cv2.__version__, np.__version__), flush=True)
    if a.mode == "all":
        for m in ("search", "pairs", "free", "index", "late"):
            b = ap.parse_args(["--out", a.out, "--workers", str(a.workers), m])
            STEPS[m](b)
            print()
    else:
        STEPS[a.mode](a)


if __name__ == "__main__":
    main()
