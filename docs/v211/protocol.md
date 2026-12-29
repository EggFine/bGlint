# Prospective decision for a bounded bake

This experiment is conditional on the two materials, two reference densities,
null, reverse, static and CPU checks in [the mechanism study](../v210/protocol.md).
Before any inspection, radial bake or motion result for this cohort, lock
the [only candidate](../../bench/limit_signal.py), [asset digests](../../bench/validation211.txt)
and [twelve paths](paths.json). No derivative correction, shader or format change.

**Reason.** The controlled gains on both inputs affected temporal residuals in
the predicted directions. Explicit taps exposed substantial intentional length
loss. Test a conservative local cap on that signal. For a peak byte A limit
nominal shortening to floor(A × (1 − sqrt(.90)) / .85). This constrains the
maximal reduction of the squared roughness parameter to 10% in ideal arithmetic
on an unfiltered unit vector. Compare the quantized lengths and use the longer
of the original radial vector and the capped vector made from the original
single-layer direction. Ties retain the original bytes. Do not touch level zero
or peak roughness. The bound is a design choice. It cannot guarantee filtered
performance. The copied container keeps the source writer ID, so always keep
the sidecar. No usage in production.

**Sample.** Poly Haven 1K CC0, first 24 valid pairs from Random(2026112)
over the same sorted resolution-filtered catalog as 2.6, excluding the
earlier manifests, staged inputs and full 2.1 and 2.6 draws. Exclusions
wool_boucle (1024×1269) and grass_path_2 (negative normal Z). Preflight
limited to dimensions, hashes and vMF validity. No replacement after this
commit. Four camera, four light and four joint paths, each 12 distinct
poses, no reversed clones. Check the published hashes before baking.

**Decisions.** Use an unmodified 2.8 CPU guarded bake with both layouts.
The candidate inherits its material routing, changing only the radial
payload. A conventional choice is identical for both. Compare conventional
single, 2.8 guarded, the bounded choice and an explicit project override.
For the latter, exercise the manual single option on every guarded radial
choice whose separate check-light path exceeds the cap or lacks evidence.
Use a single override per material. This operational comparison is fixed in
advance, independent of the twelve evaluation paths. It is not user feedback.

**Stopping rule.** Use the same software WebGL 2 settings as 2.10. Evaluate all
288 material paths, require valid references and report both absolute RMSEs.
For identical files reuse the simultaneous conventional measurement. Require
matching coverage, path and reference settings across arms, including the
conventional readback. No more than 1% increase in either path metric vs
single on any path. At least six radial choices, at least 1% lower pooled
highlight error vs guarded and no pooled temporal increase. Calculate ratios
of sums, sampling 24 whole materials with replacement 10,000 times, seed
2026112. Require the lower 95% percentile interval endpoints for highlight
and temporal gains to meet 1% and zero respectively. No retuning on this
cohort. If a condition fails, retain a benchmark only and preserve defaults.
Report the overhead of the CPU postprocess, 1K and a separate procedural
4K workload, without treating concurrent elapsed times as speed comparisons.
