# Measuring a filtered highlight

## Reproduce

From the repository root, after a Release build with the benchmark enabled, run

```sh
./build/glintbake_bench --check
./build/glintbake_bench > response.csv
./build/glintbake_bench --profiles > profiles.csv
python3 bench/plot.py ./build/glintbake_bench
```

The [checked-in results](response.csv) were recorded on Linux x86-64 with GCC 14.2. Floating-point library implementations can change the last printed digit. The profile command reports a separate face-on light sweep from −40° to +40°. The [figure](highlights.svg) uses a fixed exposure and a copper tint. Its traces use the same inverse hyperbolic sine scale across all rows. All numerical scores use linear responses before display mapping.

## What is being fitted

1. For each output texel, intersect its area with source pixels at level zero. Normalize the area-weighted mean normal. Use +Z if the vector cancels. Always reference the original footprint, including partial edge pixels.
2. The box baseline returns mean perceptual roughness. The vMF baseline uses mean-vector length ρ to approximate inverse concentration as (1 − ρ²)/(ρ(3 − ρ²)). Add half this estimate, capped at 0.04, to the fourth power of mean roughness, clamp to one and take the fourth root. This is an alpha-space variant inspired by [Filament’s prefilter](https://github.com/google/filament/blob/e617d5e7de692885c60b940c521f4a9c4eb25e39/tools/roughness-prefilter/src/main.cpp#L193-L230). We did not run Filament itself.
3. For the fit, align the view with the average normal. Evaluate 41 light directions using half-vector tilts of 0°, 2°, 5°, 10°, 18° and 30°. Each nonzero ring has eight azimuths. Average *linear* GGX responses inside each footprint, apply log(1 + response), then average by ring. Each ring has equal weight.
4. A single isotropic candidate has constant response within a ring. Minimizing squared distance to those six ring means has the same optimum as comparing all directions with equal total weight per ring. Search perceptual roughness codes 19 through 255. GGX uses a perceptual roughness floor of 0.075, α = r², unit Fresnel, height-correlated Smith masking and the incidence cosine. Flat, constant material bypasses fitting.

The optional dual method clusters by normal and roughness, fits both groups, then compares the packed two-lobe response against a single lobe stored in the same layout. The default split requires a relative reduction above 10% and an absolute reduction of at least 0.005. See [the format and texture readback tests](dual.md). Exact source integration costs O(width × height × level count) work with a substantial constant. The returned mip chain requires O(width × height) memory.

## Held-out evaluation

The [benchmark](../bench/response.cpp) computes reference radiance from the 64 input texels with an independent algebraic formulation of Smith masking. It compares that average to the last mip, before compression. The two view directions have tilt/azimuth pairs (11°, 24°) and (42°, 65°). Each uses eight held-out half-vector inclinations and twelve rotated azimuths, for 192 probes per surface.

- **log_rmse** is the root mean square of log(1 + predicted radiance) minus log(1 + reference radiance).
- **sweep_delta_rmse** is the root mean square change of that residual between adjacent lighting directions. Each view has 240 steps at 0.18° increments in half-vector inclination. It measures angular response. Camera motion is evaluated separately.

| Synthetic footprint | Box | vMF | Fit | Dual |
| --- | ---: | ---: | ---: | ---: |
| Flat | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| Sand | 0.678901 | 0.429881 | 0.087009 | 0.087009 |
| Twin slopes | 1.122649 | 0.894854 | 0.398722 | 0.001365 |
| Mixed gloss | 0.801714 | 0.801714 | 0.318716 | 0.001829 |
| Matte | 0.015176 | 0.011745 | 0.004927 | 0.004927 |

The table reports log_rmse for floating-point lobes with the dual weight fixed to its 8-bit code. It precedes final normal packing and texture interpolation. The [standalone results](standalone.csv) include both effects on real materials. Run `python3 bench/compare.py docs` to compare scores by group and see how much any one material changes the result.

## CPU cost

Version 0.2 schedules all levels in one queue, starting with the largest footprints, and reuses the view term in Smith masking across each texel’s 41 light directions. The source traversal order within each footprint is unchanged.

Six alternating runs on a 1024 × 1024 version of the [procedural fixture](../examples/generate.py) with four workers gave median fitting times of **1,800 ms before and 1,090 ms after** the scheduler and masking changes. Individual pairs in milliseconds were 1707/1103, 1910/1234, 1802/1082, 1843/1033, 1798/1028 and 1668/1097. These timings include all eleven levels and exclude PNG decoding and KTX2 output. The six KTX2 pairs were byte-identical, as were the 40 post-BC readbacks in the camera benchmark. Host load, compiler and CPU affect absolute times.
