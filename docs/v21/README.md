# 2.1 audit and profiling

[Votes and worst probes](votes.csv) explain every decision. A and B use 48 disjoint
probes each. Both mean relative changes must improve (denominator floor .001).
The legacy limit is 2/16, the combined limit 6/96. Mean absolute errors must
also improve (highlight by >1e-6). Worst ranks the larger of relative
highlight change / .05 and relative motion change / .08, with the UV of
peak radial residual in that probe. These are screening estimates, not frame scores.

* forest_leaves_04 and coast_sand_05 pass both votes but exceed the risk cap (10 and 9).
* rocks_ground_01 passes the counts yet vote A sees 1.06% worse motion.
* exterior_wall_cladding_03 fails every check. Forcing radial loses up to
  14.58% highlight and 15.72% motion in the historical camera data.

Rebuild with bench/guarded.py, run bench/explain.py on the bake folder and
`python bench/guard_report.py --groups groups.csv`. [Groups](groups.csv) include
all 226 distinct historical paths. [Replay](replay.csv) matched 27 legacy
inspection reports field by field and 297 texture levels including the DFD,
ignoring the writer version. [Compatibility](compatibility.csv) is a second
comparison of 18 configurations and 22 output planes against 2.0.

## Physical device worksheet

Use trusted local Studio builds, Python 3.11+, Playwright and Chromium.
Prepare dependencies before going offline. Use one physical integrated and one
discrete adapter, verify which is in use in Chromium, fix system, driver, power
mode, browser and monitor configuration. On each test rocks_ground_01 (auto)
and stacked_stone_wall (radial), then repeat for ring, bottle and sphere.
Substitute actual driver and power settings, and a unique output directory per case.

```sh
for role in single radial guarded; do
  python bench/measure_timing.py bGlint.html "$role.json" --method "$role" --runs 3 \
    --mesh plane --material normal.png roughness.png --driver "$DRIVER" \
    --device-class integrated --power "$POWER"
done
python bench/timing_report.py --merge single-*.json radial-*.json guarded-*.json > summary.json
```

Each launch uses 4 warm-up and 24 alternating pose pairs at 960×540, 4× AF.
Median and nearest-rank P95 pool times within identical conditions.
The same-shader control estimates noise. If it covers the observed difference
or budget boundary, collect more runs. Targets are +5% median and +10% P95 for
actual guarded. No performance claim from incomplete or software measurements.
Both physical device classes are pending. The device class is operator reported.

## Vulkan bake

`python bench/compute.py bglint_vk new-directory --cpu bglint` needs Pillow,
psutil and KTX tools. Specify --device for multi-adapter hosts.
Host bake excludes input/output. Dispatch timestamps (blank when unavailable)
overlap the queue wait. Storage counts allocated buffer memory and its
device-local subset, not resident VRAM. RSS sampled at 10 ms intervals.
[Software smoke test](compute.csv) includes 4K and 8K. Hierarchical uses a
different objective, see [quality measurements](../v2/). Do not infer hardware
speedups from it or from overlapping work on this shared CPU.
