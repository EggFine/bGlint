# Prospective evaluation, frozen before development of the candidate

The 27 previous inputs are development data. Our new CC0 set is pinned in
[validation21.txt](../../bench/validation21.txt), from [Poly Haven](https://polyhaven.com/license).
Python Random(202621).sample(sorted(eligible), 48), in catalog order after sorting asset IDs.
Excluded earlier local input and material directories, all IDs in existing bench manifests
and assets under 1024 on either axis. The first 12 valid 1K square pairs were retained.
Draw 1 moon_footprints_02 was 1024 × 2048. Draw 2 rocky_trail contained negative Z.
Only PNG and vMF input validation was performed before freezing. No candidate results were used.

Each pair gets these ten WebGL 2 paths (12 frames, 64 base reference taps, direct GGX,
TAA off, same camera reset and 2× tiling unless noted).

* The six fixed TRACKS in bench/directional.py, ring, bottle, plane 1× and 4× AF at
  32°, then plane 1× and 4× AF at −148°.
* Sphere 1× at 32°, sphere 4× at −148°, plane 4× at −90° with **8×** tiling
  for coarse mips, then **reverse** sweep with fixed plane, 4× AF, −148° to 32°.
  Native texture gradients and AF are used. Island separation is a distinct correctness test.

Compare the frozen fixed rule, supplemental rule, existing guarded and single-layer auto
by routing two measured textures. Sum each error over all paths and report
100 × (1 − trial / control), then average per-material ratios and bootstrap
whole materials, not individual frames. Require ≥1% highlight reduction over guarded,
no increase in motion, and no single path worse than single auto by >1% for either
error. If the candidate fails, retain guarded, publish failures and stop model expansion.
No threshold changes after opening the cohort. Physical GPU results are a separate gate.
