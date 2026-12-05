"""Compare the two separate implementations of Add Grain's raw noise: tools/addgrain_noise.py (Python) and
tools/reference_c/addgrain_tiles.c (C, compiled here with the system C compiler into a temporary folder).

  python3 tools/crosscheck_c.py

Both were written from separate readings of the plug-in code. They must give the same values for every tile seed.
"""
import os
import sys
import ctypes
import tempfile
import subprocess
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addgrain_noise as gen  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference_c", "addgrain_tiles.c")


def main():
    tmp = tempfile.mkdtemp()
    lib = os.path.join(tmp, "addgrain_tiles.so")
    subprocess.run(["cc", "-O2", "-std=c11", "-shared", "-fPIC", SRC, "-o", lib, "-lm"], check=True)
    c = ctypes.CDLL(lib)
    c.generate.argtypes = [np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS"), ctypes.c_size_t,
                           np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")]
    rng = np.random.default_rng(1)
    worst, bad, n = 0.0, 0, 0
    for frame, seed in [(0, 0), (36, 0), (994 + 36, 0), (1, 7), (int(rng.integers(0, 4096)), int(rng.integers(0, 100)))]:
        x0, y0, w, h = 0, int(rng.integers(0, 900)), 1920, 40
        py = gen.raw_noise(frame, seed, x0, y0, w, h, 3)
        s = seed ^ frame
        ys = np.arange(y0, y0 + h)[:, None]
        xs = np.arange(x0, x0 + w, 32)[None, :]
        seeds = np.ascontiguousarray((s ^ (((ys + 256) << 16) | ((xs + 256) & 0xFFE0) | 1)).ravel().astype(np.int32))
        out = np.empty(len(seeds) * 96, np.float32)
        c.generate(seeds, len(seeds), out)
        cc = out.reshape(h, w // 32, 32, 3).reshape(h, w, 3)
        d = np.abs(cc - py).reshape(h, w // 32, -1).max(2)
        worst = max(worst, float(d.max()))
        bad += int((d > 1e-3).sum())
        n += d.size
        print("frame index %4d, Random Seed %2d, rows %d-%d: %d tiles, largest difference %.2e" % (
            frame, seed, y0, y0 + h - 1, d.size, d.max()))
    print("%d tiles; %d differ by more than 0.001; largest difference %.2e" % (n, bad, worst))
    print("PASS" if bad == 0 else "FAIL")


if __name__ == "__main__":
    main()
