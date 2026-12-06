# Addendum (v1.1) — Negative Control `.mov` Decode Orientation

## Control Verification (`-noautorotate`)

Re-evaluating the two portrait iPhone 16 Pro Max negative-control `.mov` clips with `-noautorotate` across their nominal stream dimensions yields near-zero mean/median lag-32 XOR-1 strip correlations and exceedance rates (`|r| >= 0.10`) below `1%`:

\| Clip \| Dimensions & Frames \| Spatial High-Pass Residual SD \| Lag-32 XOR-1 Mean \| Lag-32 XOR-1 Median \| Max `|r|` \| Exceedance (`|r| >= 0.10`) \| Pairs Evaluated \| \| \--- \| \--- \| \--- \| \--- \| \--- \| \--- \| \--- \| \--- \| \| `iphone_control_720p30.mov` \| `1280×720`, `337` frames \| `4.7604` \| `0.00225` \| `0.00115` \| `0.10741` \| `0.05%` \| `5,795` \| \| `iphone_control_4k24.mov` \| `3840×2160`, `293` frames \| `3.1997` \| `0.00770` \| `0.00217` \| `0.23067` \| `0.41%` \| `15,399` \|

## Scope of Change

Earlier elevated exceedance rates (`49.29%` and `91.03%`) on those two `.mov` controls resulted from decoding rotated container streams without `-noautorotate` and reshaping against nominal dimensions. Claims relying on high false-positive rates on those two negative controls are withdrawn.

## Primary UAV Audit & Compression Baseline Preserved

- The target clip (`UAV-Captures Airliner and UFOs [ShapuD290K0].mp4`, `1280×720`, `24 fps`, `3,282` frames, H.264 video bitrate **`~0.88 Mbps` / `883 kbps`**) carries no rotation metadata and was unaffected by `.mov` orientation handling. All primary UAV measurements (`0.4178` residual SD; `0.01474` mean / `0.00697` median / `0.33342` max lag-32 XOR-1 correlation) and clean-room findings stand unchanged.  
- **Compression contrast confirmed:** Even after correcting `-noautorotate`, both unedited iPhone controls retain spatial high-pass residual SDs (`4.7604` for 720p30; `3.1997` for 4K24) that are **`~8× to 11×` higher** than the disputed `~0.88 Mbps` UAV clip (`0.4178`), confirming heavy H.264 quantization and smoothing of fine pixel-level luma detail.

## Note on Portrait Orientation Handling in the Audited Repository

- In the audited repository (`MH370-Noise-Generator`), portrait orientation handling (`frame_size()`, `--as-stored` / `-noautorotate`) was only introduced on **Dec 4, 2026 (`861be3e`)** inside the newly added `tools/strip_swap.py`.  
- The repository's core shared decoder (`tools/common.py`, lines 64–98: `probe()`, `decode_yuv()`, `decode_gray()`) remained unchanged through Dec 5 (`045e0f2`) and still omits `-noautorotate` and display-matrix rotation detection.