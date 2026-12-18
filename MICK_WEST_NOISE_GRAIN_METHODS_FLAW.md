# Audit of "Step 1: The Generator Against After Effects"

> **Note on "Independently Verified" AI Claims:** Asking users to run an AI against this prompt and treating a `"PASS"` response as *"independently verified"* is a textbook rubber-stamp fallacy. The LLM is not executing After Effects, inspecting the plugin binary, auditing how `EXPECTED.md` was generated, or running negative controls on synthetic noise—it is merely reading the author's self-defined test rules and confirming that the provided numbers clear the author's own thresholds. A model confirming that a pre-packaged, black-box checklist meets its own criteria is **not** independent verification; it is automated tautology.

## 1. Test A Does Not Validate the Generator at All
- **Circular / irrelevant premise:** Test A explicitly admits it *"needs no generator."* Comparing a Seed 7 render to a Seed 0 render only tests whether two After Effects renders share an XOR-like permutation across 16 frames. Even if that holds, it does not prove that `tools/addgrain_noise.py` accurately reconstructs Add Grain's internal PRNG.
- **Small sample window:** Only 16 frames are checked, with no stated negative control (e.g., testing against `k XOR 6`, `k + 7`, or unrelated frames) to show the match margin over false hypotheses.

## 2. Test B Uses a 441-Parameter Post-Hoc Linear Filter
- **Degrees of freedom:** Fitting a 7×7 kernel over 3 raw channels gives **147 weights per output channel**, or **441 free parameters** total (147 × 3) fitted by least squares on Frame 0.
- **Why that breaks "validation":** The text states the filter *"stands in for the stages that were not read (blur, color)."* Without implementing the plugin's blur, color, softness, or blending stages, an unconstrained 441-parameter least-squares regression absorbs whatever differs between the raw output and Frame 0. That tests whether an arbitrary 3D linear basis can approximate a rendered frame, not whether the generator matches the plugin.
- **Frame-0 overfitting:** If the raw noise generator is spatially periodic, low-pass filtered, or shares a simple linear correlation with the target, a 147-tap filter can fit Frame 0 heavily. On held-out frames, a **high NCC threshold (≥ 0.90)** only proves the *fitted linear surrogate* tracks frame-to-frame changes if the raw noise source shifts cleanly with the frame index—it does not verify the unread stages or prove uniqueness against a standard PRNG.

## 3. The Control in Test B Is Trivially Weak
- **Adjacent-frame shift:** The control is *"the same filter with the frame index of the next frame."*
- If the grain is temporally independent frame-to-frame (white or near-white in time), any wrong frame index will typically yield ~0 correlation (≤ 0.10). Passing a control against the next frame only shows the generator changes every frame and isn't frozen—it does **not** test whether the generator is uniquely Add Grain's algorithm vs. another deterministic frame-indexed PRNG fitted with 441 weights.

## 4. Test B Omits Key Experimental Safeguards
- **Unverified "clean" render parameters:** It refers to *"clean After Effects renders"* without locking or disclosing the exact Add Grain configuration (Size, Softness, Intensity, Monochromatic/Color, Blending Mode, Tonal Response, Animation Speed, bit depth, resolution, or whether `Noise Only` vs. `Final Output` was used).
- **No negative generator control:** There is no test running the exact same 147-weight-per-channel least-squares fit on a **different** noise generator (e.g., standard `ran2` or Mersenne Twister) on Frame 0 to demonstrate that a fake generator *fails* on held-out frames.
- **No stated frame count for Test B:** It says *"scored on other frames"* without specifying how many frames were tested, whether they are consecutive, or whether any frames were discarded.

## 5. Test C Is Excluded From the PASS Criterion
- **Optional exclusion:** Test C checks `Animation Speed = 0.25` against `floor(k / 4)`, which directly tests how the plugin steps frames over time—yet it is explicitly labeled *"optional and reports its own result; it is not part of the PASS."*
- If the rebuilt generator actually matched Add Grain's temporal stepping logic, a basic animation-speed check would be a core pass/fail gate, not an optional footnote.

## 6. Black-Box Reference (`EXPECTED.md`)
- Because the pass numbers and target outputs live in `EXPECTED.md` without specifying how those baseline numbers were derived, independently verified, or locked before running the tests, the benchmark is self-referential: there is no external, reproducible synthetic ground truth check shown in the logic.