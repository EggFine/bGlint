"""Execute WGSL with wgpu-native. Usage: python tests/webgpu.py build/bglint_ellipse_tests"""

import math
from array import array
from pathlib import Path
import struct
import subprocess
import sys

import wgpu

root = Path(__file__).resolve().parents[1]
library = (root / "shaders/bglint.wgsl").read_text()
rows = subprocess.check_output([sys.argv[1], "--reference"], text=True).splitlines()
data = [list(map(float, row.split())) for row in rows]
probes, reference = data[:1024], data[1024:]
assert all(len(row) == 17 for row in probes)
device = wgpu.gpu.request_adapter_sync().request_device_sync()
print(device.adapter.info)
U = wgpu.BufferUsage


def buffer(data, usage=U.STORAGE):
    return device.create_buffer_with_data(data=data, usage=usage)


def dispatch(shader, entry, buffers, x, y=1):
    module = device.create_shader_module(code=library + "\n" + shader)
    pipeline = device.create_compute_pipeline(
        layout="auto", compute={"module": module, "entry_point": entry}
    )
    group = device.create_bind_group(
        layout=pipeline.get_bind_group_layout(0),
        entries=[
            {"binding": i, "resource": {"buffer": b}} for i, b in enumerate(buffers)
        ],
    )
    commands = device.create_command_encoder()
    compute = commands.begin_compute_pass()
    compute.set_pipeline(pipeline)
    compute.set_bind_group(0, group)
    compute.dispatch_workgroups(x, y)
    compute.end()
    device.queue.submit([commands.finish()])


def unpack(buf):
    return list(device.queue.read_buffer(buf).cast("f"))


shader = """
@group(0) @binding(0) var<storage,read> p:array<vec4f>;
@group(0) @binding(1) var<storage,read_write> r:array<f32>;
@compute @workgroup_size(64)
fn shade(@builtin(global_invocation_id) id:vec3u) {
    let i=4u*id.x;
    r[id.x]=glintEvaluateEllipse(p[i], p[i+1u].xy, normalize(p[i+2u].xyz), normalize(p[i+3u].xyz));
}
"""
src = buffer(array("f", (v for row in probes for v in row[:16])))
out = device.create_buffer(size=4 * len(probes), usage=U.STORAGE | U.COPY_SRC)
dispatch(shader, "shade", [src, out], 16)
errors = [abs(math.log1p(p[-1]) - math.log1p(x)) for p, x in zip(probes, unpack(out))]
print(len(errors), "ellipse probes, max log difference", max(errors))
assert len(errors) == 1024 and all(e < 0.0005 for e in errors)

shader = (root / "shaders/reduce.wgsl").read_text()
w, h = 32, 8
start = w * h
src = buffer(array("f", (v for row in reference[:start] for v in row)))
peak = 0
while w * h > 1:
    grid = buffer(struct.pack("<4I", w, h, 1, 0), U.UNIFORM)
    w, h = max(1, w // 2), max(1, h // 2)
    means = device.create_buffer(size=16 * w * h, usage=U.STORAGE)
    texels = device.create_buffer(size=16 * w * h, usage=U.STORAGE | U.COPY_SRC)
    dispatch(shader, "glintReduce", [src, means, texels, grid], (w + 7) // 8, (h + 7) // 8)
    expected = [v for row in reference[start : start + w * h] for v in row]
    diff = [abs(x - y) for x, y in zip(unpack(texels), expected)]
    assert len(diff) == w * h * 4 and all(e < 1 / 255 for e in diff)
    peak = max(peak, max(diff))
    start += w * h
    src = means
assert start == len(reference)
print("32x8 vMF chain, max absolute difference", peak)
