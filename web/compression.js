// Compression is its own single-layer bake. It never replaces the raw downloads.
const Compression = (() => {
    const button = el("compress"), select = el("layout"), status = el("bcStatus");
    const links = el("bcLinks"), method = el("bcMethod");
    let active, result;
    function reset(ready) {
        active?.terminate();
        active = result = null;
        for (const link of links.children) URL.revokeObjectURL(link.href);
        links.replaceChildren();
        method.disabled = select.disabled = button.disabled = !ready;
        el("bcFeedback").disabled = !ready || method.value !== "auto";
        button.textContent = "压缩并重新评估";
        status.textContent = ready ? "按解码后的单层误差筛选，保留原始导出。" : "请先完成材质烘焙。";
    }
    function add(blob, name, label) {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = names[0].replace(/\.png$/i, "") + "-" + name;
        link.textContent = label;
        const bytes = document.createElement("small");
        bytes.textContent = (blob.size / 1024).toFixed(1) + " KiB";
        link.append(bytes);
        links.append(link);
    }
    method.onchange = el("bcFeedback").onchange = select.onchange = () => reset(Boolean(assessment));
    button.onclick = async () => {
        if (active) {
            reset(true);
            status.textContent = "压缩已取消。";
            return;
        }
        if (!assessment) return;
        reset(true);
        const layout = select.value;
        method.disabled = el("bcFeedback").disabled = select.disabled = true;
        button.textContent = "取消压缩";
        status.textContent = "正在计算单层候选…";
        let worker;
        const fail = (message) => {
            if (worker && active !== worker) return;
            reset(true);
            status.textContent = "压缩失败　" + message;
        };
        try {
            worker = active = new Worker(workerURL);
            worker.onerror = () => fail("请检查 WebAssembly 支持。");
            worker.onmessage = ({ data }) => {
                if (active !== worker) return;
                if (data.error) return fail(data.error);
                if (data.stage) {
                    status.textContent = method.value === "auto" ? "正在压缩、解码并检查 24 个方向…" : "正在逐块比较解码后的高光响应…";
                    return;
                }
                const { planes, audit } = data;
                const sizes = planes.map((p) => p.byteLength);
                const report = {
                    version: assets.version, inputs: names.slice(), format: layout,
                    channel: el("channel").value, flip_y: el("flip").checked,
                    bytes: sizes.reduce((x, y) => x + y, 0), ...audit,
                };
                const pair = planes.length === 2, angle = audit.angular_method;
                const prefix = angle ? angle + "-" : "";
                add(new Blob([planes[0]], { type: "image/ktx2" }),
                    prefix + (pair ? (angle ? "xy-bc5.ktx2" : "normal-bc5.ktx2") : "bglint-bc7.ktx2"), pair ? "XY BC5" : "材质 BC7");
                if (pair) add(new Blob([planes[1]], { type: "image/ktx2" }),
                    angle ? prefix + "zw-bc7.ktx2" : "roughness-bc7.ktx2", angle ? "ZW BC7" : "粗糙度 BC7");
                add(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
                    prefix + layout + ".json", "压缩报告");
                result = { planes, report };
                status.textContent = angle ? labels[angle] + "　已改善 " + audit.optimized_blocks + " 块。请使用配套着色器。" : "压缩前后　" + labels[audit.before_compression] + " → " +
                    labels[audit.selected] + (audit.perceptual ? (audit.perceptual.accepted ? "　高光优化已采用 " + audit.perceptual.proposed_blocks + " 块" : "　独立复核未通过，已保留标准编码") : audit.feedback.accepted ? "　已采用二次编码" : "");
                button.textContent = "重新压缩";
                method.disabled = select.disabled = false;
                el("bcFeedback").disabled = Boolean(angle);
                active = null;
                worker.terminate();
            };
            const png = await Promise.all(files.map(async (file) => new Uint8Array(await file.arrayBuffer())));
            if (worker !== active) return;
            const wasm = fromBase64(assets.wasm);
            worker.postMessage({ wasm, files: png, layout, method:method.value, feedback: Number(el("bcFeedback").value), channel: Number(el("channel").value),
                flip: el("flip").checked }, [wasm.buffer, ...png.map((p) => p.buffer)]);
        } catch (e) {
            fail(e.message);
        }
    };
    return { reset, get current() { return result; } };
})();
