"""Generate a repeatable procedural test tile with fine grooves and wavy bands."""
import math
from pathlib import Path
import struct
import zlib

N = 128


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def write(name, channels, pixels):
    mode = {1: 0, 3: 2}[channels]
    rows = b"".join(b"\0" + pixels[i:i+channels*N] for i in range(0, len(pixels), channels*N))
    content = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">2I5B", N, N, 8, mode, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    Path(__file__).with_name(name).write_bytes(content)


normals, roughness = bytearray(), bytearray()
for y in range(N):
    for x in range(N):
        u, v = math.tau*x/N, math.tau*y/N
        phase = 26*u + 3*math.sin(4*v)
        dx = .21*math.cos(phase) + .12*math.cos(9*u - 23*v)
        dy = .21*math.cos(phase)*12/26*math.cos(4*v) - .12*23/9*math.cos(9*u - 23*v)
        inv = 1 / math.sqrt(1 + dx*dx + dy*dy)
        normals.extend(round(127.5*(1 + c*inv)) for c in (-dx, -dy, 1))
        roughness.append(round(255*(.37 + .18*math.cos(3*u + 2*v))))
write("normal.png", 3, normals)
write("roughness.png", 1, roughness)
