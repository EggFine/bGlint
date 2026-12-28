// Compression is its own single-layer bake. It never replaces the raw downloads.
const Compression = (() => {
    const button = el("compress"), select = el("layout"), status = el("bcStatus");
    const links = el("bcLinks");
    let active, result;
    function reset(ready) {
        active?.terminate();
        active = result = null;
        for (const link of links.children) URL.revokeObjectURL(link.href);
        links.replaceChildren();
        el("bcFeedback").disabled = select.disabled = button.disabled = !ready;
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
    el("bcFeedback").onchange = select.onchange = () => reset(Boolean(assessment));
    button.onclick = async () => {
        if (active) {
            reset(true);
            status.textContent = "压缩已取消。";
            return;
        }
        if (!assessment) return;
        reset(true);
        const layout = select.value;
        el("bcFeedback").disabled = select.disabled = true;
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
                    status.textContent = "正在压缩、解码并检查 24 个方向…";
                    return;
                }
                const { planes, audit } = data;
                const sizes = planes.map((p) => p.byteLength);
                const report = {
                    version: assets.version, inputs: names.slice(), format: layout,
                    channel: el("channel").value, flip_y: el("flip").checked,
                    bytes: sizes.reduce((x, y) => x + y, 0), ...audit,
                };
                const pair = planes.length === 2;
                add(new Blob([planes[0]], { type: "image/ktx2" }),
                    pair ? "normal-bc5.ktx2" : "bglint-bc7.ktx2", pair ? "法线 BC5" : "材质 BC7");
                if (pair) add(new Blob([planes[1]], { type: "image/ktx2" }),
                    "roughness-bc7.ktx2", "粗糙度 BC7");
                add(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
                    layout + ".json", "压缩报告");
                result = { planes, report };
                status.textContent = "压缩前后　" + labels[audit.before_compression] + " → " +
                    labels[audit.selected] + (audit.feedback.accepted ? "　已采用二次编码" : "");
                button.textContent = "重新压缩";
                el("bcFeedback").disabled = select.disabled = false;
                active = null;
                worker.terminate();
            };
            const png = await Promise.all(files.map(async (file) => new Uint8Array(await file.arrayBuffer())));
            if (worker !== active) return;
            const wasm = fromBase64(assets.wasm);
            worker.postMessage({ wasm, files: png, layout, feedback: el("bcFeedback").checked, channel: Number(el("channel").value),
                flip: el("flip").checked }, [wasm.buffer, ...png.map((p) => p.buffer)]);
        } catch (e) {
            fail(e.message);
        }
    };
    return { reset, get current() { return result; } };
})();
