# Project motion review

The batch CLI keeps its existing behavior unless a job asks for a comparison.
Use the [sample batch](../../examples/verify.json) and [project tracks](../../examples/motion.json).
Python 3.10+, Playwright for Python and a local Chromium are required for review.
For reproducible software checks add `--software`. Only run trusted Studio builds
and use your own local cache and reports. Browsing and uploads are disabled in the page.

```sh
python bin/bglint_batch.py examples/verify.json --out pairs --jobs 2 --threads 2
python bin/bglint_verify.py pairs --html bGlint.html --chromium /path/to/chromium --paths examples/motion.json --out review
python bin/bglint_verify.py pairs --html bGlint.html --chromium /path/to/chromium --paths examples/motion.json --out decision --previous review --policy block
```

* Source trees use `tools/` and need `--cli build/bglint` on the first line.
  The CLI option `--comparison-output other.ktx2` requires `--method guarded --json`.
  It writes the opposite layout in the same bake. Batch calls it with `comparison: true`.
  The main file remains guarded. Identify the second file by `comparison_layout`, never
  by guessing from its name. Use uncompressed, linear, repeating RGBA8 up to 4096×4096.
  For a 4K job allow sufficient memory, e.g. `--memory-mib 5000` on the batch step.
* Inspect `review/report.html` and `review/report.json` first. Default mode only reports.
  With `--policy block` every radial comparison must pass, or select the conventional
  texture explicitly via `--single waves` (repeat per material, or `--single '*'` for all).
  On rejection exit code 2 leaves a diagnostic report and **no release directory**.
  Use a fresh output each time. A successful release contains one KTX2 per material
  and `layouts.json`. Bind the recorded decoder once for the material. A passing
  check never promotes a conventional guarded choice. Missing or corrupt files
  must be restored before even a manual release.
* After editing a texture run the batch step with `--previous pairs --out pairs2`.
  After editing only motion, pass the existing pair folder to **review** with
  `--previous review --out review2`. Completed checks bind the batch key, input
  and output hashes, CLI, options, track, sample settings, Studio, shader,
  renderer, browser, repeat count and verifier. A changed track invalidates
  itself. Failed reads and unstable results are remeasured. Digests detect
  accidental changes and do not authenticate an untrusted report.
* In Studio choose 径向移镜, 径向扫光 or 移镜＋扫光 at the reset camera distance
  and click 保存轨迹. 载入项目轨迹 and 复核此轨迹 replay one saved path.
  The JSON schema is `bglint-motion-1`. Each unique ASCII name selects one of
  plane, ring, sphere or bottle, AF 1/4/8/16, repeat 1/2/4/8, samples 64/256 and
  12 triples of yaw radians (±2π), pitch radians (strictly inside ±π/2) and light
  azimuth degrees (±360). Use the reset distance 3.3 for plane, 3.45 otherwise.
  Static controls are excluded. Project checks cannot validate arbitrary camera
  projections, shadowing, different samplers or temporal reconstruction.

For each frame, accumulate squared differences of log1p direct GGX response vs
a stratified footprint reference. Temporal differences use the same screen pixels
covered in both frames. Require ≥64 covered pixels per frame, ≥64 shared pixels and
≥10% of the smaller coverage per pair. The verifier reconstructs both path RMSEs,
checks the Studio verdict, requires matching coverage and the same verdict for
2–8 repeats, with per-frame errors agreeing within 1e-4 relative or 1e-9 absolute.
Missing reference, unavailable AF, missing overlap or instability is inconclusive.
Positive error over zero exceeds the limit, zero over zero is neutral. Neither
has a percent value. A single Studio run is useful for inspection only.

## Frozen result

[Protocol](freeze.md) · [360 observations](measures.csv) · [results and intervals](results.json)

24 previously unused 1K Poly Haven materials, 72 screening paths and 288 separate
evaluation paths, four per motion class per material. No reversed duplicates.
One pass on software Chromium WebGL 2 using the 2.4 pairs and locked poses.
The later production repeat gate is separate. Means below average path RMSEs
and gains compare their sums. Failures count paths with either error >1% above single.

| Selection | Radial materials | Mean highlight | Mean temporal | Failed paths |
|---|---:|---:|---:|---:|
| Single auto | 0/24 | 0.0118661 | 0.0096654 | 0 |
| 2.4 guarded | 9/24 | 0.0116447 | 0.0096154 | 9 |
| Project veto | 0/24 | 0.0118661 | 0.0096654 | 0 |
| Forced radial | 24/24 | 0.0114029 | 0.0095142 | 17 |

The 9 guarded failures were all light-only paths on different materials, with
up to 26.35% temporal regression. The locked veto returned 9/9 radial choices
to single (37.5% of all materials). Against guarded it increased highlight error
1.90% (95% material bootstrap interval 0.68–3.51%) and temporal error 0.52%
(0.15–1.15%). **No superiority.** Stop this line of automatic selection.
Do not retune on these materials. Keep explicit diagnostics, review and manual selection.

To reproduce, stage PNGs matching [the manifest](../../bench/validation26.txt).
For each material provide `bakes/NAME/{auto,radial}.ktx2`, `auto.json` and
`guarded.json` using 2.4 `--method auto --max-layers 1`, `--method radial`
and `--method guarded` with `--json`. Use a fresh output folder.

```sh
python bench/motion_replay.py bGlint.html bakes replay --chromium /path/to/chromium
python bench/motion_report.py --extract replay --out new.csv
python bench/motion_report.py
```

Compare new.csv with measures.csv. To regenerate the intervals from the checked-in
CSV run `python bench/motion_report.py --write` with NumPy. Seed 202628 samples
10,000 blocks of 24 materials with replacement. Each draw preserves all paths of
each sampled material. [Regression evidence for the original cohort](../v25).

For a fresh cross-check with 2.8, the following helper verifies pinned images
and prepares the CLI layout pairs and batch metadata. The optional download is
the only network step. Omit it if the inputs are already local. Replace `new`
with `old` in a separate folder to prepare the 2.5 regression runs.

```sh
python bench/prepare_motion.py new inputs inputs/jobs.json --download --cli build/bglint --bakes bakes
python bench/motion_replay.py bGlint.html bakes replay --chromium /path/to/chromium
python bench/motion_report.py --extract replay --out new.csv
```

The single-layer and radial mip payloads should agree with the 2.4 controls on
the same toolchain. The KTX writer version and the browser implementation can
differ. Always compare the actual metrics and keep the frozen evidence.

## Production exercise

Both [ambientCG](../../bench/ambient23.txt) and [Poly Haven](../../bench/polyhaven23.txt)
were rerun with **50 guarded jobs each**, each emitting its own comparison file.
This replaces the mixed-method timing workload only for this exercise.
Every job ran at 1K. Four concurrent jobs each used one CPU worker.
[Raw import table](imports.csv). No wrong payload, missed rebuild or extra
rebuild in either collection. The clean oracle rebuilt the final set plus the
11 original pairs that were edited, allowing independent comparison at every
stage. Each pair's two complete files were checked. After truncating an input
file the failed import published nothing and the previous directory still matched.

| Suite | Cold, 50 jobs | Edit 1 | Edit 10 | Failed, retained last |
|---|---:|---:|---:|---:|
| ambientCG | 199.38 s | 10.94 s | 50.60 s | 1.64 s |
| Poly Haven | 280.26 s | 20.65 s | 67.93 s | 1.22 s |

One separate [4096×4096 procedural tile](4k.json) used two CPU workers and a
5000 MiB batch budget. The guarded computation took 153.87 s, 157.57 s with
I/O and batch overhead. Both layouts were exported. Two independent passes
on each of the three example tracks agreed. The tile stayed conventional.
Timing includes host contention from concurrent tests. This is a workload
record, not a throughput promise. Bakes and paired review used 2.6 with
SwiftShader for the screen tests. A review pass restarts each path without TAA.

```sh
python bench/production.py build/bglint assets workload --paired
python bench/verify_imports.py workload bGlint.html --chromium /path/to/chromium
```

Supply the listed images locally, or add `--download` to the first command to
fetch missing CC0 files. Use a fresh work directory and allow several GiB.
The CLI command tests the batch runner independently. The second command
reads the resulting directories without calling the baker. Reject any missing
or extra work, altered cached checks, or inconclusive comparisons.

[Repeated motion checks](motion.csv) cover one 12-frame camera path per
material at 1× AF, 64 samples and two passes, with TAA off. For each suite
the cold review measured 50 jobs. After edits it remeasured exactly 1
and 10. Changing only yaw by 0.09 radians remeasured all 50 with **zero**
bakes. The next unchanged run reused all 50. There were no incorrect hits,
missed checks or inconclusive readings. These are tests of invalidation
and reproducibility. They do not enlarge the independent research sample.

| Suite | Original camera, passed | Changed camera, passed |
|---|---:|---:|
| ambientCG | 49/50 | 48/50 |
| Poly Haven | 50/50 | 49/50 |

The gate with no override blocked the Bricks004 comparison, including when
its check came from the cache. An explicit conventional override retained
the failure in the report and published glintSingle. The table records
2.6 runs before the cache transfer optimization. In a separate 2.8 exercise,
the verifier still checked both files and queried the current WebGL device
on hits. It skipped later uploads for fully cached jobs. Damaging the middle
record of three caused only that record to be remeasured. Its fresh digest
matched the cold run and all three manually selected files matched the
original conventional textures byte for byte. No speedup is inferred.
