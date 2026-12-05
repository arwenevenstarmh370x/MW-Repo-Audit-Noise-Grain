# Noise-Generator Tools Overview

&nbsp;

**Coverage:** All 16 files: 14 Python files, one Bash script, and one C reference implementation.

These tools recreate Add Grain's deterministic noise, compare it with video footage and reference renders, and produce analysis results, cleaned videos, or explanatory figures. The descriptions below are based on the source code, not a new execution of the analyses.

Paths such as `data\`, `videos\`, and `out\` refer to the Noise-Generator project. **NCC** means normalized cross-correlation: a score measuring how closely two patterns match.

## Generator and shared helpers

### `addgrain_noise.py`

Claims to Reimplement, while unverified and potentially unrelated,  the raw noise generator used by Add Grain. Given a frame index, random seed, and pixel coordinates, it generates deterministic noise in 32-pixel-wide strips, including the strip-order changes between blocks of frames.

**Inputs / outputs:** Numeric parameters in; NumPy noise arrays out. Its `--selftest` mode prints checks for strip repetition, seed behavior, and noise statistics. It does not save a noise image by default.

### `common.py`

Shared library used by the other Python tools. Loads the saved Add Grain filter, applies channel mixing and Gaussian band-pass filters, calculates NCC, checks video SHA-256 hashes against known copies, and decodes video frames through FFmpeg.

**Inputs / outputs:** Video files and `data\addgrain_default_filter.json` in; decoded arrays, filtered arrays, scores, and checksum messages out. This is a helper module, not a standalone command.

### `reference_c\addgrain_tiles.c`

A separate C implementation of the raw noise generator, used to cross-check the Python implementation. Its `generate` function produces 96 floating-point values per tile: 32 pixels with three channels each.

**Inputs / outputs:** Tile seeds in; noise values written into a caller-provided buffer. It has no standalone executable entry point and is compiled by `crosscheck_c.py`.

## Generator and source verification

### `crosscheck_c.py`

Compiles the C reference into a temporary shared library, generates the same tiles in Python and C, and compares their values across several frame indices, seeds, and row positions.

**Inputs / outputs:** The Python generator, C source, and system `cc` compiler in; per-case differences and a final `PASS` or `FAIL` on the console. Differences above 0.001 count as mismatches. The compiled library is placed in a system temporary directory.

### `check_render.py`

Tests whether the recreated generator reproduces reference After Effects renders. Test A checks the Random Seed 7/frame-index XOR relationship. Test B fits one linear filter on seed-0 frame 0, then predicts held-out frames and compares them with a wrong-frame control. Optional Test C checks a render made with Animation Speed 0.25.

**Inputs / outputs:** Defaults to the seed-0 and seed-7 `.npz` samples in `data\render_samples`; `--seed0`, `--seed7`, and `--speed` can supply other renders. Prints correlations and the Test A/B pass/fail summary; does not save the fitted filter.

### `check_provenance.py`

Compares the three local video files with Internet Archive Wayback Machine captures. Checks local hashes against archive index digests, downloads archived bytes for comparison, and reads archived YouTube watch-page metadata.

**Inputs / outputs:** `videos\drone.mp4`, `videos\satellite.mp4`, `videos\satellite_2d.mp4`, and network access to `web.archive.org`. Prints findings and writes `out\provenance.json` by default; `--out` changes the destination. `--no-download` skips full video downloads but still makes archive requests.

### `stereo_check.py`

Compares the satellite video's two side-by-side eyes with its 2D copy. Checks frame alignment, measures horizontal shifts in row bands, checks the black side masks, and compares fine horizontal detail to assess how the stereo views relate to the 2D image.

**Inputs / outputs:** The stereo and 2D satellite videos, with optional frame and band selections. Prints alignment and correlation measurements; `--out` additionally saves a CSV of band-by-band results.

### `compare_expected.py`

Searches a run-output folder recursively and compares saved logs, CSVs, and JSON files with the expected values encoded in the script and documented in `docs\EXPECTED.md`.

**Inputs / outputs:** A results folder, default `out`. Prints a Markdown table containing `PASS`, `FAIL`, or `NOT RUN` for each check and a summary count. It exits with status 1 if any check fails; missing checks marked `NOT RUN` are not failures. It prints Markdown rather than saving an MD file itself.

## Video grain analysis

### `drone_test.py`

Tests whether the generator predicts the drone video's grain. Extracts band-passed Cb color-plane noise, subtracts the temporal mean, and masks screen-overlay pixels.

| Mode | What it does |
| :---- | :---- |
| `search` | Scores candidate generator frame offsets for one video frame, default frame 994 and offsets 0-2047. Fits channel weights and a small image shift separately for each offset so controls receive the same fitting freedom. |
| `scan` | Fits a filter on frames 994 and 1026, freezes it, and tests held-out frames against the chosen offset and five control offsets. Also checks random seeds, layer shifts, and frames around the known layer movement. |

**Inputs / outputs:** Defaults to `videos\drone.mp4`; `--video` accepts another copy. Prints scores and rankings. `--out` optionally saves search scores or scan results as CSV. The analysis covers frames 0-1488.

### `satellite_test.py`

Tests generator predictions against satellite grain after removing still-background content with temporal medians. Uses `data\satellite_airliner_track.csv` to follow the moving grain layer and the saved default Add Grain filter.

| Mode | What it does |
| :---- | :---- |
| `search` | Searches strip keys, vertical scales, and vertical offsets using several pictures from one 32-picture block. Defaults to testing all 2,048 keys. |
| `holdout` | Uses the selected key and geometry, estimates the strip-order rule from other strips, and tests predicted keys in later blocks against random-key controls. |

**Inputs / outputs:** Defaults to `videos\satellite_2d.mp4`; `--view eye` uses the left eye of `videos\satellite.mp4`, and `--video` can override the file. `--layer frame` provides a frame-fixed-layer control. Both modes print results; only `search` writes a CSV when `--out` is supplied.

### `paste_check.py`

Tests which frame's grain appears in different parts of drone frame 1083\. Compares that frame's own predicted grain with frame 1132's predicted grain after applying the measured shrink-and-paste transform. Scores zones by distance from the airliner and includes neighboring-frame and wrong-index controls.

**Inputs / outputs:** Defaults to `videos\drone.mp4`; fits its prediction filter on frames 994 and 1026\. Prints zone scores; `--out` optionally saves CSV results, and `--png` saves a color map showing where each grain prediction matches.

### `shared_noise.py`

Compares the grain in the drone and satellite videos directly, then investigates its relationship to generator indices. Uses the proposed pairing of satellite picture `g` with drone frame `g - 35`.

| Mode | What it does | Saved output |
| :---- | :---- | :---- |
| `search` | Searches scale, rotation, and position for each candidate pair, comparing the proposed drone frame with nearby control frames to identify matches. | `shared_noise_search.json` |
| `pairs` | Refines found pairs, scores both videos with matching blur and pixels, compares both with generator predictions and controls, and checks whether the match position follows the airliner. | `shared_noise_pairs.json`; optional `pair_###.png` images using `--png` |
| `free` | Searches each satellite picture against all drone frames 0-1488 without restricting the winning frame to the proposed pair. By default, estimates scale and angle from other found pictures. | `shared_noise_free.json`, `shared_noise_free_scores.npz` |
| `index` | Matches satellite grain against a wide generator field, testing the expected index, alternate strip orders, and other-noise-image controls. | `shared_noise_index.json`; `--pictures notfound` instead writes `shared_noise_index_notfound.json` |
| `late` | Investigates weak or missing late matches by measuring the drone-side generator fit, brightness changes, slow scene content, and usable pixels at the predicted locations. | `shared_noise_late.json` |
| `all` | Runs `search`, `pairs`, `free`, `index`, and `late` in that order. | The normal outputs of all five stages |

**Inputs / outputs:** Uses the drone video, 2D satellite video, airliner track, and earlier stages' JSON results. Default output is the project's `out` folder; `--out` changes it. Later stages require their prerequisite results in the same folder.

### `test_other_video.py`

Runs the drone offset-search test on another video as a control. Normally scales and re-encodes the input to 1280 x 720 so the same crop and grain geometry apply, then searches all 2,048 offsets for one selected frame.

**Additional modes:** `--drone` tests the original drone file directly at frame 994\. `--plant A` adds or subtracts a chosen multiple of the drone's predicted grain to test detectability. By default the planting occurs in decoded pixels; `--plant-before-encoding` places it before H.264 encoding instead.

**Inputs / outputs:** An input video, or `--drone`. Prints scores and rankings; `--out` preserves the full offset-score CSV. Without `--out`, the CSV and converted video are temporary. Planting also creates a reusable grain cache in the system temporary directory.

## Cleaned videos and figures

### `clean_drone.py`

Subtracts the specifically modeled Add Grain noise from the drone video's Y, Cb, and Cr channels. Accounts for the false-color palette's effect on grain strength and fits frame-dependent response scales. This is model-specific grain removal, not a general-purpose denoiser.

| Step | What it does | Saved output |
| :---- | :---- | :---- |
| `palette` | Rebuilds the video palette and compares it with the supplied palette curve. | `palette_check.csv`, `palette_check.txt` |
| `fit` | Fits grain response by palette position and channel, plus per-frame strength. | `grain_fit.json` |
| `check` | Measures fine-detail size and grain correlation before and after removal, on fit and held-out frames. | `grain_check.json` |
| `compression` | Compares compressed sizes and DCT entropy before removal, after correct removal, and after wrong-frame-grain removal. | `compression_test.csv`, `compression_test.txt` |
| `clean` | Processes frames 0-1488 and creates color, grayscale, removed-grain, and original-versus-cleaned comparison videos. | `cleaned.mp4`, `cleaned_gray.mp4`, `grain.mp4`, `comparison_noise.mp4` |
| `figures` | Creates diagnostic charts and frame images for the cleaning analysis. | PNG files under `figures` |
| `all` | Runs only `palette`, `fit`, `check`, and `compression`; does not create the cleaned videos or figures. | The four analysis stages' outputs |

**Inputs / outputs:** Fixed input `videos\drone.mp4` and `data\drone_palette_curve.csv`. Default destination is `out\clean`; `--out` changes it. `check`, `compression`, and `clean` require `grain_fit.json`; figures use the fitted model and check results.

### `make_figures.py`

Creates explanatory PNG figures from the generator, drone video, and saved analysis results.

**Outputs:** Always creates `strips.png` (strip ordering), `grain.png` (measured versus predicted grain and a control), and `paste.png` (the two drone frames and grain-source map). Adds `offsets.png` when `--search` supplies a search CSV, and `strength.png` when both `--scan` and `--holdout` supply scan CSV and saved satellite hold-out output.

**Destination:** Defaults to `out\figures` relative to the current working directory; `--outdir` can target another folder, including `docs\figures`. Requires Matplotlib in addition to the normal Python dependencies.

## Workflow runner

### `run.sh`

Bash wrapper that runs the main verification and analysis commands from the project root, saving their console output as text logs and their requested CSV/JSON results under `out`.

| Mode | What it runs |
| :---- | :---- |
| `quick` | Generator self-test, C cross-check, render check, provenance check, stereo check, and paste check. |
| `drone-search`, `drone-scan` | The corresponding drone analysis. |
| `satellite-search`, `satellite-holdout`, `satellite-holdout-eye` | Satellite search or hold-out analysis on the selected view. |
| `shared` | All five shared-noise stages. |
| `long` | Both drone analyses, satellite search, both satellite hold-outs, and shared-noise analysis. |
| `all` | `quick`, then `long`, then comparison with expected results. |
| `compare` | Runs `compare_expected.py` against `out` and prints its Markdown results table. |

**Important:** This runner does not invoke `clean_drone.py`, `make_figures.py`, or `test_other_video.py`. It uses `python3` by default; the `PYTHON` environment variable can select another interpreter.

## Dependencies and platform details

The project's Python requirements are NumPy and `opencv-python-headless`. Video decoding needs `ffmpeg` and `ffprobe`; figure generation additionally needs Matplotlib. Provenance checking needs Internet Archive network access.

`run.sh` requires Bash. `crosscheck_c.py` invokes `cc` with Unix-style shared-library flags. The `free` and `index` stages of `shared_noise.py`, and the planted-grain cache in `test_other_video.py`, explicitly use multiprocessing's `fork` context, which is not available in native Windows Python. Those code paths need an appropriate Unix-like environment such as WSL.