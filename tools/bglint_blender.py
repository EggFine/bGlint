"""Import a bGlint RGBA8 KTX2 mip as a self-contained Blender 4.x material.

Use load_material() from a Blender tool or run in background for a .blend asset.
Principled BSDF approximates the response. Preserve the original KTX2 for runtime.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
import struct
import sys


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def from_batch(report, asset):
    # Only the selected local KTX2 is read. No paths from the manifest are followed.
    if not re.fullmatch(r"[A-Za-z0-9_-]+", asset):
        raise ValueError("Invalid asset name")
    data = json.loads(Path(report).read_bytes())
    if data["schema"] != 1:
        raise ValueError("Expected a batch report")
    matches = [j for j in data["jobs"] if j["name"] == asset]
    if len(matches) != 1:
        raise ValueError("Select a unique batch asset")
    path = Path(report).parent / (asset + ".ktx2")
    meta = matches[0]["outputs"][path.name]
    if (
        path.is_symlink()
        or path.stat().st_size != meta["bytes"]
        or digest(path) != meta["sha256"]
    ):
        raise ValueError("Batch output changed")
    return path


def read_mip(path, mip, *, peak_preview=False):
    with Path(path).open("rb") as f:
        header = f.read(80)
        if len(header) != 80 or not header.startswith(b"\xabKTX 20\xbb\r\n\x1a\n"):
            raise ValueError("Expected KTX2")
        fmt, unit, w, h, depth, layers, faces, count, compression = struct.unpack_from(
            "<9I", header, 12
        )
        if (
            fmt != 37
            or unit != 1
            or depth
            or faces != 1
            or layers not in (0, 2)
            or compression
            or not 0 < w * h <= 8192**2
            or count > max(w, h).bit_length()
            or not 0 <= mip < count
        ):
            raise ValueError(
                "Expected an existing mip of an uncompressed bGlint RGBA8 texture"
            )
        w, h = max(1, w >> mip), max(1, h >> mip)
        if w * h > 2048**2:
            raise ValueError(
                "Choose a coarser mip for the preview (at most 4,194,304 pixels)"
            )
        kv, length = struct.unpack_from("<II", header, 56)
        if not 4 < length <= 4096 or kv < 80 + 24 * count:
            raise ValueError("Expected bGlint metadata")
        f.seek(kv)
        tag = f.read(length)
        if len(tag) != length or not tag[4:].startswith(b"KTXwriter\0bGlint "):
            raise ValueError("Unknown KTX2 producer")
        length_field = struct.unpack_from("<I", tag)[0]
        if (
            length_field < 2
            or (length_field + 3) // 4 * 4 + 4 != length
            or any(tag[3 + length_field :])
            or not re.fullmatch(
                rb"KTXwriter\0bGlint \d+\.\d+\.\d+(?: \([a-z0-9-]+\))?",
                tag[4 : 3 + length_field],
            )
        ):
            raise ValueError("Malformed writer tag")
        if layers == 2 and b"(ellipse-xyz-r-q-v1)" in tag and b"(dual-" not in tag:
            layout = "ellipse"
        elif (
            layers == 2 and b"(dual-xy-r-weight-v1)" in tag and b"(ellipse-" not in tag
        ):
            layout = "dual"
        elif not layers and peak_preview and b"(radial-xyz-peak-v1)" in tag:
            layout = "radial"
        elif not layers and peak_preview and b"(directional-xy-tail-peak-v1)" in tag:
            layout = "directional"
        elif not layers and (b"(" not in tag[4:] or b"(clamp-xyz-r-v1)" in tag):
            layout = "single"
        else:
            raise ValueError(
                "Unsupported shader layout. Use the corresponding runtime shader."
            )
        f.seek(80 + 24 * mip)
        offset, size, raw = struct.unpack("<3Q", f.read(24))
        if (
            offset < kv + length
            or offset % 4
            or size != raw
            or size != 4 * w * h * (layers or 1)
        ):
            raise ValueError("Invalid level range")
        f.seek(offset)
        data = f.read(size)
        if len(data) != size:
            raise ValueError("Truncated level")
        return layout, w, h, data, b"(clamp-" in tag


def load_material(path, mip=0, *, peak_preview=False):
    import bpy
    import numpy as np

    layout, w, h, data, clamp = read_mip(path, mip, peak_preview=peak_preview)
    planes = (
        np.frombuffer(data, dtype=np.uint8)
        .reshape(-1, h, w, 4)[:, ::-1]
        .astype(np.float32)
        / 255
    )
    if layout in ("radial", "directional"):
        # Only the peak is representable in a Principled node. Preserve alpha.
        v = planes[0, :, :, :3] * 2 - 1
        if layout == "directional":
            v[:, :, 2] = np.sqrt(np.maximum(0, 1 - np.sum(v[:, :, :2] ** 2, axis=2)))
        planes[0, :, :, :3] = 0.5 + 0.5 * v / np.maximum(
            1.0e-8, np.linalg.norm(v, axis=2, keepdims=True)
        )
    name = f"{Path(path).stem} · {layout} · LOD {mip}"
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat["bGlint_layout"] = layout
    mat["bGlint_mip"] = mip
    mat["bGlint_file"] = Path(path).name
    mat["bGlint_sha256"] = digest(path)
    mat["bGlint_preview"] = (
        "peak only"
        if layout in ("radial", "directional")
        else "Principled approximation"
    )
    nodes = mat.node_tree.nodes
    nodes.clear()
    link = mat.node_tree.links.new

    def node(kind, x, y):
        n = nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        return n

    def texture(label, values, y):
        img = bpy.data.images.new(
            name + " " + label, w, h, alpha=True, float_buffer=True
        )
        img.colorspace_settings.name = "Non-Color"
        img.alpha_mode = "CHANNEL_PACKED"
        img.pixels.foreach_set(np.ascontiguousarray(values).ravel())
        img.update()
        img.pack()
        tex = node("TexImage", -770, y)
        tex.label = label
        tex.image = img
        tex.extension = "EXTEND" if clamp else "REPEAT"
        return tex.outputs

    def lobe(p, y):
        tex = texture("Normal + roughness", p, y)
        normal = node("NormalMap", -420, y)
        link(tex["Color"], normal.inputs["Color"])
        bsdf = node("BsdfPrincipled", -150, y)
        bsdf.inputs["Base Color"].default_value = (0.36, 0.44, 0.53, 1)
        bsdf.inputs["Metallic"].default_value = 0.85
        link(normal.outputs[0], bsdf.inputs["Normal"])
        link(tex["Alpha"], bsdf.inputs["Roughness"])
        return bsdf

    if layout == "dual":
        mix = node("MixShader", 230, 0)
        for i, plane in enumerate(planes):
            material = plane.copy()
            xy = plane[:, :, :2] * 2 - 1
            material[:, :, 3] = plane[:, :, 2]
            material[:, :, 2] = 0.5 + 0.5 * np.sqrt(
                np.maximum(0, 1 - (xy * xy).sum(axis=2))
            )
            link(lobe(material, -690 * i).outputs[0], mix.inputs[i + 1])
        weights = texture("Second lobe weight", planes[1], -1380)
        link(weights["Alpha"], mix.inputs[0])
        final = mix
    else:
        final = lobe(planes[0], 0)
        if layout == "ellipse":
            # Principled uses a bounded aspect. Decode the double-angle field
            # before conversion to Blender's turns and anisotropy parameter.
            x, y = [(planes[1, :, :, i] * 255 - 128) / 127 for i in (0, 1)]
            s = np.minimum(1, np.sqrt(x * x + y * y))
            q = np.zeros_like(planes[1])
            q[:, :, 0] = np.minimum(1, (1 - 3 ** (-2 * s)) / 0.9)
            q[:, :, 1] = (np.arctan2(y, x) / (4 * np.pi)) % 0.5
            q[:, :, 3] = 1
            extra = texture("Approximate anisotropy + rotation", q, -440)
            sep = node("SeparateColor", -430, -440)
            link(extra["Color"], sep.inputs[0])
            link(sep.outputs[0], final.inputs["Anisotropic"])
            link(sep.outputs[1], final.inputs["Anisotropic Rotation"])
            tangent = node("Tangent", -430, -740)
            tangent.direction_type = "UV_MAP"
            link(tangent.outputs[0], final.inputs["Tangent"])
    link(final.outputs[0], node("OutputMaterial", 500, 0).inputs["Surface"])
    return mat


def main():
    import bpy
    from mathutils import Vector

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument(
        "--asset", help="Select a verified job when input is a batch report.json"
    )
    p.add_argument(
        "--peak-preview",
        action="store_true",
        help="Allow angular layouts as a peak-only approximation",
    )
    p.add_argument("--mip", type=int, default=0)
    p.add_argument("--blend", type=Path, required=True)
    p.add_argument("--preview", type=Path)
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Run the asset builder in background with --factory-startup")
    for path, ext in [(args.blend, ".blend"), (args.preview, ".png")]:
        if path and (path.suffix.lower() != ext or path.exists() or path.is_symlink()):
            raise ValueError(f"Choose a new {ext} file")
    path = from_batch(args.input, args.asset) if args.asset is not None else args.input
    mat = load_material(path, args.mip, peak_preview=args.peak_preview)
    mat.asset_mark()
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48)
    ball = bpy.context.object
    ball.data.materials.append(mat)
    bpy.ops.object.shade_smooth()

    def aim(obj):
        obj.rotation_euler = (-Vector(obj.location)).to_track_quat("-Z", "Y").to_euler()

    bpy.ops.object.camera_add(location=(0, -4, 0.58))
    scene.camera = bpy.context.object
    aim(scene.camera)
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.045, 0.052, 0.07)
    for location, energy, color, size in [
        ((-3, -3, 4), 800, (1, 0.85, 0.7), 2.6),
        ((2, 1, 1), 480, (0.45, 0.7, 1), 1.7),
    ]:
        bpy.ops.object.light_add(type="AREA", location=location)
        light = bpy.context.object
        light.data.energy = energy
        light.data.color = color
        light.data.shape = "RECTANGLE"
        light.data.size = size
        light.data.size_y = 0.48
        aim(light)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(args.blend.resolve())
    ):
        raise RuntimeError("Could not write blend file")
    if args.preview:
        scene.render.filepath = str(args.preview.resolve())
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Could not render preview")


if __name__ == "__main__":
    main()
