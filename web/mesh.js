// Interleaved position, normal, tangent (including handedness), UV.
function sceneMesh(name) {
    const vertices = [],
        elements = [];
    if (name === "bottle") {
        // Original CC0 Microsoft Water Bottle glTF buffer. Fixed accessors
        // and topology, checked by digest at build time. No external requests.
        const bytes = fromBase64(assets.bottle);
        const uv = new Float32Array(bytes.buffer, 0, 2549 * 2);
        const n = new Float32Array(bytes.buffer, 20392, 2549 * 3);
        const t = new Float32Array(bytes.buffer, 50980, 2549 * 4);
        const p = new Float32Array(bytes.buffer, 91764, 2549 * 3);
        for (let i = 0; i < 2549; ++i) {
            vertices.push(
                7.5 * p[3 * i],
                7.5 * p[3 * i + 1],
                7.5 * p[3 * i + 2],
                n[3 * i],
                n[3 * i + 1],
                n[3 * i + 2],
                t[4 * i],
                t[4 * i + 1],
                t[4 * i + 2],
                t[4 * i + 3],
                uv[2 * i],
                uv[2 * i + 1],
            );
        }
        return {
            vertices: new Float32Array(vertices),
            indices: new Uint16Array(bytes.buffer, 122352, 13530),
        };
    }
    const plane = name === "plane";
    const nu = plane ? 1 : 160,
        nv = plane ? 1 : 80;
    for (let j = 0; j <= nv; ++j) {
        for (let i = 0; i <= nu; ++i) {
            const u = i / nu,
                v = j / nv;
            if (plane) {
                vertices.push(5 * u - 2.5, 0, 2.5 - 5 * v, 0, 1, 0, 1, 0, 0, 1, u, v);
            } else if (name === "sphere") {
                // UV sphere with a split seam and stable tangents even at the poles.
                const a = 2 * Math.PI * u, b = Math.PI * (v - 0.5);
                const x = Math.cos(a), y = Math.sin(a), c = Math.cos(b), s = Math.sin(b);
                vertices.push(c*x, c*y, s, c*x, c*y, s, -y, x, 0, 1, u, v);
            } else {
                const a = 2 * Math.PI * u,
                    b = 2 * Math.PI * v;
                const x = Math.cos(a),
                    y = Math.sin(a),
                    c = Math.cos(b),
                    s = Math.sin(b);
                const radius = 0.75 + 0.32 * c;
                vertices.push(x * radius, y * radius, 0.32 * s, c * x, c * y, s, -y, x, 0, 1, 3 * u, v);
            }
            if (i && j) {
                const d = j * (nu + 1) + i,
                    a = d - nu - 2;
                elements.push(a, a + 1, d, a, d, d - 1);
            }
        }
    }
    return { vertices: new Float32Array(vertices), indices: new Uint16Array(elements) };
}
