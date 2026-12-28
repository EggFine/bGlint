// Measure paired, single-material draws. Never synthesize GPU time from a
// requestAnimationFrame interval, CPU clock, or display refresh rate.
async function timeDrawPairs({ gl, timer, draw, active, progress, count = 24, warmup = 4 }) {
    const check = () => {
        if (!active()) throw new Error("已取消性能测量。");
        if (gl.isContextLost()) throw new Error("WebGL 上下文丢失。");
        if (document.hidden) throw new Error("测量时页面不可见，请保持前台再试。");
    };
    const next = async () => {
        await new Promise(requestAnimationFrame);
        check();
    };
    const pixel = new Uint8Array(4);
    const sync = () => {
        // The profile target is always RGBA8, independent of the preview HDR extension.
        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
        if (gl.getError() !== gl.NO_ERROR) throw new Error("同步读回失败。");
    };
    const order = (i) => (i % 2 ? [1, 0] : [0, 1]);
    const measure = async (i) => {
        const elapsed = [0, 0];
        if (!timer) {
            for (const side of order(i)) {
                const start = performance.now();
                draw(side, i);
                sync();
                elapsed[side] = performance.now() - start;
            }
            return elapsed;
        }
        const queries = [];
        try {
            for (const side of order(i)) {
                const query = gl.createQuery();
                if (!query) throw new Error("设备无法分配计时查询。");
                queries[side] = query;
                gl.beginQuery(timer.TIME_ELAPSED_EXT, query);
                try {
                    draw(side, i);
                } finally {
                    gl.endQuery(timer.TIME_ELAPSED_EXT);
                }
            }
            gl.flush();
            const start = performance.now();
            do {
                await next();
                if (gl.getParameter(timer.GPU_DISJOINT_EXT)) return null;
                if (performance.now() - start > 5000) throw new Error("等待设备计时超时。");
            } while (!queries.every((q) => gl.getQueryParameter(q, gl.QUERY_RESULT_AVAILABLE)));
            for (let side = 0; side < 2; ++side) {
                elapsed[side] = gl.getQueryParameter(queries[side], gl.QUERY_RESULT) / 1e6;
            }
            if (gl.getParameter(timer.GPU_DISJOINT_EXT)) return null;
            if (gl.getError() !== gl.NO_ERROR) throw new Error("设备计时失败。");
            return elapsed;
        } finally {
            for (const q of queries) if (q && !gl.isContextLost()) gl.deleteQuery(q);
        }
    };
    for (let i = 0; i < warmup; ++i) {
        await next();
        progress(i, warmup, true);
        for (const side of order(i)) draw(side, i);
        sync();
    }
    if (timer) gl.getParameter(timer.GPU_DISJOINT_EXT);
    const pairs = [];
    let discarded = 0;
    while (pairs.length < count) {
        await next();
        const i = pairs.length;
        progress(i, count, false);
        const values = await measure(i);
        if (!values || values.some((v) => !Number.isFinite(v) || v <= 0)) {
            if (++discarded > 4) throw new Error("计时精度不足或设备频率不稳定，请重试。");
            continue;
        }
        pairs.push({ left_first: !(i % 2), ms: values });
    }
    const stats = [0, 1].map((side) => {
        const sorted = pairs.map((p) => p.ms[side]).sort((a, b) => a - b);
        const n = sorted.length;
        return {
            median_ms: (sorted[Math.floor((n - 1) / 2)] + sorted[Math.floor(n / 2)]) / 2,
            p95_ms: sorted[Math.ceil(0.95 * n) - 1],
        };
    });
    return {
        clock: timer ? "EXT_disjoint_timer_query_webgl2" : "cpu_sync_readpixels",
        gpu_ms: timer ? stats : null,
        sync_ms: timer ? null : stats,
        warmup_pairs: warmup,
        discarded_pairs: discarded,
        pairs,
    };
}
