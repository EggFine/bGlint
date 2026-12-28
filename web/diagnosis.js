// This panel has its own worker so a budget estimate cannot replace an export.
const Diagnosis = (() => {
    const modal = el("diagnosis"), compare = el("compareBC"), budget = el("diagBudget");
    const change = ([base, trial]) => (trial - base) / Math.max(.001, base);
    const fixed = n => n.toFixed(5);
    const pair = values => values.map(fixed).join(" → ");
    let pending, generation = 0;
    function cancel() {
        generation++;
        pending?.terminate();
        pending = null;
        compare.textContent = "实测两种格式";
    }
    function reset() {
        cancel();
        modal.close();
        el("guardDownload").removeAttribute("href");
        el("diagnose").disabled = true;
        el("diagScores").replaceChildren();
        budget.textContent = "分别编码 BC7 和 BC5 + BC7，比较解码误差与文件大小。原始导出保持不变。";
    }
    function showProbe(btn, p) {
        const selected = el("probes").querySelector('[aria-pressed="true"]');
        selected?.setAttribute("aria-pressed", "false");
        btn.setAttribute("aria-pressed", "true");
        const hit = el("hit").querySelector("i");
        hit.style.left = 100 * p.uv[0] + "%";
        hit.style.top = 100 * p.uv[1] + "%";
        el("diagUV").textContent = "峰值 UV  " + p.uv.map(n => n.toFixed(3)).join("  ");
        el("diagStats").textContent = btn.title + "\n高光误差　" + pair(p.highlight) +
            "　　 移动误差　" + pair(p.motion);
    }
    el("diagExport").onclick = () => {
        if (!assessment) return;
        const a = assessment.inspection;
        const data = {
            schema: "bglint-local-1", version: assets.version,
            radial: a.use_radial, risk_count: a.risky, legacy_count: a.legacy_risky,
            votes: a.passes.map(p => p.accepted), highlight: a.highlight, motion: a.motion
        };
        const link = document.createElement("a");
        link.download = "bGlint-diagnostics.json";
        link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    };
    el("diagnose").onclick = () => {
        if (!assessment) return;
        const a = assessment.inspection, chosen = a.use_radial ? "radial" : assessment.single;
        const source = el("save" + modes.indexOf(chosen)), link = el("guardDownload");
        link.download = source.download;
        link.href = source.href;
        link.textContent = "导出 " + labels[chosen] + " ↓";
        el("diagName").textContent = labels[chosen] + "　/　" + (a.use_radial ? "glintRadial" : "glintSingle");
        el("diagWhy").textContent = (a.use_radial ? "两组采样均通过复核。" : "径向拟合未通过全部复核，保留常规单层。") +
            "风险组 " + a.risky + " / " + a.probes.length + "，基础预检 " + a.legacy_risky + " / 16。";
        const pct = x => (x*100).toFixed(2) + "%";
        if (a.passes) {
            const describe = {legacy:"基础预检超过 2", risks:"风险组超过 6", highlight:"高光收益不足", motion:"移动误差未降"};
            const veto = Object.keys(describe).filter(k => !a.checks[k]).map(k => describe[k]);
            el("diagWhy").textContent += " 两组" + (a.agreement ? "一致" : "有分歧") + "。 " +
                a.passes.map((p,i) => (i ? "B" : "A") + (p.accepted ? " 通过 " : " 否决 ") +
                    pct(p.gain) + " / " + pct(p.stability)).join("，") +
                "。整体降幅（高光 / 移动） " + pct(-change(a.highlight)) + " / " + pct(-change(a.motion)) +
                (veto.length ? "。另有否决项　" + veto.join("、") : "。");
        }
        if (a.use_radial) el("diagWhy").textContent += " 移动光源仍可能退化，建议在 3D 场景中反向扫光复核。";
        el("hitImage").src = thumbs[0];
        const grid = el("probes");
        grid.replaceChildren();
        let peak = -Infinity, initial;
        for (let band = 0; band < 3; ++band) {
            const probes = a.probes.filter((_,i) => i % 3 === band)
                .sort((x,y) => x.aspect-y.aspect || x.bearing-y.bearing || x.light-y.light);
            const caption = document.createElement("code");
            caption.textContent = "LOD  " + probes[0].lod.toFixed(2);
            grid.append(caption);
            const row = document.createElement("div");
            for (const p of probes) {
                const h = change(p.highlight), m = change(p.motion);
                const btn = document.createElement("button");
                btn.title = "LOD " + p.lod + "　" + p.aspect + "×　方位 " + p.bearing +
                    "°　观察 " + p.view + "°　光源 " + p.light + "°";
                btn.setAttribute("aria-label", btn.title);
                btn.setAttribute("aria-pressed", "false");
                btn.className = h > .05 || m > .08 ? "risk" : h < 0 && m < 0 ? "win" : "";
                btn.onclick = () => showProbe(btn, p);
                const severity = Math.max(h / .05, m / .08);
                if (a.worst_probe === undefined ? severity > peak : p === a.probes[a.worst_probe]) {
                    peak = severity;
                    initial = btn;
                }
                row.append(btn);
            }
            grid.append(row);
        }
        initial.click();
        modal.showModal();
    };
    modal.onclose = () => {
        if (pending) budget.textContent = "已取消。";
        cancel();
    };
    compare.onclick = async () => {
        if (pending) {
            cancel();
            budget.textContent = "已取消。";
            return;
        }
        if (!assessment) return;
        const id = ++generation;
        const scores = el("diagScores");
        scores.replaceChildren();
        compare.textContent = "取消实测";
        const layouts = ["bc7", "bc5-bc7"], results = [];
        async function measure() {
            const layout = layouts[results.length];
            budget.textContent = "正在评估 " + (results.length ? "BC5 + BC7" : "BC7") + "…";
            try {
                const worker = pending = new Worker(workerURL);
                worker.onerror = () => fail("无法启动压缩器");
                worker.onmessage = ({data}) => {
                    if (id !== generation || worker !== pending || data.stage) return;
                    if (data.error) return fail(data.error);
                    worker.terminate();
                    const {audit, planes} = data;
                    const size = planes.reduce((sum,b) => sum + b.byteLength,0);
                    const a = audit.assessment[audit.selected];
                    const row = document.createElement("div");
                    row.textContent = (results.length ? "BC5 + BC7" : "BC7") + "　" + labels[audit.selected] +
                        "　" + (size/1024).toFixed(1) + " KiB　高光 " + fixed(a.highlight) + "　移动 " + fixed(a.motion);
                    scores.append(row);
                    results.push(a);
                    if (results.length === 1) return measure();
                    const [single, dual] = results;
                    budget.textContent = dual.highlight < .99 * single.highlight && dual.motion < .99 * single.motion
                        ? "两项误差均降低超过 1%。预算允许时建议 BC5 + BC7。"
                        : "双贴图未使两项误差均降低超过 1%。建议使用更小的 BC7。";
                    cancel();
                };
                const png = await Promise.all(files.map(async f => new Uint8Array(await f.arrayBuffer())));
                if (id !== generation) return;
                const wasm = fromBase64(assets.wasm);
                worker.postMessage({ wasm, files: png, layout, method: "auto", feedback: 0,
                    channel: Number(el("channel").value), flip: el("flip").checked },
                    [wasm.buffer, ...png.map(b => b.buffer)]);
            } catch (e) { fail(e.message); }
        }
        function fail(message) {
            if (id !== generation) return;
            cancel();
            budget.textContent = "失败　" + message;
        }
        await measure();
    };
    reset();
    return { reset };
})();
