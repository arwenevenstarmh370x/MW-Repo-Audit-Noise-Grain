# Methodological Notes: Parameter Search, Tuning, and Force-Fitting Risks

## Overview

In this clean-room audit, measurements on the primary unrotated target clip (`UAV-Captures Airliner and UFOs [ShapuD290K0].mp4`, `1280x720`, `3,282` frames) use a **fixed, un-tuned baseline** (`lag = 32` frames, `32px` vertical strips, `c ^ 1` strip pairing, interior 4-neighbor spatial high-pass residual). Under those fixed parameters, lag-32 XOR-1 strip correlation remains near zero (`mean = 0.01474`, `median = 0.00697`, `max = 0.33342`, spatial high-pass residual SD `0.4178`).

By contrast, elevated correlation scores reported in the audited repository rely on multi-degree-of-freedom search and tuning procedures built on unverified, reverse-engineered code (`addgrain_noise.py`, `addgrain_tiles.c`, `drone_test.py`). Without out-of-sample holdouts or pre-registered thresholds, wide search and per-candidate fitting introduce substantial force-fitting risk.

---

## Itemized Examples of Force-Fitting / Degrees of Freedom

1. **Wide Offset Sweeps (`0-2047` Range)**

   * **Mechanism:** Iterating across `2,048` candidate index/alignment offsets (`0-2047`) in scripts such as `drone_test.py` rather than testing a single locked specification.  
   * **Risk:** Searching thousands of candidate alignments inflates the probability of finding incidental correlation peaks on compressed, noisy video frames (selection / multiple-testing bias).  
2. **Per-Candidate Spatial Shift & Weight Fitting**

   * **Mechanism:** Tuning spatial alignment shifts and channel/component weights separately for each evaluated candidate (`drone_test.py`) instead of holding geometry and weights constant across all candidates.  
   * **Risk:** Giving every candidate its own alignment and scaling degrees of freedom allows the pipeline to adaptively fit noise fluctuations and compression artifacts.  
3. **Block-Varying XOR Masks & Reordering Rules**

   * **Mechanism:** Applying frame- and block-dependent XOR key schedules—such as `((x+256)>>5) XOR (frame>>5)` (producing mask sequences like `1, 3, 1, 7...`)—and treating post-hoc key/mask selection as required *"XOR reordering."*  
   * **Risk:** Switching XOR masks across 32-frame blocks expands the hypothesis space and makes negative baseline results dismissible whenever a fixed rule does not peak.  
4. **Block-Level Strip Key, Scale, and Offset Searches**

   * **Mechanism:** Searching strip keys, scale factors, and offsets across blocks alongside temporal medians rather than evaluating a single fixed temporal/spatial metric.  
   * **Risk:** Jointly optimizing keys, scales, and offsets per block increases overfitting degrees of freedom on real-world H.264/MP4 streams.  
5. **Custom Non-Integer Column / Strip Width & Channel Selection**

   * **Mechanism:** Selecting specific sub-pixel/fractional strip widths and chroma channels—such as `21.33 px` on `Cb`—layered on top of an unverified reverse-engineered generator implementation.  
   * **Risk:** Choosing custom channel and strip geometry tailored to a specific clip conflates parameter tuning with independent forensic verification.  
6. **Relabeling Parameter-Tuned Search as a Separate "Verification Method"**

   * **Mechanism:** Separating the workflow into a *"detection method"* and a *"verification method"* while the verification stage still depends on unverified reverse-engineered reference code and candidate-level alignment/parameter fitting.  
   * **Risk:** Relabeling an over-parameterized fit as *"verification"* does not establish ground-truth attribution when the underlying reference implementation itself lacks independent provenance.

---

## Reference Baselines (Clean-Room Verification)

* **Primary Target Clip (`UAV-Captures Airliner and UFOs [ShapuD290K0].mp4`, `1280x720`, `3,282` frames, no rotation metadata):**  
  * Spatial high-pass residual SD: `0.4178`  
  * Fixed lag-32 XOR-1 strip correlation: `mean = 0.01474`, `median = 0.00697`, `max = 0.33342`  
* **Negative Controls (Decoded Upright via `-noautorotate`):**  
  * `iphone_control_720p30.mov` (`337` frames, `1280x720`): residual SD `4.7604`, `mean = 0.00225`, `median = 0.00115`, `max |r| = 0.10741`, exceedance (`|r| >= 0.10`) \= `0.05%` (`5,795` pairs)  
  * `iphone_control_4k24.mov` (`293` frames, `3840x2160`): residual SD `3.1997`, `mean = 0.00770`, `median = 0.00217`, `max |r| = 0.23067`, exceedance (`|r| >= 0.10`) \= `0.41%` (`15,399` pairs)