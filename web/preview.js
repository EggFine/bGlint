// Preview only bGlint's own uncompressed RGBA8 outputs. The CPU evaluator
// works without WebGL and reads the exact files offered for download.
const el = (id) => document.getElementById(id);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, hi));
function parseKTX(data, count, pixelLimit = 4194304) {
    const view = new DataView(data);
    const get = (i) => view.getUint32(i, true);
    let w = get(20),
        h = get(24);
    if (
        get(12) !== 37 ||
        (get(32) || 1) !== count ||
        get(44) !== 0 ||
        !w ||
        !h ||
        w * h > pixelLimit ||
        get(40) !== 1 + Math.floor(Math.log2(Math.max(w, h)))
    )
        throw new Error("无法读取纹理布局。");
    const levels = [];
    for (let i = 0; i < get(40); i++) {
        const offset = get(80 + 24 * i);
        if (get(88 + 24 * i) !== 4 * w * h * count) throw new Error("纹理层级长度有误。");
        const pixels = new Uint8Array(data, offset, 4 * w * h * count);
        levels.push({ w, h, pixels, count });
        w = Math.max(1, w >> 1);
        h = Math.max(1, h >> 1);
    }
    return levels;
}

// Bilinear sampling at texel centers with repeat addressing. Scratch memory
// is constant even for a 2048² preview with a fractional LOD.
function bilinear(level, u, v, weight, out) {
    const { w, h, pixels, count } = level;
    const a = u * w - 0.5,
        b = v * h - 0.5,
        x = Math.floor(a),
        y = Math.floor(b),
        fx = a - x,
        fy = b - y;
    const x0 = (x + w) % w,
        x1 = (x + 1) % w,
        y0 = (y + h) % h,
        y1 = (y + 1) % h;
    for (let layer = 0; layer < count; layer++) {
        const off = 4 * layer * w * h,
            i = off + 4 * (y0 * w + x0),
            j = off + 4 * (y0 * w + x1);
        const k = off + 4 * (y1 * w + x0),
            m = off + 4 * (y1 * w + x1);
        for (let c = 0; c < 4; c++)
            out[4 * layer + c] +=
                weight *
                ((1 - fy) * ((1 - fx) * pixels[i + c] + fx * pixels[j + c]) +
                    fy * ((1 - fx) * pixels[k + c] + fx * pixels[m + c]));
    }
}
function grid(chain, lod) {
    const lo = Math.floor(lod),
        f = lod - lo,
        a = chain[lo];
    if (!f) return a;
    const b = chain[lo + 1];
    const size = (k) => Math.max(1, Math.round(a[k] ** (1 - f) * b[k] ** f));
    return { w: size("w"), h: size("h") };
}
function sampler(chain, lod, dim) {
    const lo = Math.floor(lod),
        f = lod - lo,
        a = chain[lo];
    if (!f) return (k, d) => shade(a, k, d);
    const b = chain[lo + 1],
        scratch = { w: 1, h: 1, count: a.count, pixels: new Float64Array(4 * a.count) };
    return (k, d) => {
        const u = ((k % dim.w) + 0.5) / dim.w,
            v = (Math.floor(k / dim.w) + 0.5) / dim.h;
        scratch.pixels.fill(0);
        bilinear(a, u, v, 1 - f, scratch.pixels);
        bilinear(b, u, v, f, scratch.pixels);
        return shade(scratch, 0, d);
    };
}
function direction(angle, view = 0) {
    const rad = (angle * Math.PI) / 180,
        phi = (view * Math.PI) / 180,
        half = (rad + phi) / 2;
    return {
        x: Math.sin(rad),
        z: Math.cos(rad),
        hx: Math.sin(half),
        hz: Math.cos(half),
        vx: Math.sin(phi),
        vz: Math.cos(phi),
    };
}
function response(p, i, dual, d) {
    let x = p[i] / 127.5 - 1;
    const y = p[i + 1] / 127.5 - 1;
    let z = dual ? Math.sqrt(Math.max(0, 1 - x * x - y * y)) : p[i + 2] / 127.5 - 1;
    const inv = 1 / Math.sqrt(x * x + y * y + z * z);
    x *= inv;
    z *= inv;
    const l = x * d.x + z * d.z,
        nv = x * d.vx + z * d.vz,
        h = Math.min(1, x * d.hx + z * d.hz);
    if (nv <= 0 || l <= 0 || h <= 0) return 0;
    const r = Math.max(0.075, p[i + (dual ? 2 : 3)] / 255);
    const a2 = r * r * r * r;
    const denom = 1 + (a2 - 1) * h * h;
    const g = l * Math.sqrt(nv * nv * (1 - a2) + a2) + nv * Math.sqrt(l * l * (1 - a2) + a2);
    return (0.5 * l * a2) / (Math.PI * denom * denom * g);
}
function shade(level, k, d) {
    const p = level.pixels;
    if (level.count === 1) return response(p, k * 4, false, d);
    const j = 4 * (level.w * level.h + k);
    return (p[4 * k + 3] * response(p, k * 4, true, d) + p[j + 3] * response(p, j, true, d)) / 255;
}

// Store exact area weights for one footprint. Cap only the interactive curve
// at 4096 stratified samples. The displayed RMSE always uses every texel.
function footprint(src, l, x, y) {
    const sx = src.w / l.w,
        sy = src.h / l.h,
        x0 = x * sx,
        y0 = y * sy;
    const x1 = Math.min(src.w, (x + 1) * sx),
        y1 = Math.min(src.h, (y + 1) * sy);
    const cells = [];
    const approximate = sx * sy > 4096;
    if (approximate) {
        const nx = Math.min(Math.ceil(sx), Math.max(64, Math.floor(4096 / Math.ceil(sy))));
        const ny = Math.max(1, Math.min(Math.ceil(sy), Math.floor(4096 / nx)));
        for (let j = 0; j < ny; j++)
            for (let i = 0; i < nx; i++) {
                // Fixed stratum centers can always hit the same side of an
                // alternating groove. Use an R2 sequence for the offsets.
                const k = j * nx + i + 1;
                const dx = (0.5 + k * 0.7548776662466927) % 1;
                const dy = (0.5 + k * 0.5698402909980532) % 1;
                const a = Math.floor(x0 + ((i + dx) * sx) / nx),
                    b = Math.floor(y0 + ((j + dy) * sy) / ny);
                cells.push([a + b * src.w, 1 / (nx * ny)]);
            }
    } else {
        for (let j = Math.floor(y0); j < y1; j++)
            for (let i = Math.floor(x0); i < x1; i++) {
                const area =
                    (Math.min(i + 1, x1) - Math.max(i, x0)) *
                    (Math.min(j + 1, y1) - Math.max(j, y0));
                cells.push([i + j * src.w, area / (sx * sy)]);
            }
    }
    return { cells, approximate };
}

function areaMeans(src, level, d) {
    const w = level.w,
        h = level.h,
        values = new Float64Array(w * h);
    const sx = src.w / w,
        sy = src.h / h;
    for (let y = 0; y < h; y++)
        for (let x = 0; x < w; x++) {
            let sum = 0;
            const x0 = x * sx,
                y0 = y * sy;
            const x1 = Math.min(src.w, (x + 1) * sx),
                y1 = Math.min(src.h, (y + 1) * sy);
            for (let j = Math.floor(y0); j < y1; j++) {
                const v = Math.min(j + 1, y1) - Math.max(j, y0);
                for (let i = Math.floor(x0); i < x1; i++) {
                    const u = Math.min(i + 1, x1) - Math.max(i, x0);
                    sum += u * v * shade(src, i + j * src.w, d);
                }
            }
            values[y * w + x] = sum / (sx * sy);
        }
    return values;
}

const Preview = (() => {
    let source, chains, charts, frame, dim, readers, lastLod, lastView;
    let pos = [0.5, 0.5],
        errorView = false,
        lastAngle;
    const area = [el("p0"), el("p1"), el("p2"), el("p3"), el("p4")];
    const plot = el("plot");
    function selection() {
        const w = dim.w,
            h = dim.h;
        return [clamp(Math.floor(pos[0] * w), 0, w - 1), clamp(Math.floor(pos[1] * h), 0, h - 1)];
    }
    function curves() {
        const [x, y] = selection(),
            k = y * dim.w + x;
        const { cells, approximate } = footprint(source, dim, x, y);
        charts = area.map(() => []);
        for (let angle = -55; angle <= 55; angle++) {
            const d = direction(angle, +el("view").value);
            let sum = 0;
            for (const [i, mass] of cells) sum += mass * shade(source, i, d);
            charts[0].push(Math.log1p(sum));
            readers.forEach((read, i) => charts[i + 1].push(Math.log1p(read(k, d))));
        }
        for (const marker of document.querySelectorAll(".view i")) {
            marker.style.left = (100 * (x + 0.5)) / dim.w + "%";
            marker.style.top = (100 * (y + 0.5)) / dim.h + "%";
        }
        el("where").textContent =
            "纹素 (" + x + ", " + y + ")" + (approximate ? " · 曲线近似" : "");
        draw();
    }
    function draw() {
        if (!charts) return;
        const scale = Math.min(3, window.devicePixelRatio || 1);
        const W = plot.clientWidth,
            H = plot.clientHeight;
        plot.width = Math.round(W * scale);
        plot.height = Math.round(H * scale);
        const ctx = plot.getContext("2d");
        ctx.scale(scale, scale);
        const max = Math.max(0.05, ...charts.flat()) * 1.1;
        const X = (i) => 42 + (i / 110) * (W - 61),
            Y = (v) => H - 26 - ((H - 36) * v) / max;
        ctx.font = "11px monospace";
        ctx.fillStyle = "#9da6ac";
        for (let i = 0; i <= 3; i++) {
            const val = (max * i) / 3,
                y = Y(val);
            ctx.textAlign = "right";
            ctx.fillText(val.toFixed(2), 34, y + 3);
            ctx.fillStyle = "#34393f";
            ctx.fillRect(42, y, W - 61, 1);
            ctx.fillStyle = "#9da6ac";
        }
        ctx.textAlign = "center";
        for (const a of [-50, -25, 0, 25, 50]) ctx.fillText(a + "°", X(a + 55), H - 5);
        const colors = ["#ffffff", "#ffab79", "#82d6ed", "#d0fa71", "#c8a2ff"];
        const cursor = +el("angle").value + 55;
        ctx.fillStyle = "#ffffff48";
        ctx.fillRect(X(cursor), 7, 1, H - 33);
        for (const j of [1, 2, 3, 4, 0]) {
            ctx.setLineDash(j === 0 ? [4, 5] : []);
            ctx.strokeStyle = colors[j];
            ctx.lineWidth = j === 0 ? 1.5 : 2.25;
            ctx.beginPath();
            charts[j].forEach((v, i) => ctx.lineTo(X(i), Y(v)));
            ctx.stroke();
            ctx.beginPath();
            ctx.arc(X(cursor), Y(charts[j][cursor]), j === 0 ? 2 : 3.7, 0, 2 * Math.PI);
            ctx.fillStyle = colors[j];
            ctx.fill();
        }
    }
    function evaluate() {
        const lod = +el("lod").value,
            angle = +el("angle").value;
        lastView = +el("view").value;
        const d = direction(angle, lastView);
        dim = grid(chains[0], lod);
        readers = chains.map((c) => sampler(c, lod, dim));
        lastAngle = angle;
        lastLod = lod;
        const n = dim.w * dim.h;
        frame = [areaMeans(source, dim, d)];
        for (let j = 0; j < chains.length; j++) {
            const values = new Float32Array(n),
                read = readers[j];
            let loss = 0;
            for (let i = 0; i < n; i++) {
                const v = read(i, d);
                values[i] = v;
                loss += (Math.log1p(v) - Math.log1p(frame[0][i])) ** 2;
            }
            frame.push(values);
            el("score" + j).textContent = Math.sqrt(loss / n).toFixed(4);
        }
        if (Number.isInteger(lod)) {
            let count = 0;
            const p = chains[2][lod].pixels;
            for (let i = 0; i < n; i++) {
                const a = i * 4,
                    b = a + n * 4;
                if (p[a] !== p[b] || p[a + 1] !== p[b + 1] || p[a + 2] !== p[b + 2]) count++;
            }
            el("split").textContent = "双峰占比 " + ((count * 100) / n).toFixed(1) + "%";
        } else {
            el("split").textContent =
                "三线性过滤 · LOD " + Math.floor(lod) + " → " + Math.ceil(lod);
        }
        el("refTag").textContent = dim.w + " × " + dim.h;
    }
    function paint() {
        const scale = 2 ** Number(el("gain").value);
        const w = dim.w,
            h = dim.h;
        area.forEach((canvas, j) => {
            // Limit display buffers only. The score above uses full resolution.
            const side = Math.min(600, Math.max(w, h));
            const width = (canvas.width = Math.max(1, Math.round((side * w) / Math.max(w, h))));
            const height = (canvas.height = Math.max(1, Math.round((side * h) / Math.max(w, h))));
            const ctx = canvas.getContext("2d"),
                pixels = ctx.createImageData(width, height);
            for (let y = 0; y < height; y++)
                for (let x = 0; x < width; x++) {
                    const i =
                        Math.floor(((y + 0.5) * h) / height) * w +
                        Math.floor(((x + 0.5) * w) / width);
                    const k = 4 * (y * width + x);
                    const v = frame[j][i];
                    if (errorView && j > 0) {
                        const t = Math.min(
                            1,
                            Math.sqrt(
                                Math.abs(Math.log1p(frame[0][i]) - Math.log1p(v)) * scale * 2,
                            ),
                        );
                        pixels.data[k] = 14 + 244 * Math.min(1, t * 1.5);
                        pixels.data[k + 1] = 18 + 209 * t * t;
                        pixels.data[k + 2] = 30 + 100 * Math.sin(3 * t);
                    } else {
                        const light = v * scale;
                        const tone = (c) => Math.sqrt((c * light) / (1 + c * light));
                        pixels.data[k] = 9 + 246 * tone(0.82);
                        pixels.data[k + 1] = 12 + 241 * tone(0.39);
                        pixels.data[k + 2] = 17 + 218 * tone(0.18);
                    }
                    pixels.data[k + 3] = 255;
                }
            ctx.putImageData(pixels, 0, 0);
        });
    }
    function refresh() {
        if (!source) return;
        const relabel = lastLod !== +el("lod").value || lastView !== +el("view").value;
        if (relabel || lastAngle !== +el("angle").value) evaluate();
        paint();
        if (relabel) curves();
        else draw();
        el("lv").textContent = "LOD " + el("lod").value;
        el("deg").textContent = el("angle").value + "°";
        el("viewDeg").textContent = el("view").value + "°";
        el("ev").textContent = el("gain").value + " EV";
    }
    let pending = 0;
    function schedule() {
        cancelAnimationFrame(pending);
        pending = requestAnimationFrame(refresh);
    }
    for (const id of ["lod", "angle", "view", "gain"]) el(id).addEventListener("input", schedule);
    for (const id of ["light", "error"])
        el(id).onclick = () => {
            errorView = id === "error";
            el("light").setAttribute("aria-pressed", !errorView);
            el("error").setAttribute("aria-pressed", errorView);
            el("hint").textContent = errorView ? "亮色表示绝对误差大" : "点击任一画面选点";
            if (frame) paint();
        };
    area.forEach(
        (c) =>
            (c.onclick = (e) => {
                if (!source) return;
                const box = c.getBoundingClientRect();
                pos = [(e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height];
                curves();
            }),
    );
    plot.onclick = (e) => {
        const box = plot.getBoundingClientRect();
        el("angle").value = Math.round(
            clamp((e.clientX - box.left - 42) / (box.width - 61), 0, 1) * 110 - 55,
        );
        schedule();
    };
    window.addEventListener("resize", draw);
    return (a, b, c, joint) => {
        chains = [a, b, c, joint];
        source = a[0];
        lastLod = -1;
        const ratio = source.w / source.h;
        for (const c of area) {
            c.parentElement.style.aspectRatio = String(ratio);
            c.parentElement.style.width = "min(100%, " + 400 * ratio + "px)";
            c.parentElement.style.margin = "auto";
            c.style.objectFit = "fill";
        }
        el("lod").max = a.length - 1;
        el("lod").value = Math.min(2, a.length - 1);
        el("angle").value = 0;
        el("gain").value = 0;
        el("view").value = 0;
        pos = [0.5, 0.5];
        refresh();
    };
})();
