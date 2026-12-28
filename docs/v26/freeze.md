# Prospective lock for motion verification

[24 new CC0 pairs](../../bench/validation26.txt), [Poly Haven](https://polyhaven.com/license).
Python Random(202628).sample(sorted(eligible), 100), with the 2.1 catalog
filter, excluding previous manifests, earlier input/material folders and
the full 2.1 draw. Retain first 24 valid square 1K pairs. Negative-Z normals
excluded blue_painted_planks and brown_planks_04. scuba_suede was 1024×1001.
Only PNG shape and vMF input validation before this commit. No camera results.

Use existing 2.4 single auto and radial files, choose layouts without modifying
them. The control is unchanged 2.4 guarded. The optional project check can only
veto an existing acceptance. Use the three [check tracks](../../examples/motion.json)
before the separate [twelve evaluation tracks](paths.json), repeated on all 24
materials. Fixed 192×108, 12 frames, reference 64 taps, no TAA. Evaluation
has four moving-camera, four moving-light and four simultaneous paths per input.
No reversed duplicates. No selection or tuning on evaluation data.

Any check with >1% relative increase in either path RMSE vs single auto
vetoes radial. Missing, unstable or invalid evidence cannot grant approval.
A zero baseline gets no percentage. Equal zero is neutral, positive error against
zero must be flagged. Compare against single auto, 2.4 guarded, the project
check and forcing radial. Publish ratios of sums overall and per class, absolute
RMSE, worst loss, material-level coverage and 10,000 material bootstrap samples
(seed 202628). For a superiority claim require at least 1% highlight improvement
over guarded, no pooled temporal increase, no path >1% worse than single in
either metric and at least one retained radial choice. All-single is a fallback,
never a win. Do not change defaults or expand the failed 2.2 model.
