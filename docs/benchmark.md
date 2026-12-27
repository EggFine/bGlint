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

One output normal and one roughness cannot encode an arbitrary distribution. This is especially visible with two distinct slopes. Exact source integration costs O(width × height × level count) work with a substantial constant. The returned mip chain requires O(width × height) memory.

## Held-out evaluation

The [benchmark](../bench/response.cpp) computes reference radiance from the 64 input texels with an independent algebraic formulation of Smith masking. It compares that average to the last mip, before compression. The two view directions have tilt/azimuth pairs (11°, 24°) and (42°, 65°). Each uses eight held-out half-vector inclinations and twelve rotated azimuths, for 192 probes per surface.

- **log_rmse** is the root mean square of log(1 + predicted radiance) minus log(1 + reference radiance).
- **sweep_delta_rmse** is the root mean square change of that residual between adjacent lighting directions. Each view has 240 steps at 0.18° increments in half-vector inclination. It measures angular response, not camera motion or frame time.

| Synthetic footprint | Box | vMF | Fit |
| --- | ---: | ---: | ---: |
| Flat | 0.000000 | 0.000000 | 0.000000 |
| Sand | 0.678901 | 0.429881 | 0.087009 |
| Twin slopes | 1.122649 | 0.894854 | 0.398722 |
| Mixed gloss | 0.801714 | 0.801714 | 0.318716 |
| Matte | 0.015176 | 0.011745 | 0.004927 |

These five fixtures have limited diversity. They provide regression checks, not proof of superiority on arbitrary content. The next experiment should test real materials after block compression, grazing views, camera motion, exposure changes and mip transitions.

## CPU cost

One four-worker run of a 1024 × 1024 version of [the procedural fixture](../examples/generate.py) took 57 ms for box, 70 ms for vMF and 1,878 ms for fit on the test Linux guest. These measurements include all eleven levels and exclude PNG decoding and KTX2 output. Host contention, compiler and CPU all affect wall time. All three files were 5,592,872 bytes and passed `ktx validate --warnings-as-errors` with KTX-Software 4.4.2.
