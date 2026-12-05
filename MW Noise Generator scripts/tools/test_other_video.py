"""Run the drone grain test of this repository on any other video: a control that anyone can repeat.

The drone test (tools/drone_test.py, "search") takes one frame, predicts the grain of the generator with Random
Seed 0 for each of 2,048 frame offsets, fits three weights for each offset (and a shift of up to 1 px) so that
every offset has the same freedom, and prints the best match (NCC, a correlation). On the drone video, frame 994:
offset 36 at 0.123, and the best other offset at 0.031 (docs/EXPECTED.md).

This tool runs that test, unchanged, on another video. The video is first scaled to 1280x720, the size of the
drone video, and encoded again (H.264, CRF 12), so that the crop, the band and the geometry of the test are the
same. If the test found a "match" in any video, the match in the drone video would mean nothing. On a video whose
grain did not come from that generator, no offset stands out: the best is a chance value, about 0.02 to 0.04, and
the next best is nearly equal. The drone video itself, passed through the same scaling and encoding
(give videos/drone.mp4 as VIDEO), keeps its match: offset 36 at 0.116, next best 0.034.

  python3 tools/test_other_video.py --drone                 # the check: the drone video as it is, frame 994
  python3 tools/test_other_video.py videos/drone.mp4        # the check through the scaling and encoding
  python3 tools/test_other_video.py VIDEO --frame 994       # any other video

Power check (--plant A): would the test find the drone's grain in this video? The same test, with the drone's own
grain added to the video, at A times the drone's level. The planted grain is the part of the drone's noise that this
test sees: the generator's prediction for offset 36 (Random Seed 0, frame index = frame + 36, the layer at 2/3 with
its origin at the frame origin, blurred 1.2 grain px as in the search), with the three channel weights that the
search fits on the drone video at frame 994 and the drone's shift there (-1, 0). Its level in the test's band is
printed. It goes into the Cb plane of every frame 0-1488. (It is added after the scaling to 1280x720: added before,
it would be scaled with a video of another size or shape, and it would no longer have the drone's geometry.)

Where it is added. By default, into the decoded frames, after the scaling and the encoding, as numbers with
fractions: the level was measured in the decoded drone video, so the planted grain then has the drone's level as the
test sees it. With --plant-before-encoding, it is added before the encoding (H.264, CRF 12), with a dither of +-0.5
gray level before the rounding to whole numbers; the encoding then removes most of a fresh grain this small (on the
drone video about three quarters of it), so this is a harder case. Two checks on the drone video itself: --plant 1
adds a second copy of its grain (offset 36 goes from 0.116 to 0.228), and --plant -1 takes out the part of its grain
that the search sees at the drone's shift (the search then finds the rest of the drone's more blurred grain at a
neighboring shift, +1, -1: 0.104).

  python3 tools/test_other_video.py VIDEO --frame 994 --plant 1      # the drone's level
  python3 tools/test_other_video.py VIDEO --frame 994 --plant 0.5    # half of it
  python3 tools/test_other_video.py VIDEO --frame 994 --plant 1 --plant-before-encoding

The planted grain of the 1,489 frames is computed once (about 1 GB in the system's temporary folder, a few minutes)
and used again by later runs.

Our results on 21 other videos are in data/other_videos.tsv, and with the grain planted in
data/other_videos_power.tsv (docs/RESPONSES.md). About 5 minutes for each frame.
Needs FFmpeg, and the same Python packages as the other tools.
"""
import os
import sys
import io
import argparse
import hashlib
import tempfile
import contextlib
import subprocess
import multiprocessing as mp
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drone_test as dt  # noqa: E402
import addgrain_noise as gen  # noqa: E402
from common import VIDEOS, decode_yuv, dog, ncc  # noqa: E402

PLANT_SIGMA = 1.2       # blur of the predicted grain, grain px (as in the search)
PLANT_SHIFT = (-1, 0)   # the drone's best shift at offset 36, frame 994 (x, y; Cb px)
W, H = 1280, 720        # the drone video's size


def drone_weights():
    """The drone's grain as the search sees it: the three channel weights of offset 36 on the drone video, frame 994,
    at the drone's shift. Returns the weights, the level of that grain in the test's band (SD of the fitted part, Cb
    gray levels), the SD of the whole band-passed residual, and the NCC of the two."""
    f, r0, r1 = 994, 100, 200
    R = dt.residuals(os.path.join(VIDEOS, "drone.mp4"), {f})
    P, m = dt.predicted(f + 36, 0, (r0, r1), sigma=PLANT_SIGMA)
    dx, dy = PLANT_SHIFT
    Q = P[:, m + dy:m + dy + (r1 - r0), m + dx:m + dx + dt.CROP[2]].reshape(3, -1).T.astype(np.float64)
    Q = Q - Q.mean(0)
    t = R[f][r0:r1].astype(np.float64).ravel()
    t = t - t.mean()
    c = np.linalg.lstsq(Q, t, rcond=None)[0]
    return c, float((Q @ c).std()), float(t.std()), ncc(Q @ c, t)


def window():
    """The part of the Cb plane (640 x 360) that the planted grain covers: the picture area and an 8 px margin."""
    x, y, cw, ch = dt.CROP
    m = 8
    dx, dy = PLANT_SHIFT
    return max(y - m - dy, 0), min(y + ch + m - dy, H // 2), max(x - m - dx, 0), min(x + cw + m - dx, W // 2)


def grain_field(F, c):
    """The planted grain for frame index F on the window of the Cb plane: the prediction of drone_test.predicted for
    the whole picture area (raw noise, Random Seed 0, layer at 2/3, blur PLANT_SIGMA grain px, reduced to the Cb grid)
    without its band-pass, weighted by c, moved by the drone's shift. The test band-passes it like the video."""
    x, y, cw, ch = dt.CROP
    m, k = 8, 3
    X0, X1, Y0, Y1 = x - m, x + cw + m, y - m, y + ch + m
    gx0 = int(np.floor(X0 * k / 32.0)) * 32
    gx1 = int(np.ceil(X1 * k / 32.0)) * 32
    gy0, gy1 = int(Y0 * k), int(Y1 * k)
    raw = gen.raw_noise(F, 0, gx0, gy0, gx1 - gx0, gy1 - gy0, 3).astype(np.float32)
    a = int(X0 * k) - gx0
    raw = raw[:, a:a + int((X1 - X0) * k)]
    g = np.zeros((Y1 - Y0, X1 - X0), np.float64)
    for i in range(3):
        b = cv2.GaussianBlur(raw[..., i], (0, 0), PLANT_SIGMA)
        g += c[i] * cv2.resize(b, (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_AREA)
    # the search matches video pixel (X, Y) with prediction pixel (X + dx, Y + dy)
    dx, dy = PLANT_SHIFT
    ya, yb, xa, xb = window()
    return g[ya + dy - Y0:yb + dy - Y0, xa + dx - X0:xb + dx - X0].astype(np.float32)


_C = None


def _field(i):
    return i, grain_field(i + 36, _C)


def plant_cache(c, n):
    """The planted grain of frames 0..n-1 at the drone's level (A = 1), computed once and kept in a file."""
    global _C
    ya, yb, xa, xb = window()
    key = hashlib.sha256(np.round(c, 9).tobytes() + repr((PLANT_SIGMA, PLANT_SHIFT, n, dt.CROP)).encode()).hexdigest()[:16]
    path = os.path.join(tempfile.gettempdir(), "addgrain_drone_plant_%s.f32" % key)
    shape = (n, yb - ya, xb - xa)
    if not os.path.exists(path):
        print("computing the planted grain of %d frames once (%s)" % (n, path), flush=True)
        part = path + ".part%d" % os.getpid()
        mm = np.lib.format.open_memmap(part, mode="w+", dtype=np.float32, shape=shape)
        _C = c
        with mp.get_context("fork").Pool(max(1, min(8, (os.cpu_count() or 2) - 1))) as pool:
            for k, (i, f) in enumerate(pool.imap_unordered(_field, range(n), chunksize=8)):
                mm[i] = f
                if (k + 1) % 250 == 0:
                    print("  %d of %d frames" % (k + 1, n), flush=True)
        mm.flush()
        del mm
        os.replace(part, path)
    return np.load(path, mmap_mode="r")


def frame_rate(video):
    for entry in ("avg_frame_rate", "r_frame_rate"):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=" + entry,
                            "-of", "csv=p=0", video], capture_output=True, text=True, check=True).stdout.strip()
        try:
            num, den = (r.split("/") + ["1"])[:2]
            if float(den) > 0 and 1.0 <= float(num) / float(den) <= 120.0:
                return r
        except ValueError:
            pass
    return "24"


def planted_copy(video, dst, amp, cache):
    """Scale the video to 1280x720 (as without --plant), add amp x the planted grain to the Cb plane of each frame,
    and encode the result once (H.264, CRF 12)."""
    n = cache.shape[0]
    ya, yb, xa, xb = window()
    ysz, csz = W * H, (W // 2) * (H // 2)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", video, "-frames:v", str(n),
                            "-vf", "scale=1280:720,format=yuv420p", "-fps_mode", "vfr", "-f", "rawvideo",
                            "-pix_fmt", "yuv420p", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-nostdin", "-f", "rawvideo", "-pix_fmt", "yuv420p",
                            "-s", "%dx%d" % (W, H), "-r", frame_rate(video), "-i", "-", "-c:v", "libx264", "-crf", "12",
                            "-preset", "veryfast", "-an", dst], stdin=subprocess.PIPE)
    i = 0
    while True:
        buf = dec.stdout.read(ysz + 2 * csz)
        if len(buf) < ysz + 2 * csz:
            break
        a = np.frombuffer(buf, np.uint8).copy()
        if i < n and amp != 0:
            U = a[ysz:ysz + csz].reshape(H // 2, W // 2)
            # The planted grain is small (about 0.17 gray level in the pixels). Added to whole-number pixel values and
            # rounded, most of it would be lost; a render adds grain before the picture is rounded, and the picture's
            # own fractions then act as a dither. So a uniform dither of +-0.5 is added before the rounding.
            d = np.random.default_rng(i).uniform(-0.5, 0.5, (yb - ya, xb - xa))
            U[ya:yb, xa:xb] = np.clip(np.rint(U[ya:yb, xa:xb] + amp * cache[i] + d), 0, 255)
        enc.stdin.write(a.tobytes())
        i += 1
    enc.stdin.close()
    if enc.wait() or dec.wait():
        sys.exit("ffmpeg failed while making the planted copy")
    return i


def residuals_planted(video, keep, amp, cache):
    """drone_test.residuals, with amp x the planted grain added to the decoded Cb plane of each frame (no rounding)."""
    x, y, w, h = dt.CROP
    ya, yb, xa, xb = window()
    acc = np.zeros((h, w), np.float64)
    kept, n = {}, 0
    for i, Y, U, V in decode_yuv(video, dt.LAST + 1):
        u = U.astype(np.float32)
        if i < cache.shape[0]:
            u[ya:yb, xa:xb] += amp * cache[i]
        r = dog(u[y:y + h, x:x + w], *dt.BAND)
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", nargs="?")
    ap.add_argument("--drone", action="store_true", help="the check: videos/drone.mp4 as it is, frame 994")
    ap.add_argument("--frame", type=int, default=994, help="the frame to test (it must be in the first %d frames)" % (dt.LAST + 1))
    ap.add_argument("--out", help="also save the scores of all 2,048 offsets here (CSV)")
    ap.add_argument("--plant", type=float, default=None,
                    help="power check: add the drone's grain at this multiple of its level (1 = the drone's level)")
    ap.add_argument("--plant-before-encoding", action="store_true",
                    help="add the planted grain before the encoding, not into the decoded frames (a harder case)")
    a = ap.parse_args()
    if not a.drone and not a.video:
        ap.error("give a video, or --drone")
    if a.plant_before_encoding and (a.plant is None or a.drone):
        ap.error("--plant-before-encoding needs --plant and a VIDEO (give videos/drone.mp4, not --drone)")
    video = os.path.join(VIDEOS, "drone.mp4") if a.drone else a.video
    frame = 994 if a.drone else a.frame
    with tempfile.TemporaryDirectory() as tmp:
        src = video
        cache = None
        if a.plant is not None:
            c, level, total, r = drone_weights()
            print("planted grain: %+.2f x the drone's grain as the test sees it (weights %s; its level in the test's band "
                  "%.3f Cb gray levels, %.2f of the drone's whole band-passed noise of %.3f; NCC %.3f); added %s" % (
                      a.plant, " ".join("%+.4f" % v for v in c), level, level / total, total, r,
                      "before the encoding" if a.plant_before_encoding else "to the decoded frames"), flush=True)
            cache = plant_cache(c, dt.LAST + 1)
        if a.plant_before_encoding:
            src = os.path.join(tmp, "planted.mp4")
            k = planted_copy(video, src, a.plant, cache)
            print("planted copy: %d frames, grain added to %d of them" % (k, min(k, cache.shape[0])), flush=True)
        elif not a.drone:                                       # the same size as the drone video
            src = os.path.join(tmp, "scaled.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-i", video, "-frames:v", str(dt.LAST + 1),
                            "-vf", "scale=1280:720,format=yuv420p", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast",
                            "-an", src], check=True)
        if a.plant is not None and not a.plant_before_encoding:
            R = residuals_planted(src, {frame}, a.plant, cache)
        else:
            R = dt.residuals(src, {frame})
        if frame not in R:
            sys.exit("frame %d is not in the first %d frames of this video: give --frame" % (frame, dt.LAST + 1))
        out = a.out or os.path.join(tmp, "offsets.csv")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            dt.search(argparse.Namespace(frame=frame, offsets="0:2048", sigma=1.2, out=out), R)
        res = np.loadtxt(out, delimiter=",", skiprows=1)
    o = np.argsort(-res[:, 1])
    print(buf.getvalue().rstrip())
    print("%s, frame %d: best offset %d at NCC %.3f; next best %.3f; median of all 2,048 offsets %.3f" % (
        os.path.basename(video), frame, res[o[0], 0], res[o[0], 1], res[o[1], 1], np.median(res[:, 1])))
    if a.plant is not None:
        s36 = float(res[res[:, 0] == 36, 1][0])
        other = res[res[:, 0] != 36]
        j = int(np.argmax(other[:, 1]))
        print("planted %+.2f: offset 36 at NCC %.3f, rank %d of %d; best other offset %d at %.3f" % (
            a.plant, s36, 1 + int((res[:, 1] > s36).sum()), len(res), other[j, 0], other[j, 1]))
    print("(the drone video, frame 994: offset 36 at 0.123, next best 0.031; through the scaling and encoding: 0.116 and 0.034)")


if __name__ == "__main__":
    main()
