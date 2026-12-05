"""The raw noise of After Effects' Add Grain (Visual Infinity Grain Surgery), re-implemented from a static reading of the
plug-in's machine code. See docs/ALGORITHM.md.

  python3 tools/addgrain_noise.py --selftest

Rule:
  frame index  F = int(Animation Speed x layer time in frames)
  node seed    S = Random Seed XOR F            (Animate Smoothly fades in a second picture made with F + 1)
  on every row y, and at every x that is a multiple of 32, the random generator restarts with
               seed = S XOR ( (y + 256) << 16 | ((x + 256) & 0xFFE0) | 1 )
  the generator is ran2 (L'Ecuyer's combined generator with a Bays-Durham shuffle, as in Numerical Recipes in C) with a
  polar-method Gaussian times 0.5; three values are drawn per pixel (channel by channel), each multiplied by 2.
x and y are pixels of the layer at render resolution. Add Grain then filters, mixes and blends this noise
(data/addgrain_default_filter.json holds a linear filter for the default settings, fitted on our render).
"""
import argparse
import numpy as np

IM1, IM2 = 2147483563, 2147483399
IA1, IA2, IQ1, IQ2, IR1, IR2 = 40014, 40692, 53668, 52774, 12211, 3791
NTAB, NDIV = 32, 1 + (IM1 - 1) // 32
AM = np.frombuffer(np.uint32(0x30000001).tobytes(), np.float32)[0]      # 1 / IM1 as the plug-in stores it
RNMX = np.frombuffer(np.uint32(0x3F7FFFFE).tobytes(), np.float32)[0]    # largest value returned


def ran2_many(seeds, n):
    """n uniform values (float32, 0-1) for each seed, all generators side by side. Shape (len(seeds), n).
    A positive seed s starts the generator at idum = -s, as the plug-in does."""
    idum = np.abs(np.asarray(seeds, np.int64)).copy()
    idum[idum == 0] = 1
    idum2 = idum.copy()
    g = len(idum)
    iv = np.zeros((g, NTAB), np.int64)
    for j in range(NTAB + 7, -1, -1):
        k = idum // IQ1
        idum = IA1 * (idum - k * IQ1) - k * IR1
        idum[idum < 0] += IM1
        if j < NTAB:
            iv[:, j] = idum
    iy = iv[:, 0].copy()
    out = np.empty((g, n), np.float32)
    rows = np.arange(g)
    for i in range(n):
        k = idum // IQ1
        idum = IA1 * (idum - k * IQ1) - k * IR1
        idum[idum < 0] += IM1
        k = idum2 // IQ2
        idum2 = IA2 * (idum2 - k * IQ2) - k * IR2
        idum2[idum2 < 0] += IM2
        j = iy // NDIV
        iy = iv[rows, j] - idum2
        iv[rows, j] = idum
        iy[iy < 1] += IM1 - 1
        out[:, i] = np.minimum(iy.astype(np.float32) * AM, RNMX)
    return out


def gauss_many(seeds, n):
    """n Gaussian values per seed in the plug-in's order: polar method, v1 = 2u - 1 then v2, accept if 0 < r < 1,
    return 0.5 fac v1, keep 0.5 fac v2 for the next call, with fac = sqrt(-2 ln r / r)."""
    pairs = (n + 1) // 2
    tries = int(pairs / 0.785 * 1.25) + 40
    u = ran2_many(seeds, 2 * tries)
    v = (2.0 * u.astype(np.float64) - 1.0).astype(np.float32)
    v1, v2 = v[:, 0::2], v[:, 1::2]
    rsq = v1 * v1 + v2 * v2
    ok = (rsq < 1.0) & (rsq != 0.0)
    if (ok.sum(1) < pairs).any():
        raise RuntimeError("not enough tries")
    order = np.argsort(~ok, axis=1, kind="stable")[:, :pairs]
    r = np.arange(len(u))[:, None]
    v1, v2, rsq = (v1[r, order].astype(np.float64), v2[r, order].astype(np.float64), rsq[r, order].astype(np.float64))
    fac = 0.5 * np.sqrt(-2.0 * np.log(rsq) / rsq)
    out = np.empty((len(u), 2 * pairs))
    out[:, 0::2], out[:, 1::2] = fac * v1, fac * v2
    return out[:, :n]


def raw_noise(frame_index, random_seed, x0, y0, w, h, nchan=3):
    """Raw noise for layer pixels x0..x0+w-1, y0..y0+h-1 (x0 and w multiples of 32). Shape (h, w, nchan)."""
    if x0 % 32 or w % 32:
        raise ValueError("x0 and w must be multiples of 32")
    s = int(random_seed) ^ int(frame_index)
    ys = np.arange(y0, y0 + h)[:, None]
    xs = np.arange(x0, x0 + w, 32)[None, :]
    seeds = s ^ (((ys + 256) << 16) | ((xs + 256) & 0xFFE0) | 1)
    vals = gauss_many(seeds.ravel(), 32 * nchan) * 2.0
    return vals.reshape(h, w // 32, 32, nchan).reshape(h, w, nchan)


def column(frame_index, random_seed, key, y0, h, nchan=3):
    """One 32-px strip by its column key K = ((x + 256) >> 5) XOR (frame index >> 5) ... as seen in a frame whose
    index has the given low 5 bits: rows y0..y0+h-1. (raw_noise with x0 = (K - 8) * 32 gives column key K.)"""
    return raw_noise(frame_index, random_seed, (key - 8) * 32, y0, 32, h, nchan)


def selftest():
    a = raw_noise(5, 0, 0, 0, 64, 4)
    b = raw_noise(5 + 32, 0, 0, 0, 64, 4)
    # frame + 32: strip c shows strip c XOR 1 (bit 5 of x + 256)
    assert np.array_equal(b[:, :32], a[:, 32:]) and np.array_equal(b[:, 32:], a[:, :32])
    # Random Seed r at frame k = Random Seed 0 at frame k XOR r
    assert np.array_equal(raw_noise(3, 7, 0, 0, 32, 2), raw_noise(3 ^ 7, 0, 0, 0, 32, 2))
    big = raw_noise(0, 0, 0, 0, 320, 200)
    assert abs(big.mean()) < 0.02 and abs(big.std() - 1.0) < 0.02, (big.mean(), big.std())
    u = ran2_many([1, 2, 3], 2000)
    assert 0 < u.min() and u.max() < 1 and abs(u.mean() - 0.5) < 0.02
    print("selftest passed; raw noise mean %.4f, sd %.4f" % (big.mean(), big.std()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
    else:
        ap.print_help()
