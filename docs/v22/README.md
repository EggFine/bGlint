# 2.2 decision — keep the existing policy

The [protocol](../v21/protocol.md) and [candidate rules](freeze.md) were committed
before opening the cohort at [6849f9f](https://github.com/EggFine/bGlint/tree/6849f9f).
Twelve 1K materials, ten paths per material, 12 frames per path, 192×108, 64 taps,
SwiftShader WebGL 2. CLI 2.2.0 baked both outputs, Studio 2.1 rendered them.
The decisions only select between those measured textures. No physical timing is implied.

| Selection | Radial | Highlight reduction vs auto | Motion reduction vs auto | Worst highlight loss | Worst motion loss |
|---|---:|---:|---:|---:|---:|
| 2.0 guarded | 3/12 | 0.979% | 0.444% | 0.150% | 30.282% |
| Fixed rule | 9/12 | 6.264% | 1.470% | 1.250% | 30.282% |
| Supplemental | 9/12 | 6.264% | 1.470% | 1.250% | 30.282% |

Relative to guarded, supplemental reduced pooled error by **5.337%** for highlights
(95% material bootstrap interval 1.730 to 8.374%) and **1.031%** for motion
(0.173 to 2.313%). Equal material weighting gave 3.579% and 0.829%.
Every supplemental vote confirmed the fixed rule. The six extra checks took a
combined 709 ms on a shared CPU, without changing a single decision.

**Failed the 1% per-path cap.** Nine paths exceeded it, seven under a reversing
light. Existing guarded also exceeded the motion cap three times. For
concrete_block_wall_02 on the reverse sweep the absolute temporal RMSE rose from
0.001198 to 0.001560 even as highlight RMSE fell from 0.017497 to 0.016947.
A small baseline magnifies ratios. The extra error persisted at 256 taps
(+32.467%). For moving lights prefer single-layer auto until checking your own
paths. The candidate is only available as diagnostics. No model expansion or retuning.

[Inputs](../../bench/validation21.txt) · [decisions and CPU costs](choices.csv) ·
[120 paths](paths.csv) · [pooled, equal-weight and bootstrap results](results.json) ·
[64-sample replays](recheck64/frames) · [256-sample replays](recheck256/frames).
Both replays cover all nine failures. All 64-sample scores were identical to the
original run. Each JSON names a material in the input manifest, the camera,
per-frame light, both errors and the 1-based frames for both PNG heatmaps.
The suffix lightNone denotes the reverse sweep. Orange means more absolute
error under radial, teal means less. The motion image compares adjacent frames.
All nine cases still exceeded 1% at 256 samples. No replay was used to decide the gate.

Reproduction requires Python 3.11+, Chromium, Playwright, a local build and fresh directories.

```sh
python bench/prospective.py bakes study --cli build/bglint --materials inputs --download --html bGlint.html
python bench/study_report.py study
python bench/prospective.py bakes retry64 --html bGlint.html --recheck 64
python bench/prospective.py bakes retry256 --html bGlint.html --recheck 256
python tests/study.py
```

The last command verifies the checked-in data independently. During the original
bake, a parallel build changed a writer version on one guarded file. The equality
check stopped the run before rendering. Re-exporting that file with the pinned CLI
gave identical payload, DFD and inspection. All twelve routed files then matched
their forced counterpart byte for byte before reference measurements started.
