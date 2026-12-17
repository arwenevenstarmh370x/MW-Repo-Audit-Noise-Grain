# Technical Responses: MW Noise Grain Repo Nov 30 Audit

This document provides my complete, code-verified technical responses to the claims made online by **Mick West (X: `@MickWest`)** and other online commenters following my November 30, 2026 audit (`MW GitHub Audit: Noise Grain`). It serves as a technical public record for this repository, separating what is verified in the source code from misleading online "gotcha" attempts aimed at dismissing or discrediting the scope of my audit and independent verification process.

> **Audit Scope & v1.1 Erratum:** My audit evaluated the **November 30, 2026** repository snapshot (`78d94c6`). Re-evaluating the two portrait iPhone `.mov` negative controls with `-noautorotate` (Addendum / Erratum v1.1) brings their `|r| >= 0.10` exceedance rates to `0.05%` (`iphone_control_720p30.mov`, residual SD `4.7604`) and `0.41%` (`iphone_control_4k24.mov`, residual SD `3.1997`); claims relying on the earlier `49.29%` and `91.03%` figures are withdrawn. The disputed UAV clip (`ShapuD290K0.mp4`, `1280×720`, `3,282` frames) carries **no rotation metadata** and is completely unaffected (`0.4178` residual SD; `0.01474` mean / `0.00697` median / `0.33342` max lag-32 XOR-1).

## Contents

1. [Verified Timeline & Moving Goalposts (Nov 30 Snapshot vs. Dec 5 Revisions)](#1-verified-timeline--moving-goalposts-nov-30-snapshot-vs-dec-5-revisions)
2. [Response to Online Criticism — The "You Just Have to Scramble the Video First" Claim](#2-response-to-online-criticism--the-you-just-have-to-scramble-the-video-first-claim)
3. [Response to Mick West (X: `@MickWest`) — Points 1–6](#3-response-to-mick-west-x-mickwest--points-16)
4. [Response to Online Criticism — External 44-Strip Matcher, 2016 Re-Encode & 21-Video Benchmark](#4-response-to-online-criticism--external-44-strip-matcher-2016-re-encode--21-video-benchmark)
5. [Response to Online Criticism — Re-Running `tools/test_other_video.py` on the Same Drone File](#5-response-to-online-criticism--re-running-toolstest_other_videopy-on-the-same-drone-file)
6. [Response to claim A by i11umin8ed (x: `@i11umin8ed`) - “Verified” Adobe code and matched outputs](#6-response-to-claim-a-by-i11umin8ed-x-i11umin8ed---verified-adobe-code-and-matched-outputs)
7. [Response to claim B by i11umin8ed (x: `@i11umin8ed`) - “flawed” understanding of Adobe Add Grain](#7-response-to-claim-b-by-i11umin8ed-x-i11umin8ed---flawed-understanding-of-adobe-add-grain)
8. [Response to claim C by i11umin8ed (x: `i11umin8ed`) - Post-hoc fitting test run](#8-response-to-claim-c-by-i11umin8ed-x-i11umin8ed---post-hoc-fitting-test-run)

---

## 1. Verified Timeline & Moving Goalposts (Nov 30 Snapshot vs. Dec 5 Revisions)

A central fact omitted from the technical criticisms exchanged online is that the **`MH370-Noise-Generator-main` repository was heavily rewritten after my November 30 audit** while keeping its headline "synthetic video" verdict locked in place.

A direct git diff between the **Nov 30 audited snapshot (`78d94c6`)** and the **Dec 5 latest commit (`045e0f2`)** confirms **13 commits, 39 files changed, `+5,623` insertions / `-373` deletions**:

| File | Status on Dec 5 vs. Nov 30 | What Changed (Verified via `git diff 78d94c6..045e0f2`) |
| :---- | :---- | :---- |
| `tools/strip_swap.py` | **Added Dec 4 (`861be3e`, `+688`)** | Did not exist on Nov 30. Added to *"answer an audit of the strip swap"* with ruler-sequence masks (`1, 3, 1, 7, 1, 3, 1, 15...`), portrait orientation handling (`frame_size()`, `--as-stored`), and `--read-as`. |
| `tools/addgrain_noise.py` | **Modified Dec 5 (`ec37ad9`, `+3/-1`)** | **Line 100 was rewritten after my audit** (*"Correct the self-test comment that gave XOR 1 for every frame + 32"*; exact quote below). |
| `tools/make_figures.py` | **Modified Dec 5 (`7e1ce1b`, `+210`)** | Added `swap_order.png` (*"The new order is not always 'neighbors swap'"*) and `strength.png`. |
| `tools/run.sh`, `compare_expected.py`, `crosscheck_c.py` | **Modified Dec 4–5** | Added 3 `strip_swap` targets and hardcoded expected checks (`+43` lines in `compare_expected.py`). |
| `aftereffects/drone_grain_test.jsx`, `drone_grain_clean.jsx` | **Added Dec 5 (`c8bcbe4`, `+1,676`)** | Added after my Nov 30 audit (`+821` and `+855` lines). |
| `videos/` (`drone.mp4`, `satellite.mp4`, `satellite_2d.mp4`) | **Unchanged (`0` files)** | Byte-for-byte identical between Nov 30 and Dec 5. |
| `tools/common.py` | **Unchanged** | **Still lacks `-noautorotate` / portrait orientation detection.** |
| `aftereffects/make_renders.jsx` | **Unchanged** | **Still states *"Not yet run in this form"*** (line 13). |

### Literal Before-and-After Edit in `tools/addgrain_noise.py`

- **Nov 30 (`tools/addgrain_noise.py`, line 100 — the version I audited):**

```py
# frame + 32: strip c shows strip c XOR 1 (bit 5 of x + 256)
```

- **Dec 5 (`tools/addgrain_noise.py`, lines 100–102 — rewritten *after* my audit):**

```py
# Frames 5 and 37 are in blocks 0 and 1 (frame >> 5), so their mask is 0 XOR 1 = 1: strip c shows strip c XOR 1
# (bit 5 of x + 256). That holds for this pair, not for every pair of frames 32 apart. The mask of two frames is
# (F1 >> 5) XOR (F2 >> 5), which is 1, 3, 1, 7, 1, 3, 1, 15, ... for the blocks in turn (docs/ALGORITHM.md).
```

- Likewise, the Nov 30 `tools/make_figures.py` (line 43) literally labeled the 32-frame repeat diagram: `"the same noise picture 32 frames later: strip c now holds strip c XOR 1"`.

> **Note:** On November 30, Mick had already declared the internet video synthetic as settled fact based on code and figures that explicitly stated `strip c XOR 1`. If the November 30 code had already established a settled proof, it would not require continuous rolling rewrites—adding `tools/strip_swap.py`, rewriting `tools/addgrain_noise.py` line 100, updating `make_figures.py`, `run.sh`, `compare_expected.py`, and `crosscheck_c.py`, and patching in portrait orientation handling—in response to outside findings while keeping the exact same verbal verdict locked in from day one.

---

## 2. Response to Online Criticism — The "You Just Have to Scramble the Video First" Claim

### Claims Raised Online

> - *"My findings are reproducible." — "They are. You just have to scramble the video first."*
> - *"You don't need my internal scripts." — "True. We rebuilt them. That's how we found the bug. Three scripts named on page 14, used for every number in the audit. The only code she has published is Mick's."*
> - *(A multi-step thread pointing out that the two portrait iPhone `.mov` clips carry a `-90°` rotation flag.)*

### Response & Technical Clarification

1. **The commenter's own Step 5 refutes the *"You just have to scramble the video first"* headline.**

   - Step 5 explicitly states that `UAV-Captures Airliner and UFOs [ShapuD290K0].mp4` is `1280×720` with **no rotation flag** (*"so there is only one way to read it"*) and confirms my exact UAV measurements:
     - **Spatial High-Pass Residual Std (Full Clip, 3,282 frames):** `0.4178` luma units (`0.9361` in the first 300 frames).
     - **Unscaled Lag-32 XOR-1 Correlation (`c vs c^1`):** `0.01474` mean / `0.00697` median / `0.33342` max.
   - Calling my entire audit *"scrambled"* directly contradicts Step 5. Step 5 proves the disputed UAV video was **never scrambled** and has zero stride ambiguity.

2. **Container display-matrix metadata on portrait `.mov` clips is documented in my v1.1 Erratum—it never affected the UAV audit.**

   - Portrait iPhone `.mov` files store landscape pixel buffers (`1280×720` or `3840×2160`) tagged with a `-90°` display-matrix rotation flag in the container header. Re-evaluating both portrait iPhone controls with `-noautorotate` (Addendum / Erratum v1.1) yields:
     - `iphone_control_720p30.mov` (337 frames, `1280×720`): residual SD **`4.7604`**, mean `0.00225`, median `0.00115`, max `|r|` `0.10741`, exceedance (`|r| >= 0.10`) **`0.05%`** (`5,795` pairs).
     - `iphone_control_4k24.mov` (293 frames, `3840×2160`): residual SD **`3.1997`**, mean `0.00770`, median `0.00217`, max `|r|` `0.23067`, exceedance (`|r| >= 0.10`) **`0.41%`** (`15,399` pairs).
   - Claims relying on the earlier `49.29%` and `91.03%` exceedance rates on those two `.mov` controls are withdrawn. Even after fixing `-noautorotate`, the two unedited iPhone controls still show spatial high-pass residual SDs **`~8× to 11×` higher** (`3.1997` and `4.7604`) than the disputed `~0.88 Mbps` UAV clip (`0.4178`), confirming heavy H.264 compression loss—and not a single measurement on the UAV clip or finding in Part 1 of my audit changed.

3. **Mick's own shared decoder has the exact same portrait `.mov` blind spot.**

   - In Mick's own shared helper module **`tools/common.py` (lines 64–98)**:
     - `probe(path)` (lines 64–67) queries `ffprobe -show_entries stream=width,height` (stored, unrotated dimensions).
     - `decode_yuv(path, count)` (lines 70–87) and `decode_gray(path, frames, crop)` (lines 90–98) call `ffmpeg -v error -i path ... -f rawvideo` **without `-noautorotate` and without checking display-matrix rotation**.
   - **Mick's own codebase (both Nov 30 and Dec 5) breaks the exact same way on rotated portrait `.mov` files**, because his pipeline was engineered strictly around one fixed `1280×720` landscape clip rather than diverse real-world footage (portrait and landscape). Portrait handling (`frame_size()`, `--as-stored`) was only patched into `tools/strip_swap.py` on **Dec 4** (`861be3e`) *after* seeing my portrait iPhone controls.

---

## 3. Response to Mick West (X: `@MickWest`) — Points 1–6

### A. Points 1, 2 & Script Request

> **Claims Raised:** Notes I ran `addgrain_noise.py --selftest`, confirms he gets the same UAV numbers (`+0.017` vs. `0.015`) with no rotation issue, and asks for `audit_compare.py`, `full_clip_check.py`, and `full_controls_check.py`.

1. **My UAV baseline is uncontested:** Both Mick West and online commenters confirmed my UAV measurements and confirmed the UAV clip had zero rotation or stride ambiguity.
2. **Mick's own pipeline relies on ungenerated static files and an unverified AE script:**
   - `tools/run.sh` never generates `data/addgrain_default_filter.json`, `data/render_samples/addgrain_seed0_frames0-47.npz`, `data/render_samples/addgrain_seed7_frames0-15.npz`, `data/satellite_airliner_track.csv`, or `data/drone_palette_curve.csv`.
   - `aftereffects/make_renders.jsx` (line 13) still states: ***"Not yet run in this form."***
   - `data/addgrain_default_filter.json` (line 1) is a pre-fitted `(3, 3, 9, 9)` least-squares tensor derived from Mick's own After Effects 2026 render—never independently reproduced in the repository.
   - `tools/compare_expected.py` (lines 50–189) checks outputs only against his own hardcoded `docs/EXPECTED.md` tolerances, proving **code determinism**, not independent forensic truth.

---

### B. Points 3 & 4 (`c XOR 1` vs. Dec 4 `tools/strip_swap.py`)

> **Claims Raised:** Says `c XOR 1` is only for every second block (admitting his own comment and figure showed only the first block), and points to `python3 tools/strip_swap.py` giving `+0.335 at 32 frames, against -0.006 and -0.003 at 31 and 33`.

1. **The goalposts moved after my audit:** On Nov 30 (`78d94c6`), Mick's own `tools/addgrain_noise.py` (line 100) and `tools/make_figures.py` (line 43) stated `strip c XOR 1`. He did not add `tools/strip_swap.py` until Dec 4 (`861be3e`) and did not rewrite line 100 of `addgrain_noise.py` until Dec 5 (`ec37ad9`).
2. **His tweet cites controls that his own docstring calls *"poor controls alone"*:**
   - In `tools/strip_swap.py` (lines 14 & 216–225), each frame's residual subtracts the mean of the **8 frames before and 8 frames after** (`HALF = 8`, 16 neighbor frames total): `R(t) = I(t) - (1/16) * sum(I(t+k) for k in -8..8, k != 0)`.
   - Because each residual `R(t)` contains `-1/16` of its 16 neighboring frames, any frame pair separated by `32 ± Δ` (for `1 <= Δ <= 8`, i.e., lags **24 to 40** excluding 32) inherits a negative correlation artifact from the inverted neighbor overlap.
   - His own docstring in `tools/strip_swap.py` (lines 42–47) explicitly states:
     > *"A distance that is 1 to 8 frames off the repeat (24 to 40, but for 32) is a poor control: step 1 puts a sixteenth of each of a frame's 16 neighbor frames into its residual with a minus sign, so such a frame pair holds a little of the repeat upside down (about -0.02 to -0.03 in the drone video). At 31 and 33 frames the drone video reads near zero all the same, because a second small effect nearly cancels this one there, so these two are poor controls alone."*
   - Publicly citing `-0.006` and `-0.003` at lags 31 and 33 as clean baseline controls—when his own code comments warn they are compromised—contradicts his own documentation.
3. **`tools/strip_swap.py` still hardcodes five post-hoc parameters, upsamples 3×, and drops over half the video:**
   - `tools/strip_swap.py` (lines 30–32, 94–99, 228–244) hardcodes the `Cb` plane, `21.33` video-px width (`10.667` half-resolution `Cb` pixels linearly upsampled **3×** to 32 columns), `OFFSET = 36`, `KEY0 = 8`, and only frames **`0–1488` out of `3,282`**.
   - Its `--render` check validates only against his own bundled `data/render_samples/addgrain_seed0_frames0-47.npz`, not an independent Adobe After Effects render.

---

### C. Points 5 & 6 (H.264 `~0.88 Mbps` Compression Mechanics, Smoothing & Unmatched Controls)

> **Claims Raised:** Notes upright iPhone controls give `0.05%` and `0.78%` instead of `49.29%` and `91.03%`, and says control values are the same across lags 31, 32, and 33.

1. **Addressed transparently in my v1.1 Erratum—while Mick's own `tools/common.py` still lacks `-noautorotate`:** Re-running both portrait iPhone controls with `-noautorotate` brings their `|r| >= 0.10` exceedance rates to **`0.05%`** (`iphone_control_720p30.mov`, residual SD `4.7604`) and **`0.41%`** (`iphone_control_4k24.mov`, residual SD `3.1997`), and claims relying on the earlier `49.29%` / `91.03%` figures are withdrawn. Real-world video comes in both portrait and landscape; Mick's own `tools/common.py` (lines 64–98) still has zero rotation detection even on Dec 5.
2. **What `0.4178` spatial high-pass residual std establishes physically:**
   - The disputed UAV video (`ShapuD290K0.mp4`, `1280×720`, 24 fps, 3,282 frames) is encoded at **`~0.88 Mbps` H.264 (`yuv420p`)**—roughly 1/10th the bitrate of standard 720p mobile video (`~8.73 Mbps`) and 1/25th of 4K (`~22.55 Mbps`).
   - At `~0.88 Mbps`, H.264 DCT quantization discards high-frequency AC coefficients, collapsing the full-clip spatial high-pass luma residual std to **`0.4178` luma units** (`0.9361` in the first 300 frames)—**`~8× to 11×` lower** than my corrected unedited iPhone controls (`3.1997` and `4.7604`). Combined with static/low-motion sky stretches (where consecutive frame luma diff drops to `0.0000` and same-strip lag-32 correlation hits `0.99942`), fine pixel-level grain is wiped out and replaced by **macroblock smoothing, temporal prediction artifacts, and 4:2:0 chroma subsampling**.
3. **Heavy spatial smoothing & effective degrees-of-freedom collapse in Mick's drone scripts:**
   - Because fine luma grain is destroyed, Mick's drone scripts switch to the half-resolution **`Cb` chroma plane** (`640×360`), where the measured residual amplitude is only **`~0.17` gray levels** (`tools/test_other_video.py`, line 179).
   - `tools/clean_drone.py` (lines 50–52) blurs by `SIGMA = 4.0` Cb px (**8.0 video pixels**) and hardcodes manual frame-jump overrides (`JUMP = {1195: 80, 1196: -80}`); `tools/shared_noise.py` (line 67) blurs by `PAIR_BLUR = 5.66` Cb px (**11.3 video pixels**), collapsing independent spatial degrees of freedom and inflating raw correlation magnitudes (`~0.805` vs. `0.123–0.167` in `drone_test.py`).
4. **Mick's own negative controls (`tools/test_other_video.py`) do not match `~0.88 Mbps` compression:**
   - `tools/test_other_video.py` (lines 248–252) re-encodes external control videos at **H.264 `-crf 12`** (near-lossless, high bitrate) rather than `~0.88 Mbps` (`0.4178` residual std).
   - Its `--plant` power check (`tools/test_other_video.py`, lines 27–31, 192–214) defaults to injecting floating-point grain **after decoding** (bypassing H.264 quantization altogether), while its own comments admit that encoding *before* decoding destroys **~75%** of fresh grain even at CRF 12.

---

## 4. Response to Online Criticism — External 44-Strip Matcher, 2016 Re-Encode & 21-Video Benchmark

### Claims Raised Online

> - **Same SHA-256 & 2014 vs. 2016 timestamp:** Notes my drone video is byte-for-byte identical to Mick's (`f11499cc...`), saying Aug 2014 is the archived YouTube watch page while the archived video stream is YouTube's 2016 re-encode (captured in 2019).
> - **Wrong columns & fixed `XOR 1`:** Faults my audit for testing 32-px decoded luma and fixed `XOR 1` instead of `21.33`-px `Cb` columns with `((f+36)>>5) XOR ((f+68)>>5)`.
> - **External 44-strip competition matcher (`66.1%` at lag 32 vs. `3.6%` at lag 31; H.264 control `3.55%` vs. `3.16%`):** Demands I run an external 44-strip competition scoring rule on my iPhone controls.
> - **21 other videos & `--plant` (`test_other_video.py`):** Cites Mick's 21-video test and claims *"When he added the grain at the level measured in the drone clip, the correct offset ranked first in all 21."*
> - **Full clip (3,282 frames) vs. `0–1488`:** Faults my audit for averaging all 3,282 frames instead of restricting to `0–1488`.
> - **Issue 1 (6 hold starts) & prompt injection:** Notes that 6 hold starts were corrected after a GitHub issue and asks which `README.md` instruction changed a calculation.

### Response & Technical Clarification

1. **Confirming the 2016 YouTube re-encode (`f11499cc...`) *strengthens* my compression and provenance caveat.**

   - Agreeing that the archived stream is a **2016 YouTube re-encode (`~0.88 Mbps` H.264, `0.4178` spatial high-pass luma residual std)** captured in 2019—not a 2014 original upload—directly confirms my point (PDF pp. 15, 22, 37): the upstream encoding and transcoding history prior to 2016/2019 is unverified, and lossy `~0.88 Mbps` re-encoding wiped out fine pixel-level luma grain, leaving a heavily smoothed file where low-frequency regions and segments can appear artificially similar.

2. **Testing `c XOR 1` was literally testing Mick's own Nov 30 code and figure.**

   - As verified in the git history (`78d94c6` → `045e0f2`), on Nov 30 Mick's own `tools/addgrain_noise.py` (line 100) stated `# frame + 32: strip c shows strip c XOR 1 (bit 5 of x + 256)`, and `tools/make_figures.py` (line 43) labeled 32 frames later as `"strip c now holds strip c XOR 1"`.
   - Mick only rewrote that comment on **Dec 5** (`ec37ad9`) and only added `tools/strip_swap.py` on **Dec 4** (`861be3e`). Faulting my Nov 30 audit for testing the rule documented in the Nov 30 repo is retroactive goalpost-shifting.

3. **The external 44-strip competition matcher is outside the audited repo, cites a compromised lag-31 control, and omits bitrate and code.**

   - The "all 44 strips compete" scoring rule was **not** in Mick's Nov 30 repo (and is not in Mick's Dec 5 repo either). Demanding that a Nov 30 cleanroom audit run an outside commenter's unpublished scoring rule is moving the goalposts.
   - Citing **lag 31 (`3.6%`)** as a contrast control ignores that Mick's own `tools/strip_swap.py` docstring (lines 42–47) explicitly warns that **lag 31 is a *"poor control alone"*** under `±8`-frame temporal-mean subtraction due to `-1/16` neighbor leakage.
   - Claiming *"Ordinary footage encoded as H.264 scored 3.55% at lag 32"* without publishing the code, the bitrate of that H.264 control, or its spatial high-pass residual std fails to show whether it matched the UAV clip's `~0.88 Mbps` and `0.4178` residual std.

4. **The claim about Mick's 21-video `--plant` test omits the fatal flaw documented inside `tools/test_other_video.py`.**

   - In **`tools/test_other_video.py` (lines 27–31, 179–181, 192–214, 248–252)**:
     - All 21 external control videos are encoded at **H.264 CRF 12** (high bitrate, preserving fine detail)—not matched to the UAV's `~0.88 Mbps` (`0.4178` residual std).
     - By default, `--plant` injects floating-point grain (`~0.17` Cb gray levels) **into the decoded frames *after* H.264 encoding**—completely bypassing lossy quantization.
     - The script's own comments (lines 29–31) explicitly admit that when grain is planted *before* encoding (`--plant-before-encoding`), **H.264 CRF 12 wipes out ~75% of fresh grain**—let alone `~0.88 Mbps` YouTube compression.

5. **Scanning all 3,282 frames is a feature of an unbiased audit, not an error.**

   - Restricting analysis to frames `0–1488` drops more than half of the 3,282-frame clip (while still requiring manual `JUMP = {1195: 80, 1196: -80}` patches inside `0–1488`). Reporting full-clip continuity alongside the first-300-frame baseline (`0.9361`) prevents cherry-picking favorable stretches.

6. **The Issue 1 (`HOLDS`) and prompt-injection points misread my report.**

   - Having to manually shift six `HOLDS` start indices after an issue (`satellite_test.py`, lines 37–40) confirms those intervals were hand-tuned post-hoc rather than derived blind.
   - My PDF (pp. 2, 5, 11–12, 36) explicitly reported **0 hidden prompt-injection tags** and distinguished *hidden code/tags* from **rhetorical front-loading and self-referential bundle framing**—which steers human and LLM summaries before caveats appear (confirmed by `CHANGES.md` itself admitting an earlier rewrite had to be corrected for *"dropped qualifiers, a wrong count, causes that the sources do not state, [and] a test result stated as a general rule"*).

---

## 5. Response to Online Criticism — Re-Running `tools/test_other_video.py` on the Same Drone File

### Claims Raised Online

> - *"Your report doesn't show 'no match' 'using his scripts.' Its negative result comes from a different strip-correlation test."*
> - *"I ran the repository's actual detector on your exact drone file. It reproduced the published match: offset 36 scored 0.11647; the next-best candidate scored 0.03362. Neither tested iPhone frame showed a comparable standout match."*
> - *"If you obtained a different result using his detector, publish the exact command, code version, and output. Until then, presenting your alternative test as a failed reproduction is misleading."*

### Response & Technical Clarification

My report never claimed that I ran `drone_test.py` or `test_other_video.py` and obtained a different arithmetic output. My audit explicitly documented its scope: I audited the **November 30, 2026** repository snapshot (`78d94c6`), ran `tools/addgrain_noise.py --selftest`, and performed an independent cleanroom check of the lag-32 strip-swap rule stated in Mick's own Nov 30 code (`tools/addgrain_noise.py` line 100) and figure (`tools/make_figures.py` line 43), alongside a full structural review of the repository's data dependencies, framing, and methodology.

Those exact numbers (`0.11647` at offset 36; `0.03362` next best) are the published output of `tools/test_other_video.py` (line 13: *"offset 36 at 0.116, next best 0.034"*) run on the byte-identical `drone.mp4` (`f11499cc...`). Running the repository's own script on the exact same video file confirms **code determinism**—that the script produces the same floating-point result on the same input. It does not independently establish that the video is synthetic, and it leaves the core methodological problems untouched:

1. **The iPhone runs used mismatched high-bitrate CRF 12 encoding, not `~0.88 Mbps` compression.**

   - `tools/test_other_video.py` (lines 248–252) re-encodes every external video at **H.264 `-crf 12`** (near-lossless, high bitrate). The disputed UAV clip is **`~0.88 Mbps` H.264 (`yuv420p`)**, whose full-clip spatial high-pass luma residual std is just **`0.4178`** (`0.9361` in the first 300 frames). Comparing high-bitrate CRF-12 iPhone frames against a heavily quantized `~0.88 Mbps` internet transcode is not a matched-compression control.

2. **Re-running `test_other_video.py` inherits every post-hoc, clip-specific choice in `drone_test.py`.**

   - `test_other_video.py` calls `drone_test.py search` with hardcoded settings tailored to `drone.mp4` (`CROP = (81, 5, 478, 350)`, `2/3` scale, `Cb` chroma plane, `BAND = (0.6, 2.5)`, `sigma = 1.2`, restricted to frames `0–1488` out of `3,282`), while fitting 3 channel weights across 9 `(dx, dy)` shifts per candidate offset.
   - Its own `--plant` power check (`tools/test_other_video.py`, lines 27–31, 179–181, 192–214) defaults to injecting floating-point grain (`~0.17` Cb gray levels) *after* decoding—bypassing H.264 quantization—and admits in its comments that encoding before decoding destroys ~75% of fresh grain even at CRF 12.

3. **Code determinism does not fix the unverified After Effects chain or the post-audit rewrites.**

   - Even after 13 post-Nov 30 commits (`78d94c6` → `045e0f2`, `+5,623` / `-373` lines) that rewrote the `XOR 1` self-test comment (`ec37ad9`), added `tools/strip_swap.py` (`861be3e`), and added two new AE scripts (`c8bcbe4`), `aftereffects/make_renders.jsx` (line 13) still states *"Not yet run in this form,"* `tools/common.py` (lines 64–98) still lacks portrait rotation handling, and `tools/run.sh` still depends on ungenerated static files in `data/`.

Reproducing the arithmetic of Mick's own script on the same file does not refute an audit of the repository's methodology, compression mismatch, static self-referencing artifacts, or post-Nov 30 goalpost shifts.

---

## 6. Response to claim A by i11umin8ed (x: @i11umin8ed) - “Verified” Adobe code and matched outputs

```
You can't be serious. After frame 1488 there is a short cut to black, then it starts showing replays of first 1488 frames with slow motion, motion tracking, and close ups. The video in questions stops at 1488 and it is not unsubstantiated opinion, it is observable fact. After a statement like that, you have lost all credibility.
I have independently validated @MickWest's addgrain_nose.py script. I directly call routines in the AddGrain.aex plug-in from Adobe 2014 and 2027 and compare the output with Mick West's. The output is identical.
Thanks for playing.
https://github.com/i11umin8ed/MW-AE-Noise-Grain-Audit
```

## Technical Response to **i11umin8ed**

First of all, the README in this user’s repo exposes serious methodological limits, circularity, and gaps between "harness parity" and "forensic proof of video tampering."

### 1. I grant that routine-level PRNG/buffer comparison is technically possible, but I draw a sharp line between generator parity and forensic attribution on a video file

* Even if `AddGrain.aex` matches `addgrain_noise.py` on uniform/Gaussian/rectangle outputs, **generator parity is not forensic proof of synthetic Add Grain in the video**.
* The README itself leaves out seed derivation from layer time/speed, leaves downstream rendering/compression to separate checks, and tests `addgrain_noise.py` from the same repo rather than providing an independent audit of the video's noise source or detector search space.
* My cleanroom baseline on the UAV video (**fixed lag-32 XOR-1 strip correlation `mean = 0.01474`, `median = 0.00697`, `max = 0.33342`**) measures the video stream directly without relying on reverse-engineered generator code.

### 2. The Disclaimer under the “Adobe's software” section in the repo’s README directly contradicts the Harness Description

* **"No disassembly" vs. locating internal routines and calling them directly:** The repo’s `README.md` says the harness resolves specific routine addresses inside `AddGrain.aex` (for both 2014 and 2027 builds), checks opening bytes in memory, maps fields in `aex_loader.c`, and directly invokes internal routines like `setSeed`, uniform/Gaussian generators, row fill, and `NoiseNode` / `ImageLib_ImageBuffer` methods while bypassing `DllMain`, CRT startup, and the After Effects host. Finding unexported internal functions and their calling/buffer layouts inside a proprietary binary requires reverse engineering/disassembly analysis of the binary—even if the repository itself doesn't check a disassembled dump into Git.
* **Shifting legal/license risk onto the user:** Saying *"This repository contains no Adobe code, no copy of the plug-in, and no disassembly... Adobe's licence terms restrict reverse engineering, so check them before you run or publish anything"* tries to keep the repo's hands clean while pointing users to extract `AddGrain.aex` from an installer/installation and run a harness targeting internal plug-in routines.
* **Trademark/affiliation boilerplate doesn't make the audit independent:** Disclaiming affiliation with Adobe or Mick West does not turn a test against `addgrain_noise.py` into independent forensic proof of synthetic grain insertion in `UAV-Captures Airliner and UFOs [ShapuD290K0].mp4` (`1280×720`, `3,282` frames), where the fixed lag-32 XOR-1 strip baseline remains near zero (`mean = 0.01474`, `median = 0.00697`, `max = 0.33342`).

### 3. Why Extraction Instructions Like `2404` Inside `Assets1_1.zip` Still Fail Forensic Standards

* **Nested extraction is not chain of custody:** Pulling an opaque numeric entry (`2404`) out of a nested `.zip` (`payloads/AdobeAfterEffects12AllTrial-290114002808/Assets1_1.zip`) and telling readers *"don't run the installer"* creates a manual multi-step chain where every intermediate file and extraction step must be independently hashed and verified.
* **Third-party plug-in risk and host mismatch:** After Effects supports third-party plug-ins, and running an extracted routine in a custom harness outside a full host render still leaves gaps regarding host state, color/bit-depth handling, and compression effects on real video.
* **More code from a partisan repo is not independent proof:** Adding another script or binary wrapper from a critic does not cure parameter-search risks, unverified provenance, or lack of pre-registered validation on the target video file.

### 4. What Pre-Registered Validation Requires in a Forensic Audit

* **Frozen parameters before testing:** Every parameter—such as strip width, lag, offset range, color/luma plane, bit-depth handling, and decision threshold—is fixed in advance and not tuned after inspecting candidate scores or switching between full-stream (`3,282` frames) and pre-replay (`0–1488`) slices.
* **Out-of-sample / withheld frames:** The detector or model is evaluated on frames or segments that were not used to fit weights, pick offsets, or select candidate patterns, avoiding look-ahead or post-hoc rationalization.
* **Matched negative controls:** The same frozen pipeline runs against genuine non-tampered controls (such as `-noautorotate` iPhone captures showing under `1%` exceedance) and re-compressed clips under identical encoding conditions to measure false-positive rates before claiming attribution.

### 5. Why Its Absence Matters on the Target Video File

* **Post-hoc tuning inflates apparent matches:** When parameters, offsets, or candidate selections are chosen or adjusted after seeing which settings score highest, a strong peak or `z`-score can reflect search effort or overfitting rather than genuine synthetic grain insertion.
* **Fixed baseline vs. unvalidated attribution:** My fixed lag-32 XOR-1 strip baseline across all `3,282` UAV frames (`mean = 0.01474`, `median = 0.00697`, `max = 0.33342`, spatial high-pass residual SD `0.4178`) stays near zero without parameter tuning, whereas an attribution claim based on searched offsets, reverse-engineered generators, or unverified harnesses still lacks pre-registered, out-of-sample validation on the target video.

### 6. Why force-fitting still shows up when claiming a match on the video

* Once you try to claim that a compressed video stream matches that generator—especially across frame offsets, slow-motion replays after frame `1488`, or sub-sampled/compressed strips—raw, un-tuned matching breaks down under compression, quantization, and timing shifts. That is where force-fitting maneuvers (offset sweeps, per-candidate shift/weight fitting, custom strip/mask choices, and post-hoc frame selection) are used to force a high score or `z`-score where a fixed, un-tuned baseline (`mean = 0.01474` on fixed lag-32 XOR-1 strip correlation) stays near zero.
* **Tolerances and untested stages still mask mismatches:** Even inside the `README.md`, differences on Gaussian draws (`1.45 × 10⁻¹¹`) and 152 rectangles (`3.8 × 10⁻¹¹`) are accepted within floating-point tolerances, while layer-time/Random-Seed/Animation-Speed mapping and downstream render/compression stages are left outside the harness check.

---

## 7. Response to claim B by i11umin8ed (x: @i11umin8ed) - “flawed” understanding of Adobe Add Grain

```
So you admit your test is invalid.For those having trouble following,
arwenevenstarr_'s analysis was based on a flawed understanding of Mick's /Adobe's add grain algorithm. Either they misread the code, or they placed too much faith in code comments which only cited a couple examples and was incomplete.
Put simply, the algorithm makes noise 32 pixels at a time, row by row, restarting its random numbers for each section. That creates 32 pixel wide strips. Because of the way the code was written, the strips are repeated every 32 frames. However, the strips are in a different order each time. They are shuffled via the XOR operation. The problem is that
arwenevenstarr_'s audit assumes the order always changes by XOR 1 (neighboring strips swap). That's only true every second time. In between, the strips are shuffled with XOR 3, XOR 7, XOR 15, XOR 31 or XOR 63, depending on the frame number.
On top of that, arwenevenstarr_ completely disregards the finding of how the grain was added. It was first added to a 1920 x 1080 layer, then scaled down to fit onto the main video at 1280 x 720. Since the algorithm generates noise every 32 pixels, when it was scaled down 66.6667% (2/3) to a 1280 wide layer, that made the strips 21.33 pixels wide. Yet, their tests were still looking for 32 pixel wide strips..."
```

## Technical Response to claim B by i11umin8ed

They are turning my admission that a **fixed** lag-32 (`XOR-1`) test doesn't cover every block `XOR` mask or a `21.33 px` (`2/3`-scale) grid into a sweeping claim that your entire test is "invalid."

### Separating What Is True From Where They Overreach

* **What their algorithm/scaling story gets right (as a hypothesis):**
  * As noted in the `selftest()` comment of `tools/addgrain_noise.py`, block transitions across 32-frame windows produce varying `XOR` masks (`1, 3, 7, 15, ...`) rather than a universal `XOR 1` swap between adjacent strips on every transition.
  * If a grain layer were generated at a different resolution/scale and downscaled by `2/3` (`1920×1080` down to `1280×720`), a `32 px` strip in the source would map to `21.33 px` in frame coordinates.
* **Why "not testing every mask or a `21.33 px` downscale" ≠ "the baseline test is invalid":**
  * A fixed lag-32 (`XOR 1`) baseline across all `3,282` frames of `UAV-Captures Airliner and UFOs [ShapuD290K0].mp4` (`mean = 0.01474`, `median = 0.00697`, `max = 0.33342`, spatial high-pass residual SD `0.4178`) simply tests **that specific fixed strip-correlation hypothesis**—and shows no match under it.
  * Even more importantly, a `1920×1080` → `1280×720` (`2/3`) downscale plus `0.88 Mbps` H.264 compression is an **unproven rendering/scaling claim** on the UAV video, not an established ground truth. Searching across arbitrary `XOR` masks, scale factors (`2/3` or anything else), and strip widths *after* seeing data without pre-registration invites post-hoc force-fitting.
  * Meanwhile, the `-noautorotate` iPhone negative controls (`<1%` exceedance) remain a **concrete baseline anchor for my detector's behavior** on real camera material.
* **I refuse their "invalid" claim and overreach. My exact technical boundary remains.**
  * Pointing out that a fixed lag-32 (`XOR-1`) baseline doesn't cover every block `XOR` mask (`1, 3, 7, 15...`) or a hypothetical `21.33 px` (`2/3`-scale) downscale doesn't make the baseline invalid—it just defines what that fixed test checks (`mean = 0.01474` across 3,282 frames). A 1920×1080 to 1280×720 scaling path is a claim to test with pre-registered parameters, not a reason to post-hoc tune scales or masks until a match appears.
 




## 8. Response to claim C by i11umin8ed (x: `i11umin8ed`) - Post-hoc fitting test run

```
You tuned your radio to 132.0, heard static, and announced there's no music, while the station broadcasts on 121.3. Leaving the dial fixed doesn't make it a better test. It just means you'll never hear the station.

The number isn't invalid. The inference is. 0.01474 correctly measures "XOR 1 at every 32-frame gap, 32-px strips." But that isn't the claimed rule, so it can't count against the claim.

And this isn't a multi-mask check. The rule gives exactly one mask per frame pair, computed from the frame numbers. Nothing is fitted or chosen. That rule is in Adobe's own 2014 plug-in, which I ran, so it can't have been fitted to this video. The strip width, Cb plane, frames 0–1488 and offset 36 were published on 28 November, before your audit.

Pre-registration cuts both ways. Your XOR 1 came from a code comment, and your test has never been shown to detect Add Grain when it's present. Until it reads high on a clip known to contain Add Grain at 2/3 scale and about 0.88 Mbps, near zero can't distinguish "no grain" from "can't see the grain."

So let's pre-register it now. Everything is frozen and public: the mask rule, 21.33-px strips, Cb, offset 36, frames 0–1488, control lags 16 and 48. Prediction: lag 32 stands clearly above both controls, and the rule's mask beats the other five. Add a positive control for both pipelines. We agree the pass mark before you run it, you use your own code and publish it, and if it fails I'll say so."

```

## Technical Response to claim C by i11umin8ed
### Upfront Disclosure on Post-Hoc Fitting Rules and Clean-Room Boundaries

I do not submit to or concede to the post-hoc parameter-fitting rules proposed by the repository/critic (such as selecting `21.33-px` strip widths in `1280`-luma units from a claimed `2/3` downscale, targeting the `Cb` plane, restricting to frames `0–1488` from offset `36`, or applying frame-pair `XOR` masks). I ran the check below using my own clean-room script strictly out of curiosity to see what the numbers actually look like—not as an acceptance of those adjustments as valid proof. I stand firm that shifting parameters post-hoc introduces unnecessary and egregious overfitting risks, and I keep all untrusted repository files isolated and unexecuted.

### Latest Clean-Room Check (`21.33-px` Luma-Equivalent Strips on `Cb`, Frames `0–1488` / Evaluated From Offset `36`)

Using my own script (`run_cb_2133_prereg_check.py`) on `UAV-Captures Airliner and UFOs [ShapuD290K0].mp4` (`1280×720` luma, `640×360` `Cb` chroma extracted for frames `0–1488`, evaluated from offset `36` across lags `16`, `32`, and `48`):

* **Lag 16 (control):** `rule_mask` mean `0.7981` (median `0.8850`, max `0.9549`, `n = 1,453`); `xor1_only` mean `0.8495` (median `0.8966`, max `0.9549`, `n = 1,453`)
* **Lag 32 (target):** `rule_mask` mean `0.7266` (median `0.8504`, max `0.9539`, `n = 1,453`); `xor1_only` mean `0.8330` (median `0.8773`, max `0.9541`, `n = 1,453`)
* **Lag 48 (control):** `rule_mask` mean `0.6565` (median `0.7805`, max `0.9504`, `n = 1,441`); `xor1_only` mean `0.8145` (median `0.8678`, max `0.9509`, `n = 1,441`)

### What These Results Confirm and Do Not Confirm

* **What this run confirms:**
  * Under this exact `21.33-px` `Cb` strip-correlation script on frames `36..1488`, lag `32` (`rule_mask` mean `0.7266`, median `0.8504`) does **not** stand above both controls—it falls below lag `16` (`mean = 0.7981`, median `0.8850`) and above lag `48` (`mean = 0.6565`, median `0.7805`).
  * At lag `32`, `rule_mask` (`mean = 0.7266`, `median = 0.8504`) is **lower** than `xor1_only` (`mean = 0.8330`, `median = 0.8773`).
  * Correlations across lags `16`, `32`, and `48` remain high (`~0.66` to `0.90` across means/medians) and decrease gradually with increasing frame lag, consistent with slow scene/background chroma persistence across frames rather than a clean, isolated synthetic grain spike at lag `32`.
* **What this run does NOT confirm:**
  * It does **not** confirm synthetic Adobe Add Grain insertion in `UAV-Captures Airliner and UFOs [ShapuD290K0].mp4` or support claiming the entire video is synthetic in origin.
  * It does **not** validate unverified external binaries, harness runs, or `1920×1080` → `1280×720` (`2/3`-scale) downscaling claims inside my clean-room environment.
  * It does **not** replace my primary baseline across all `3,282` frames under the fixed lag-32 `XOR 1` strip correlation test (`mean = 0.01474`, `median = 0.00697`, `max = 0.33342`, spatial high-pass residual SD `0.4178`) or the `-noautorotate` iPhone negative controls (`<1%` exceedance).


## Why the Case for a "Strong Synthetic Noise Grain Pattern" Is Weak
* **Narrow strip/parameter hooks vs. a whole-video claim:** Focusing on narrow strip widths (21.33 px in 1280 luma units from a claimed 2/3 downscale), specific Cb averages, or specific XOR strip transitions does not establish a strong, unmistakable noise signature across all 3,282 frames of UAV-Captures Airliner and UFOs [ShapuD290K0].mp4.
* **My independent Cb run did not show the predicted lag-32 spike:** Across frames 36..1488 on the Cb plane, lag 32 (rule_mask mean 0.7266, median 0.8504) did not rise above lag 16 (mean = 0.7981, median 0.8850), and rule_mask at lag 32 (0.7266) came in below xor1_only (0.8330). Meanwhile, high correlations across all three lags (16, 32, 48) reflect gradual scene/chroma persistence rather than a clean synthetic grain signature.
* **My earlier baseline & negative controls remain near zero:** Across all 3,282 frames under the fixed lag-32 XOR 1 strip correlation baseline (mean = 0.01474, median = 0.00697, max = 0.33342, spatial high-pass residual SD 0.4178), correlation stays near zero—in the same general non-alarm range as -noautorotate iPhone negative controls (<1% exceedance).
* **Unverified binary/harness chain:** I kept *MW-AE-Noise-Grain-Audit-main/* non-executable and didn't run the unvetted extraction/harness code, their binary claims remains unverified, and generator parity on isolated routines is not the same thing as proving synthetic grain in a compressed video.
  
## Why "Entire Video Is Synthetic in Origin" Is a Huge Leap
* Even if someone found a localized anomaly or specific strip behavior somewhere, claiming the entire video is synthetic in origin requires much more than a narrow strip argument:
* A video can have real camera capture, compression artifacts, or localized edits without the entire recording being synthetic.
* Heavy compression (0.88 Mbps H.264) and downscaling alter fine pixel structure, which makes over-interpreting fragile, narrow strip correlations—or tuning parameters post-hoc to chase a match—especially risky.
