# Device validation

Hardware acceptance is **pending**. A physical integrated GPU and a physical discrete
GPU must be measured separately. A software timing query, a CPU sync interval or
a device label on its own cannot meet either requirement. No policy changes.

## Run locally

Use Python 3.10+ with Playwright, Pillow, psutil, local Chromium and KTX tools.
Stage the six CC0 PNGs in one folder beside [device-controls.json](../../examples/device-controls.json).
Names and SHA-256 values are in [unseen](../../bench/unseen.txt),
[angles](../../bench/angles.txt) and [validation21](../../bench/validation21.txt).
The offline Studio package includes them under examples. The source build below
uses the CPU CLI and the optional Vulkan CLI from a Vulkan-enabled build.
Use fresh output paths. Select the actual browser adapter in the OS first.

```sh
python bench/device_matrix.py bGlint.html examples preflight --check-only
python tools/bglint_batch.py examples/device-controls.json --cli build/bglint --out controls
python bench/device_matrix.py bGlint.html examples matrix --pairs controls --chromium "$CHROME" --device-class integrated --power "$POWER" --driver "$DRIVER"
python tools/runtime.py viewer.html
python tests/runtime.py viewer.html build/bglint --chromium "$CHROME" --hardware integrated --evidence islands.json
python bench/compute.py build/bglint_vk cost --cpu build/bglint --device 0
```

Check the reported device, OS and driver. Match the WebGL renderer and the
Vulkan device using the host's adapter inventory. Only after confirming that both
runs used the same physical adapter, assemble a local report.

```sh
python bench/device_report.py matrix islands.json cost/vk.csv integrated.json --device-class integrated --same-adapter
```

Repeat in a new folder with `discrete` and the correct device index. A selected
mesh subset must be declared with `--mesh` on both matrix and report commands.
Record the tested meshes with the results. A plane run says nothing about a
bottle. Raw reports identify the host environment. Review them before sharing.

## Checks and decision

* rocks_ground_01 exercises the conventional branch, stacked_stone_wall the
  radial branch. Both move the camera. concrete_block_wall_02 holds the camera
  fixed and sweeps the light from −148° to 32°. Each uses conventional vs
  itself, forced radial and the actual guarded decision. Each role uses ≥3
  independent browser launches, each with 4 warm-up and 24 measured pairs in
  alternating draw order. Same 960×540 direct pass, 4× AF, no TAA or sky.
* Group only matching inputs, paths, bake identity, Studio build and device
  conditions. Reject duplicates, invalid/disjoint measurements and inconsistent
  roles. Compare ratios of the pooled medians and nearest-rank P95 values.
  Guarded targets are ≤5% and ≤10% overhead. Use the worst absolute self-comparison
  offset across launches as the noise estimate. Split budget decisions or noise
  spanning zero or a limit are inconclusive. By default repeat all three roles
  three more times for an uncertain group. Retain all rounds. Leave unresolved
  and over-budget devices on manual selection.
* Test both island edges in eight orientations through the highest LOD with
  native 4× AF. Also exercise the explicit 8-tap helper, including over-range
  LOD, and all five uncompressed layouts. Keep 4K and 8K host bake, Vulkan
  dispatch and synchronization times separate. Dispatch and wait can overlap.
  These compute tests cover box, vMF and hierarchical only. They cannot stand
  in for guarded baking or frame draw cost.
* `--software-test` on the matrix command uses isolated SwiftShader launches.
  Omit `--hardware` on the runtime command and use `--device-class software`
  on the report command. These records never enter physical budget groups.
