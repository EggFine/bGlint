# Optional Vulkan compute

Requires Vulkan 1.0 headers, loader, a compute queue, host-visible coherent memory,
Python 3 and glslangValidator. Shaders are compiled during the build and embedded.
The normal CPU build has no Vulkan dependency.

```sh
cmake -S . -B vk -DCMAKE_BUILD_TYPE=Release -DBGLINT_VULKAN=ON
cmake --build vk --config Release
ctest --test-dir vk -C Release -R vulkan --output-on-failure
vk/bglint_vk examples/normal.png examples/roughness.png out.ktx2 hierarchical
python bench/compute.py vk/bglint_vk new-directory
```

The last command requires Pillow, psutil, the Khronos ktx executable and about
1 GiB of free storage. An optional final CLI argument selects a physical-device
index. The JSON records the selected device, driver, software flag, and wall
time inside bake including host work and synchronization. It excludes startup,
PNG decode, pipeline creation and KTX output. The benchmark also times the
entire command and polls host RSS every 10 ms. See [raw data](v2/vulkan.csv).
SwiftShader runs on CPUs. These measurements do not establish hardware speedup.

The CLI accepts linear +Y normal RGB, roughness R and power-of-two dimensions
through 8192 per axis. All three methods emit a standard single RGBA8 mip chain.
Box and vMF are tested to one byte against the CPU. Hierarchical fits the response
of four children per level and accumulates approximation error at coarse levels.
Use the CPU for the original full-resolution fit, guarded selection, BC and NPOT.
Failure returns an error. No implicit backend substitution is performed.

In C++ link bGlint::vulkan, include bglint/vulkan.hpp, reuse a VulkanBaker
per queue and serialize its calls. The implementation processes bounded strips
and keeps the complete chain in host memory. The independent shade entry point
executes the production anisotropic GLSL function on material/view/light triples.

## WebGPU

[WGSL](../shaders/bglint.wgsl) exposes glintEvaluateEllipse and glintEllipseLod
for the two-layer RGBA8 texture. Append [reduce.wgsl](../shaders/reduce.wgsl) for
box or vMF compute on power-of-two images. Bind row-major signed unit XYZ and
roughness as vec4f at 0, the next raw means and cooked result as two distinct
storage buffers at 1 and 2, and (width, height, vmf flag, 0) as four u32s at 3.
Each output dimension is max(1, size / 2). Feed the raw means into the next
dispatch. Respect the device's maximum buffer and binding sizes.

```sh
python -m pip install wgpu==0.33.0
python tests/webgpu.py build/bglint_ellipse_tests
```

This runs real WGSL dispatches under wgpu-native. On SwiftShader the maximum
log response difference for 1,024 probes against CPU double precision was
0.000277. The 32 × 8 vMF chain differed by at most 1.2e-7 in float channels.
The WGSL path is a reference integration. Studio continues to use WebGL 2 and
the Vulkan CLI is separate.
