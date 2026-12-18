# Methodological Audit & Technical Rebuttal: Why Unscientific Forensics Can Label Any Video "Synthetic"

**Any targeted video—real or synthetic—is vulnerable to being labeled "fabricated" under the methods in `METHODS.md` from Mick West's `Noise_Generator` repo, not because the video is actually synthetic, but because the testing framework is fundamentally unscientific.** When a pipeline relies on retroactive data edits, massive search freedom, uncalibrated filters, and circular self-checks, whoever controls the pipeline effectively controls the verdict. They can steer a video to look real or synthetic simply by adjusting which frames are excluded, which priors are imported, and how many free parameters are fitted.

**This methodology would not pass a basic peer review, and here is why:**

* **No Model-Free Baseline First:** It never proves that the raw, decoded video pixels contain a repeating temporal or spatial pattern (via lag autocorrelation or 2D FFT) before launching a complex, multi-stage fitting pipeline.

* **No External Negative Controls:** It never tests whether this exact preprocessing, filter-fitting, and 2,048-offset/key search produces false-positive spikes on unrelated, authentic H.264/YouTube-re-encoded videos or using a different deterministic PRNG.

* **Stacked Degrees of Freedom & Over-Parameterized Filters:** It replaces unread plugin code with least-squares linear filters containing 3 to 243 free parameters per output channel (up to 441 total in Step 1; 75 on the drone scan) and maximizes over thousands of offsets, scales, and pixel shifts—even granting a best-of-5 ($\pm 2\text{ px}$) shift *during hold-out testing*.

* **Retroactive Data Patching & Selective Exclusion:** Six of nine satellite hold ranges were rewritten after initial inspection (`2026-11-29`) because they contained pans. The satellite model collapses after picture `203` (`4 of 41` strips pass on pictures `229–325`).  
* **Circular Validation (`EXPECTED.md`):** Asking others to confirm that scripts match hardcoded numbers in an `EXPECTED.md` file is software regression testing, not independent scientific verification.

* **Inflated, Non-Independent Counts:** The `206` scanned drone frames represent only `31` distinct noise pictures, and strips in the same satellite picture share a noise phase. Headline counts like `"24 of 24"` cannot be read as independent statistical odds.

* **Broken Provenance & Source Ambiguity:** The drone test relies on a 2016 YouTube re-encode (skipping the August 2014 Vimeo upload), and Weak Point 7 admits the method cannot distinguish After Effects from a pre-rendered grain plate placed over real footage.

* **Unreproducible Supporting Claims:** Weak Point 9 explicitly concedes that several cited supporting checks (the H.264 block test, the unrelated converted video control, pictures `162–203` pixel tests, and the joint seed search) cannot be reproduced from the repository.

## 1\. Executive Summary & What Happens to a Targeted Video

When a video is run through this pipeline, the core problem is **inversion of the burden of proof**. Instead of asking *"Does this video physically contain a repeating pattern under clean, unbiased conditions?"*, the pipeline assumes the target generator is present, strips the video down to vulnerable residuals, optimizes thousands of combinations, and treats the gap between its best fit and weak internal controls as proof.

### How a Targeted Video Gets Steered to a Verdict

1. **Compression and Filtering Strip the Video to Vulnerable Residuals:**

   * Real sensor noise (e.g., PRNU) is heavily degraded or erased by H.264 quantization and in-loop deblocking, especially on multi-generation re-encodes like the 2016 YouTube drone copy.

   * Codec residuals naturally contain periodic structures (e.g., macroblock and P-frame residual patterns).

   * Subtracting a 1,489-frame mean (drone) or temporal median (satellite) and applying tight Gaussian band-pass filters (`0.6–2.5 px` Cb on drone; `1–6 px` luma on satellite) leaks scene edges, camera pans, and overlay boundaries into the "measured noise" channel.

2. **High-Freedom Searches Guarantee a "Winner" Without Empirical Calibration:**

   * Scanning `2,048` frame offsets $\times$ `3` least-squares channel weights $\times$ `9` single-pixel shifts (drone), or `2,048` keys $\times$ `2` vertical scales (`2.05` or `2.49`) $\times$ every vertical offset (satellite, landing on offset `2074`), forces a single peak to stand out even on unrelated data.

   * Without running the *exact same pipeline* on a corpus of unrelated, authentic compressed videos, the true false-positive ceiling is completely unknown.

3. **Inconvenient Evidence Is Quarantined Instead of Falsifying the Claim:**

   * On a strict scientific test, unexplained 160-pixel single-frame teleports (drone frames `1195–1196`) or a model collapse across the second half of a video (satellite pictures `229–325`) would trigger falsification. Here, they are simply excluded or labeled "measured but not explained."  
4. **Outcome by Target Video Type:**

| Target Video Type | Likely Pipeline Output | Where the Method Misleads |
| :---- | :---- | :---- |
| **Unrelated authentic compressed video** | Always selects a winning offset/key from the `2,048`\-way grid; weak peaks appear as filter degrees of freedom and pixel shifts absorb codec blur. | No full-pipeline negative control on unrelated H.264 footage leaves the false-positive floor unmeasured; weak margins (such as $\text{NCC} = 0.123$ vs. $0.031$) cannot be calibrated against chance. |
| **Authentic video with post-hoc grain plate or re-encode overlay** | Produces a real, reproducible correlation against the generator's PRNG and XOR schedule—passing search and hold-out stages across clean holds. | Treats a match to an overlaid noise layer as proof that the entire scene is fabricated, ignoring Weak Point 7 and skipping the earliest un-re-encoded upload. |
| **Genuinely fabricated video using the modeled plugin** | Scores strongly inside matching holds and breaks abruptly whenever camera transforms, pans, scaling, or compression change. | Retroactive hold edits, selective exclusions, non-independent counts, and surrogate filters make even a true positive impossible to audit rigorously or distinguish from a grain plate. |

## 2\. Step-by-Step Summary of Methodological Flaws

| Stage / Component | What the Method Does | Core Logical / Technical Flaw | Impact on Validity |
| :---- | :---- | :---- | :---- |
| **Step 1: AE Generator Verification** | Test A compares AE Seed 7 vs. Seed 0 (no generator). Test B fits a $7\times 7\times 3$ (147-parameter per channel; 441 total) filter on Frame 0\. Test C (Speed 0.25) is excluded from PASS. | Over-parameterized surrogate filter replaces unread plugin code; trivial next-frame control; selective PASS criteria. | Proves a 441-parameter filter can mimic Frame 0 on clean renders, not that the full plugin pipeline is understood. |
| **Step 3: Drone Video Search & Scan** | Crops Cb channel, applies Gaussian $0.6\text{–}2.5\text{ px}$ band-pass, subtracts 1,489-frame mean, zeros overlay, fits 3-channel least squares \+ best of 9 shifts across 2,048 offsets. Scan fits 75-parameter filter on frames 994 & 1026\. | Heavy preprocessing \+ multi-parameter fitting yields a very weak absolute match ($\text{NCC} = 0.123$; ${r}^{2}\approx 0.015$). Scan only tests against 5 wrong offsets. Uses a 2016 YouTube re-encode. | High risk of fitting compression/overlay residuals; weak absolute signal; broken provenance. |
| **Step 4: Satellite Video Search & Hold-Out** | Imports 4 unverified priors (`x + 21`, `39.8 px`, block start 31, airliner track CSV). Searches 2,048 keys $\times$ 2 vertical scales $\times$ all vertical offsets on 9 pictures of Block 0\. Tunes ${H}_{0}=0$ on 5 more strips. Grants best-of-5 vertical shift ($\pm 2\text{ px}$) in hold-out. | Massive stacked search freedom; retroactive patching of 6 hold ranges; model fails after picture 203 (`4 of 41` strips pass on pictures `229–325`); right eye untested. | Severe overfitting risk; model breaks down over half the video without explanation. |
| **Validation & Reproducibility** | Compares outputs against `EXPECTED.md`. Cites external/earlier checks (H.264 block test, unrelated video control, pictures 162–203) not present in the repo. | Circular validation ("independent" runs just check if code reproduces author's hardcoded numbers). Key supporting controls are non-reproducible (Weak Point 9). | Cannot be independently verified or falsified from the provided methodology. |

## 3\. Detailed Breakdown of Flawed Work

### A. The `EXPECTED.md` Fallacy: Why Checking Expected Outputs Is Not Independent Verification

A test is only **independent** if an outside researcher can derive the hypothesis, run the test on raw data without knowing the target answer, and arrive at the same conclusion using unbiased, pre-registered criteria.

* When a methodology ships with an `EXPECTED.md` file and instructs reviewers to verify that the scripts hit those exact numbers, it is performing **software regression testing**, not **scientific validation**.

* Regression testing only proves that the code deterministically reproduces the author's own numbers. It says nothing about whether the underlying mathematical assumptions, hardcoded priors (`satellite_airliner_track.csv`, `x + 21`, `39.8 px`), or fitted filters are scientifically valid.

### B. Stacking Degrees of Freedom ("Garden of Forking Paths")

In both the drone and satellite tests, the methodology stacks multiple layers of optimization:

1. **Preprocessing choices:** Specific color planes (Cb for drone, luma for satellite), specific Gaussian band-pass radii ($0.6\text{–}2.5\text{ px}$ vs. $1\text{–}6\text{ px}$), and custom temporal mean/median subtractions.

2. **Spatial/Temporal Search Grids:** 2,048 offsets/keys, 9-pixel shifts (drone), 2 vertical scales $\times$ all vertical offsets (satellite), plus a best-of-5 ($\pm 2\text{ px}$) shift *during hold-out testing*.

3. **Linear Filter Fitting:** 75-parameter filters on the drone video and 147-parameter-per-channel filters on the AE render.

The author argues that because wrong offsets/keys receive the "same freedom," the gap between the best score and the rest is proof. This is a classic statistical fallacy: **internal controls do not protect against systematic bias in the preprocessing or imported priors.** If the preprocessing or geometry (e.g., aligning to a tracked object or subtracting a 1,489-frame mean) introduces a structured artifact or leaks scene/compression periodicity, the "best" candidate will artificially separate from random noise keys without proving synthetic grain.

### C. Quiet Concessions That Undermine the Thesis

The "Weak Points" section quietly admits flaws that would normally invalidate a forensic claim:

* **Non-Unique Geometry (Weak Point 2):** Adding $2,048$ to both the $x$\-coordinate and the frame index produces identical tile seeds, and the layer size outside the frame is unobservable.

* **Source Route Ambiguity (Weak Point 7):** The method cannot distinguish After Effects from a pre-rendered grain plate or another program.

* **Broken Provenance (Weak Point 8):** The drone test relies on a 2016 YouTube re-encode rather than the original 2014 upload, and never tests the August 2014 Vimeo encode.

* **Coverage Collapse:** Over half of the drone video (frames `1489–3281`) is excluded, and the satellite model collapses after picture `203`.

## 4\. Not Apples-to-Apples: Python Surrogates vs. C++ After Effects vs. Compressed 2014 Video

No—it is not an apples-to-apples comparison. Writing a noise model in Python is not invalid on its own; what breaks equivalence is testing a **partial Python surrogate fitted on clean renders** against **lossy, derivative web video**, without reproducing the full compiled After Effects C++ pipeline or running matched negative controls on authentic compressed footage.

### A. Python Reconstruction vs. Compiled C++ After Effects

In principle, a Python script *can* reproduce a deterministic C++ pseudorandom number generator (`ran2` and XOR seeding) accurately—provided integer widths, signed/unsigned overflow behavior, floating-point precision (`float32` vs. `float64`), rounding, and clamping match the host binary. That is not what happens here:

* **Only part of the C++ plug-in was ported:** Only the random-number seeding, `ran2`, and Gaussian draw were read from the plug-in; the blur, color, and blending stages were never read or reimplemented.  
* **Fitted linear surrogates stand in for unread C++ logic:** Instead of porting the actual rendering pipeline, the script fits least-squares linear filters—`7×7×3 = 147` weights per output channel (`441` total) on Frame 0 in Step 1, `5×5×3 = 75` weights on drone frames `994` and `1026`, and `3` to `243` values per channel as acknowledged in Weak Point 1\. A linear FIR filter fitted on one frame cannot reliably represent non-linear C++ operations such as blending modes, saturation clipping, gamma/color-space conversions, or 8/16/32-bit integer rounding.  
* **Cross-checks validate the wrong target:** Checking a Python port against a C wrapper built from the *same* extracted math only verifies that two reconstructions agree with each other—not that either one matches the compiled Adobe After Effects plug-in end to end.

### B. Clean Local Renders vs. Compressed 2014 Online Video

Even if the Python port matched After Effects' raw output, comparing a clean local render directly to a multi-generation web video compares two very different signal domains:

| Dimension | After Effects C++ Plug-In (Native) | Python Pipeline (Step 1 Validation) | Online 2014 Clips (Steps 3–4 Tested) |
| :---- | :---- | :---- | :---- |
| **Signal & stages** | Full compiled PRNG \+ native blur, color, blending, and host bit-depth math | Raw PRNG (`tools/addgrain_noise.py`) \+ least-squares linear filter fitted on Frame 0 (`addgrain_default_filter.json`) | Compressed video pixels after chroma subsampling, block transforms, quantization, and deblocking |
| **File & encoding** | Uncompressed or clean local render directly from After Effects | Clean local AE render (`NCC >= 0.90` gate); does not test compressed H.264 | 2016 YouTube re-encode (drone; original 2014 upload & Vimeo untouched) and 2D/left-eye copies (satellite) |
| **Channel & preprocessing** | Full RGB pipeline at render resolution | 3-channel RGB window fit on Frame 0; next-frame control only | Drone: `Cb` plane (`640×360`), `0.6–2.5 px` Gaussian band-pass, `1,489`\-frame mean subtraction; Satellite: `1–6 px` luma band-pass (doubled across on 2D), per-hold median subtraction |
| **Failure / mismatch handling** | Deterministic error if code differs | Animation Speed `0.25` (Test C) excluded from PASS gate | Unexplained `160 px` jumps, post-picture-`203` breakdown, and unreproducible H.264/unrelated-video controls |

Lossy H.264 compression typically smears and drops fine high-frequency grain unevenly via 4:2:0 chroma subsampling, quantization, and in-loop deblocking while adding structured codec residuals. Evaluating clean or high-bitrate renders (such as `CRF-12` controls) against low-bitrate, re-encoded clips—while fitting surrogate filters directly to the target frames or reusing a clean-render filter—creates an asymmetric test rather than an apples-to-apples comparison.

### C. Re-Encodes, Derived Copies, and Chain of Custody

`METHODS.md` explicitly attributes the drone clip's re-encoding to a **2016 YouTube re-encode** (not the original 2014 stream) and notes that the August 2014 Vimeo encode was not tested; for the satellite clip, it uses `videos/satellite_2d.mp4` ("the closest copy of the upload that is available") alongside the stereo copy's squeezed left eye. The file itself does not document manual multi-pass re-encoding of the 2014 uploads.

Still, whenever custom transcodes, format conversions, or derived copies are produced and tested in place of the earliest primary upload, each extra lossy pass compounds generation loss, alters frame timing and pixel alignment, and breaks forensic chain of custody. Proper testing requires locking onto the earliest, least-altered available copy, documenting exact hashes and transcoding lineage, and running the *entire* pipeline unchanged—including any negative controls—on a bank of unrelated authentic compressed videos rather than leaving supporting checks unreproducible (Weak Point 9).

### D. Poor Hygiene vs. Deception

* **What the evidence establishes—poor forensic and validation hygiene:** Substituting fitted linear filters for unread C++ code, mixing clean-render validation with compressed web streams, testing a 2016 re-encode instead of the earliest available upload, omitting identical-pipeline negative controls on unrelated compressed video, counting correlated strips/frames as headline totals, and leaving cited checks unreproducible all violate basic experimental and peer-review standards.  
* **What documentation alone cannot establish—deception:** Method files cannot prove personal intent. Gaps like these can stem from reverse-engineering shortcuts, software-engineering habits, or confirmation bias rather than deliberate fabrication. Where it crosses into **misleading presentation** is framing headline margins from an asymmetric, self-fitted pipeline as conclusive proof of synthetic After Effects origin—while tucking the partial port, 2016 re-encode, grain-plate ambiguity (Weak Point 7), and unreproducible controls into a caveated section at the end.

## 5\. Technical Rebuttals: How a Rigorous Forensic Test Must Be Conducted

If a researcher genuinely wants to prove that a video contains a 32-frame repeating synthetic noise loop with fixed spatial strip widths, the scientific method requires a **bottom-up, model-free approach** before any generator is ever introduced:

1. **Direct Temporal Autocorrelation (Model-Free):**

   * Decode the raw video frames and compute the lag\-$\tau$ temporal autocorrelation $R(\tau )$ across $\tau \in [1,128]$ on stationary or motion-compensated patches.

   * If a 32-frame noise loop exists in the pixels, there must be a statistically significant, model-free peak at $\tau = 32, 64, 96, \dots$ relative to $\tau =31,33$.

   * If compression (H.264/VP9) destroys this direct peak, the researcher must mathematically model and demonstrate *exact* bitrate/quantization conditions under which a 32-frame loop is invisible to lag-32 autocorrelation yet magically recoverable at $\text{NCC} = 0.123$ via a 75-parameter filter.

2. **2D Spatial FFT & Strip Periodicity Detection (Model-Free):**

   * Before assuming strip widths of $21.33\text{ px}$ or $39.8\text{ px}$, compute the 2D Fast Fourier Transform (FFT) of the high-pass residual frames.

   * A genuine periodic strip boundary or tile-seeding structure will produce distinct harmonic spikes at spatial frequencies $f_x = 1 / 21.33\text{ px}^{-1}$ (drone) or $f_x = 1 / 39.8\text{ px}^{-1}$ (satellite), clearly separated from standard H.264 $8\times 8$ and $16\times 16$ macroblock harmonics ($f = 1/8, 1/16\text{ px}^{-1}$).

3. **True External Negative Controls (False-Positive Rate Calibration):**

   * Run the *exact* same pipeline (band-pass, mean/median subtraction, 75-parameter filter fitting, 2,048-key search, best-of-9 shifts) on **100 unrelated, authentic H.264/YouTube videos** with similar motion and compression profiles.

   * Run the pipeline using **unrelated deterministic PRNGs** (e.g., Mersenne Twister, Xorshift) to establish the true empirical null distribution of maximum NCC scores.

4. **Strict Separation of Training and Blind Hold-Out Data:**

   * All parameters (strip width, offsets, ${H}_{0}$, filter weights, hold ranges) must be locked *before* touching the hold-out data.

   * No retroactive patching of hold ranges, no best-of-5 vertical shifts during hold-out testing, and full reporting of failure regions (e.g., pictures `204–410`) rather than truncating the dataset where the model breaks down.

## 6\. PSA: How This Structure Fools AI Models and "Independent" Reviewers

A growing disinformation tactic online is **"AI Laundering"**: taking a convoluted, self-referential technical document, feeding it to an AI model (like ChatGPT, Claude, or Gemini), and then sharing the AI's summary as "independent verification" that the proof is airtight.

Here is **why** and **how** documents like `METHODS.md` from Mick West's `Noise_Generator` repo successfully fool standard AI prompts and casual reviewers:

1. **Mimicking the Aesthetics of Rigor ("Scientific Theater"):** LLMs are trained to recognize patterns of credible scientific writing: clear definitions of terms, numbered steps, markdown tables, explicit mentions of "controls," and a "Weak Points" section. When an AI sees phrases like *"held fixed," "2,047 wrong offsets are the controls,"* and *"Weak Points,"* its pattern-matching heuristics classify the document as high-rigor and credible, lowering its skepticism.

2. **Rhetorical Inoculation via the "Weak Points" Section:** By listing its own fatal flaws (non-independent trials, fitted filters, broken provenance, non-reproducibility) inside a calm, matter-of-fact "Weak Points" section, the author disarms both human and AI critics. When an AI is asked to "review this method," it sees that the author *already acknowledged* these issues and often concludes: *"The methodology is transparent and rigorously accounts for its own limitations."* In reality, **admitting a fatal methodological flaw does not fix it.**

3. **Confusing Internal Consistency with External Truth:** If a user feeds this document (or its accompanying scripts and `EXPECTED.md`) to an AI and asks, *"Does this check out?"*, the AI will verify that the math inside the document is internally consistent (e.g., $32\times 2/3=21.33$, or $(32-3)\oplus 0=29$). Because the internal arithmetic works, the AI reports that the analysis is "sound"—completely missing that the entire pipeline is built on unverified priors, circular validation, and missing external controls.

4. **How to Protect Against AI-Laundered Disinformation:**

   * **Never ask an AI to "summarize" or "verify" a single document in isolation.** Always prompt it to act as an adversarial peer reviewer: *"Audit this for circular reasoning, degrees-of-freedom inflation, missing external negative controls, and model-free alternatives."*

   * **Demand model-free evidence first.** If someone claims a video has a repeating loop or grid, ask for the raw autocorrelation or FFT plot before looking at any complex fitted model.

   * **Reject "Expected File" verification.** Re-running someone's code to match their `EXPECTED.md` is not independent verification; it is just running their calculator.