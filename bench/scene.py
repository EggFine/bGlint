"""Single-triangle, two-image glTF fixture shared by the tests and benchmark."""
import json
import struct
from pathlib import Path


def fixture():
    return {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                                    "material": 0}]}],
        "images": [{"uri": "normal.png"}, {"uri": "mr.png"}],
        "textures": [{"source": 0}, {"source": 1}],
        "materials": [{"normalTexture": {"index": 0},
                       "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": 1}},
                       "occlusionTexture": {"index": 1}}],
        "buffers": [{"uri": "triangle.bin", "byteLength": 60}],
        "bufferViews": [{"buffer": 0, "byteLength": 36},
                        {"buffer": 0, "byteOffset": 36, "byteLength": 24}],
        "accessors": [{"bufferView": 0, "type": "VEC3", "componentType": 5126, "count": 3,
                       "min": [0, 0, 0], "max": [1, 1, 0]},
                      {"bufferView": 1, "type": "VEC2", "componentType": 5126, "count": 3}],
    }


def write(folder: Path, scene):
    (folder / "triangle.bin").write_bytes(struct.pack("<15f", 0, 0, 0, 1, 0, 0, 0, 1, 0,
                                                      0, 0, 1, 0, 0, 1))
    path = folder / "material.gltf"
    path.write_text(json.dumps(scene), encoding="utf-8")
    return path
