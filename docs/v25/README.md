# Motion regression inputs

[Frame rows](frames.csv) index [the original 120 paths](../v22/paths.csv) from zero.
Recreate with `python bench/track_totals.py study/frames new.csv`. Validate the published
numbers with `python bench/track_totals.py` and `python tests/study.py`.

[48 sweeps](sweeps.csv) use the frozen 2.2 KTX pairs and 2.4 Studio before any diagnostic
changes. Recreate with `python bench/replay_sweeps.py bakes bGlint.html fresh-directory`.
The 12 paired angles are visited in both orders with a fixed camera and TAA off.
These are symmetry checks, not 48 independent paths. Software WebGL 2, 64 reference
samples, 192×108. Highlight and temporal increases relative to single auto are positive
for regressions. Seven 4× and six 1× AF sweeps exceed 1% in at least one metric.
The largest absolute difference between opposite orders is below 3e-16 in RMSE.

Keep three sentinel cases during development. concrete_block_wall_02 exposes moving
light error, wall_bricks_plaster a moving camera error and floor_klinkers_01 passed
all ten historical tracks. No material names enter routing.

## Localize a regression

In Studio open 3D 场景. 径向移镜 holds light fixed, 径向扫光 holds the camera
fixed, 移镜＋扫光 changes both. These actions pair the conventional one-layer
recommendation on the left with radial on the right. Inspect the orange and teal
maps for local increases and decreases, switch to 帧间误差 to jump to the largest
increase in frame-pair RMSE, then choose a single KTX2 and its matching decoder
for the entire material. The first frame has no motion reference.
A negative signed difference favors radial. A zero baseline has no relative value.
The 1% flag applies to a path, independently of the worst local frame.

[Raw captures](ablations.json) cover nine regressions at both 1× and 4× AF and
both 64 and 256 reference taps. Recreate with the baked pairs from
[2.2](../v22/README.md) using
`python bench/diagnose.py bGlint.html bakes new.json`. Run `python tests/diagnose.py`.
The development capture used the frozen 2.4 Studio assets with the new probe code.
The app version in those records identifies the assets. Four simultaneous
experimental outputs use the same texture lookup. Replace the direction only,
remove the length-dependent correction, force the off-peak weight to one, or
force view/light confidence to one. These interventions can interact. They do
not change the shipped shader or bake.

For concrete_block_wall_02 at 4× / 64, the worst pair is 10 → 11. Disabling
length loss reduces temporal RMSE by 23.26% against radial and raises highlight
RMSE by 3.22%. For wall_bricks_plaster at 1× / 64, direction replacement reduces
temporal RMSE by 1.43% and dropping length loss has negligible effect. The
exterior_wall_cladding light path instead fails on highlight. Attribution for
all nine remains **unresolved**. No new universal correction is justified.

For each worst pair, pick the overlap pixel with the largest increase in
absolute residual change and capture its footprint in both frames. Coordinates
start at the bottom left. LOD is the clamped log2 of the longer screen derivative
in texels, an isotropic estimate, not an anisotropic driver decision. The CPU
reintegrates the same mip-0 texels with fixed tangent-space geometry and lighting
and recomputes radial from the captured hardware-filtered sample. On these 72
pixels both log-response differences are under 1e-7 on SwiftShader. This checks
footprint integration and lighting only. It does not emulate native AF.

The 2.8 CLI and Studio also replayed concrete_block_wall_02 from freshly
baked paired files on the same software renderer. Both sample densities
identified frames 9 → 10 at 1× and 10 → 11 at 4×. Coverage, overlap, the
two path RMSE pairs, worst frames and diagnostic probes matched the original
development captures. These repeats add no independent materials.
