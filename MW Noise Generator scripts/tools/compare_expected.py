"""Compare the outputs of a run with docs/EXPECTED.md and print a Markdown table: PASS, FAIL or NOT RUN for each check.

  python3 tools/compare_expected.py out/          # a folder that holds the outputs (searched recursively)

The outputs are the files that tools/run.sh writes (and the GitHub workflow, which calls it): the text output of each
tool and the CSV and JSON files of --out. A check passes when the ranking is the same (the best
offset or key, every win) and each value is within a small tolerance of our value, because other library versions and
other processors can change the last digit. Exit status 1 if any check fails; NOT RUN is not a failure.
"""
import os
import re
import sys
import csv
import json

ROWS = []


def find(root, name):
    for d, _, files in os.walk(root):
        if name in files:
            return os.path.join(d, name)
    return None


def text(root, name):
    p = find(root, name)
    return open(p, encoding="utf-8", errors="replace").read() if p else None


def table(root, name):
    p = find(root, name)
    if not p:
        return None
    with open(p, newline="") as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def check(name, expected, got, ok):
    ROWS.append((name, expected, "-" if got is None else got, "NOT RUN" if ok is None else ("PASS" if ok else "FAIL")))


def near(v, ref, tol):
    return abs(v - ref) <= tol


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "out"

    t = text(root, "step1_selftest.txt")
    check("1a generator self-test", "passed", t and t.strip().splitlines()[-1], None if t is None else "selftest passed" in t)
    t = text(root, "step1_crosscheck.txt")
    check("1b Python and C implementations", "PASS, 0 tiles differ", t and t.strip().splitlines()[-1],
          None if t is None else t.strip().endswith("PASS"))
    t = text(root, "step1_render.txt")
    if t is None:
        check("1c Test A, Random Seed 7 = frame XOR 7", "16 of 16", None, None)
        check("1c Test B, held-out frames (green)", "NCC 0.976-0.977", None, None)
    else:
        m = re.search(r"(\d+) of (\d+) frames match the prediction", t)
        check("1c Test A, Random Seed 7 = frame XOR 7", "16 of 16", m and "%s of %s" % m.groups(), bool(m) and m.group(1) == m.group(2) == "16")
        g = [float(x) for x in re.findall(r"held-out frame +\d+: NCC R [-0-9.]+ G ([-0-9.]+)", t)]
        c = [abs(float(v)) for tup in re.findall(r"control \(frame index \+ 1\): ([-0-9.]+) ([-0-9.]+) ([-0-9.]+)", t)
             for v in tup]
        ok = len(g) == 6 and min(g) >= 0.970 and max(c) <= 0.050
        check("1c Test B, held-out frames (green)", "NCC 0.976-0.977; controls at most 0.033",
              g and "NCC %.3f-%.3f; controls at most %.3f" % (min(g), max(g), max(c)), ok if g else False)

    p = find(root, "provenance.json")
    if p is None:
        check("2 provenance (archive digests and full downloads)", "all three files the same bytes", None, None)
    else:
        d = json.load(open(p))
        n = sum(1 for v in d["videos"] if v.get("index_digest_ok") and v.get("download_ok"))
        check("2 provenance (archive digests and full downloads)", "all three files the same bytes", "%d of %d" % (n, len(d["videos"])), d.get("all_ok") is True)
    s = table(root, "stereo.csv")
    if s is None:
        check("2 stereo = 2D picture shifted", "64 of 64 bands fit, median NCC 0.968", None, None)
    else:
        good = sorted(r["ncc_after_shift"] for r in s if r["ncc_after_shift"] >= 0.8)
        med = good[len(good) // 2] if good else 0.0
        check("2 stereo = 2D picture shifted", "64 of 64 bands fit, median NCC 0.968",
              "%d of %d bands fit, median NCC %.3f" % (len(good), len(s), med), len(good) == len(s) and med >= 0.950)

    s = table(root, "paste_check.csv")
    exp = "40-110 px: pasted 0.151, 0.222, own 0.018, 0.037; beyond 150 px: own 0.321, 0.322"
    if s is None:
        check("3 frame 1083: pasted grain of frame 1132", exp, None, None)
    else:
        z = {(int(r["frame"]), int(r["dist_lo"])): r for r in s}
        near_ = [z[(1083, 40)], z[(1083, 80)]]
        far_ = [z[(1083, 150)], z[(1083, 250)]]
        ok = all(r["pasted_1168"] > r["own_1119"] + 0.08 and
                 r["pasted_1168"] > max(r["pasted_1167"], r["pasted_1169"], r["pasted_1232"]) + 0.08 for r in near_) and \
            all(r["own_1119"] > r["pasted_1168"] + 0.2 for r in far_)
        got = "40-110 px: pasted %.3f, %.3f, own %.3f, %.3f; beyond 150 px: own %.3f, %.3f" % (
            near_[0]["pasted_1168"], near_[1]["pasted_1168"], near_[0]["own_1119"], near_[1]["own_1119"],
            far_[0]["own_1119"], far_[1]["own_1119"])
        check("3 frame 1083: pasted grain of frame 1132", exp, got, ok)

    s = table(root, "drone_search.csv")
    if s is None:
        check("3 drone search, frame 994", "offset 36, NCC 0.123; second 0.031", None, None)
    else:
        s.sort(key=lambda r: -r["ncc"])
        check("3 drone search, frame 994", "offset 36, NCC 0.123; second 0.031",
              "offset %d, NCC %.3f; second %.3f" % (s[0]["offset"], s[0]["ncc"], s[1]["ncc"]),
              s[0]["offset"] == 36 and near(s[0]["ncc"], 0.123, 0.010) and s[1]["ncc"] <= 0.045)
    s = table(root, "drone_scan.csv")
    if s is None:
        check("3 drone scan, held-out frames", "206 of 206 above all controls, median 0.167", None, None)
    else:
        keys = [k for k in s[0] if k.startswith("offset") and k != "offset36"]
        wins = sum(1 for r in s if all(r["offset36"] > r[k] for k in keys))
        v = sorted(r["offset36"] for r in s)
        med = v[len(v) // 2] if len(v) % 2 else 0.5 * (v[len(v) // 2 - 1] + v[len(v) // 2])
        check("3 drone scan, held-out frames", "206 of 206 above all controls, median 0.167",
              "%d of %d above all controls, median %.3f" % (wins, len(s), med), wins == len(s) == 206 and near(med, 0.167, 0.015))

    s = table(root, "sat_search.csv")
    if s is None:
        check("4 satellite search (2D copy)", "key 29, NCC 0.480; second 0.074", None, None)
    else:
        s.sort(key=lambda r: -r["ncc"])
        b = s[0]
        check("4 satellite search (2D copy)", "key 29, NCC 0.480; second 0.074",
              "key %d, NCC %.3f (sv %.2f, offset %d); second %.3f" % (b["key"], b["ncc"], b["sv"], b["offset"], s[1]["ncc"]),
              b["key"] == 29 and b["sv"] == 2.05 and abs(b["offset"] - 2074) <= 2 and near(b["ncc"], 0.480, 0.015)
              and s[1]["ncc"] <= 0.090)
    for name, label in (("satellite-holdout.txt", "4 satellite hold-out (2D copy)"),
                        ("satellite-holdout-eye.txt", "4 satellite hold-out (left eye)")):
        t = text(root, name)
        m = t and re.search(r"above every random key in (\d+) of (\d+) tests", t)
        check(label, "24 of 24", m and "%s of %s" % m.groups() if m else None,
              None if t is None else bool(m) and m.group(1) == m.group(2) == "24")

    def js(name):
        p = find(root, name)
        return json.load(open(p)) if p else None

    s = js("shared_noise_search.json")
    check("5 shared noise: search", "192 of 280 found, threshold 0.168",
          s and "%d of %d found, threshold %.3f" % (s["found"], s["tested"], s["threshold"]),
          None if s is None else s["tested"] == 280 and abs(s["found"] - 192) <= 2 and near(s["threshold"], 0.168, 0.005))
    p = js("shared_noise_pairs.json")
    sm = p and p["summary"]
    check("5 shared noise: pairs", "192 pairs, median +0.805, best of nearby frames in all; generator +0.877, +0.857",
          sm and "%d pairs, median %+.3f, best of nearby frames in %d; generator %+.3f, %+.3f" % (
              sm["n"], sm["median"], sm["best_of_nearby"], sm["drone_gen"], sm["sat_gen"]),
          None if p is None else abs(sm["n"] - 192) <= 2 and sm["best_of_nearby"] == sm["n"] and near(sm["median"], 0.805, 0.01)
          and near(sm["drone_gen"], 0.877, 0.01) and near(sm["sat_gen"], 0.857, 0.01))
    al = sm and sm.get("airliner")
    check("5 shared noise: the place follows the airliner", "slope -0.85 to -1.04 in 6 views",
          al and "slope %+.2f to %+.2f in %d views" % (max(x["slope"] for x in al), min(x["slope"] for x in al), len(al)),
          None if p is None else bool(al) and len(al) == 6 and all(-1.15 <= x["slope"] <= -0.75 for x in al))
    f = js("shared_noise_free.json")
    fs = f and f["summary"].get("found")
    check("5 shared noise: free search, found pictures", "g - 35 first in 186 of 192, its noise image first in 192",
          fs and "g - 35 first in %d of %d, its noise image first in %d" % (fs["rule_first"], fs["n"], fs["rule_first"] + fs["same_image_first"]),
          None if f is None else abs(fs["rule_first"] - 186) <= 3 and fs["rule_first"] + fs["same_image_first"] == fs["n"])
    nf = f and f["summary"].get("not_found")
    check("5 shared noise: free search, pictures not found", "of 126: g - 35 first in 40, its noise image first in 42 more",
          nf and "of %d: g - 35 first in %d, its noise image first in %d more" % (nf["n"], nf["rule_first"], nf["same_image_first"]),
          None if f is None else abs(nf["rule_first"] - 40) <= 4 and abs(nf["same_image_first"] - 42) <= 4)
    x = js("shared_noise_index.json")
    check("5 shared noise: satellite alone against the generator", "g + 1 best in 14 of 15",
          x and "g + 1 best in %d of %d" % (x["rule_best"], len(x["rows"])),
          None if x is None else x["rule_best"] >= 13 and len(x["rows"]) == 15)
    xn = js("shared_noise_index_notfound.json")
    nb = xn and sum(r["best"] == 0 for r in xn["rows"])
    nc = xn and sum(r["best"] == 0 and r["best_score"] - r["control_best"] >= 0.05 for r in xn["rows"])
    check("5 shared noise: the 126 pictures not found against the generator (index notfound, optional)",
          "g + 1 best in 109 of 126, 102 of them 0.05 above every other noise image",
          xn and "g + 1 best in %d of %d, %d of them 0.05 above every other noise image" % (nb, len(xn["rows"]), nc),
          None if xn is None else len(xn["rows"]) == 126 and abs(nb - 109) <= 4 and abs(nc - 102) <= 5)
    lt = js("shared_noise_late.json")
    ls = lt and lt["summary"]
    check("5 shared noise: drone side where the late pictures land", "fit 0.30-0.69 (late views) against 0.79-0.89 (relatives)",
          ls and "fit %.2f-%.2f (late views) against %.2f-%.2f (relatives)" % tuple(ls["late_views"]["fit"] + ls["relatives"]["fit"]),
          None if lt is None else ls["late_views"]["fit"][1] <= 0.75 and ls["relatives"]["fit"][0] >= 0.75)

    print("| Check | Expected (docs/EXPECTED.md) | This run | Result |")
    print("|---|---|---|---|")
    for r in ROWS:
        print("| %s | %s | %s | %s |" % r)
    fails = sum(1 for r in ROWS if r[3] == "FAIL")
    print()
    print("%d checks: %d PASS, %d FAIL, %d NOT RUN" % (len(ROWS), sum(r[3] == "PASS" for r in ROWS), fails,
                                                     sum(r[3] == "NOT RUN" for r in ROWS)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
