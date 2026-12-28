# From source PNGs to a running shader

[ambientCG](https://ambientcg.com/license) and [Poly Haven](https://polyhaven.com/license)
provide CC0 texture data. Each independently sourced collection has 50 unique
1K normal and roughness pairs. The manifests pin the original URL, exact ZIP
member where applicable and SHA-256 of each PNG. No team use is inferred.
Some Poly Haven assets occur in historical research. None of these workloads
is used to tune a selection rule.

## Import and rollback

| Collection | First 50 | Replace one | Replace ten more | Failed import |
|---|---:|---:|---:|---:|
| ambientCG | 33.225 s | 1.366 s | 2.851 s | 0.392 s |
| Poly Haven | 33.203 s | 1.501 s | 1.951 s | 1.222 s |

[Raw measurements](imports.csv) are one shared Linux run per phase, including
process startup and hashing, excluding downloads, external validation and the
clean oracle. Four workers, one thread per job. Each manifest exercises 23 box,
23 vMF, one ellipse, one dual, one guarded and one radial bake. These are
workflow timings, not estimates for an all-guarded batch. Edits replace existing
roughness files with different real PNGs at the same paths. Rebuild counts were
50 → 1 → 10 in both collections. The expected sets matched exactly.
Every edited output matched a clean bake. Unchanged jobs matched the corresponding
earlier or clean output. No incorrect reuse, missed or excess rebuilds.
A truncated PNG after preflight caused a nonzero exit and no published
destination. The previous 50 hashes still matched for both runs.

## Runtime and Blender

Generate an independent local HTML viewer with
`python tools/runtime.py viewer.html`. Open it and select a bGlint RGBA8 KTX2.
Its reader validates the writer layout, DFD, every mip offset and channel count.
It sets the correct wrap mode, array depth, linear UNORM format and maximum
available LOD, then draws with the shipped GLSL. The slider includes fractional
levels. Atlas preview uses one tap. Compressed or third-party KTX2 files are
outside this reader's profile.

* [100 readbacks](runtime.csv) verified all 581,610,016 bytes across 1,144
  layer-levels on WebGL 2 SwiftShader, including the two independent array planes.
  Channel, descriptor, tag and offset mutations were rejected.
* 352 two-island checks cover bilinear line sampling with eight taps through
  LOD 4 and beyond, plus native 4× AF through LOD 4 in eight directions. No
  edge leaked by more than one byte. Native AF depends on the implementation.
  Only the bounded sampler with matching padding has a defined support.
* Metal007 and painted_brick each matched an independent dual-lobe GGX calculation
  at the center in 164 comparisons, four lighting angles and quarter-level
  increments through LOD 10. Maximum difference was zero display code values
  after tone mapping and 8-bit rounding. This checks decoding and interpolation,
  not the fit against the original field.
* [Ten Blender 4.3.2 assets](assets.csv) were saved and reopened with packed
  128×128 Non-Color images at LOD 3. Each keeps the original KTX2 filename,
  SHA-256 and preview type. Angular peak previews require explicit opt-in.
  A Principled node cannot reproduce the complete runtime response.

## Reproduce

Use a release CLI, Python 3.11+, curl, KTX tools, Chromium, Playwright and Blender.
Only the first command needs network if the input directory is empty.

```sh
python bench/production.py build/bglint inputs work --download
python tools/runtime.py viewer.html
python tests/runtime.py viewer.html build/bglint --production work --csv runtime.csv
python tests/blender_batch.py work reopened
blender -b --factory-startup --python-exit-code 1 -P tools/bglint_blender.py -- work/ambient23/ten/report.json --asset PavingStones007 --peak-preview --mip 3 --blend pavers.blend
```

The [six HDR panoramas](hdr.csv) were tested on two materials at 512 and 4096
samples. Use `python bench/environment_select.py build/bglint_ibl panoramas hdr.csv --expanded`.
Download each pinned CC0 panorama from
`https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/NAME_1k.hdr` as NAME.hdr,
using the names and SHA-256 values in that script. At 4096 samples nine pairs
kept the conventional layout, two selected radial and one ellipse. At 512 samples
five picked radial. Validation cameras can veto a choice, so these are decision
diagnostics and sensitive to integration noise. No default changes.
