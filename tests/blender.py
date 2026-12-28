"""Re-open a saved background asset and check that it is independent of the inputs."""

import sys
import bpy

layout = sys.argv[-1]
ball = next(o for o in bpy.context.scene.objects if o.type == "MESH")
mat = ball.active_material
assert mat["bGlint_layout"] == layout and mat["bGlint_mip"] == 1
assert mat.asset_data
nodes = mat.node_tree.nodes
images = [n.image for n in nodes if n.type == "TEX_IMAGE"]
assert len(images) == dict(single=1, dual=3, ellipse=2)[layout]
for img in images:
    assert img.packed_file and img.colorspace_settings.name == "Non-Color"
    assert img.alpha_mode == "CHANNEL_PACKED"
    assert list(img.size) == [64, 64]
    assert max(img.pixels[:4]) > 0
assert next(n for n in nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"].is_linked
assert sum(n.type == "BSDF_PRINCIPLED" for n in nodes) == (2 if layout == "dual" else 1)
print("Validated", layout, len(images), "packed images")
