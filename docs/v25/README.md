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
