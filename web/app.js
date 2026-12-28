const fromBase64 = (data) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
const modes = ["fit", "refine", "dual", "joint", "box", "vmf", "directional", "radial"];
const labels = { fit: "原单峰", refine: "校正单峰", dual: "双峰拟合", joint: "联合校正", box: "面积平均", vmf: "vMF", directional: "角度拟合", radial: "径向拟合" };
let assessment,
    diagnostics,
    oneLayer = false;
const samples = [...document.querySelectorAll("[data-demo]")];
let names = [],
    files = [],
    job,
    title,
    downloads = [],
    thumbs = [];
const workerURL = URL.createObjectURL(
    new Blob([el("runtime").textContent], { type: "text/javascript" }),
);
function notice(text, problem = false) {
    el("status").textContent = text;
    el("status").classList.toggle("problem", problem);
}
function busy(value) {
    el("bake").textContent = value ? "取消烘焙" : "烘焙并评估";
    el("bake").classList.toggle("busy", value);
    for (const c of document.querySelectorAll("aside input,aside select,.preset button"))
        c.disabled = value;
}
function changed() {
    Diagnosis.reset();
    Compression.reset(false);
    assessment = null;
    el("radialAudit").textContent = "";
    el("shader").disabled = true;
    el("openScene").disabled = true;
    el("choice").textContent = "待评估";
    el("why").textContent = "画面保留上次完成的结果。";
    document.querySelector(".verdict").classList.add("pending");
    el("stats").replaceChildren();
    el("points").textContent = "重新烘焙后显示整张材质的采样结果。";
    for (const id of ["save0", "save1", "save2", "save3", "save4", "save5", "save6", "save7", "save8", "recommended", "json"]) {
        el(id).removeAttribute("href");
        el(id).setAttribute("aria-disabled", "true");
    }
    notice("参数已更改。重新烘焙后更新预览。");
}
function recommendation() {
    el("one").setAttribute("aria-pressed", oneLayer);
    el("both").setAttribute("aria-pressed", !oneLayer);
    if (!assessment) return;
    const a = assessment,
        winner = oneLayer ? a.single : a.selected;
    const pick = modes.indexOf(winner),
        src = el("save" + pick);
    const link = el("recommended");
    link.href = src.href;
    link.download = src.download;
    link.removeAttribute("aria-disabled");
    link.querySelector("small").textContent = labels[winner];
    el("choice").textContent = labels[winner];
    document.querySelector(".verdict").classList.remove("pending");
    const gain = (k) => (100 * (1 - a[winner][k] / Math.max(1e-16, a.vmf[k]))).toFixed(1) + "%";
    let reason = "本次评估中，其他方案未同时满足画质与稳定性要求。";
    if (winner !== "vmf")
        reason =
            "相对 vMF，高光误差降低 " +
            gain("highlight") +
            "，移动误差降低 " +
            gain("motion") +
            "。";
    else if (!oneLayer && a.dual.highlight < a.vmf.highlight && a.dual.motion > a.vmf.motion)
        reason = "双峰的高光更接近参考，但移动误差较大。";
    else if (a.vmf.highlight < 1e-8) reason = "vMF 已接近参考，保留单层纹理。";
    el("why").textContent = reason;
    el("points").textContent =
        a.directions +
        " 个方向 × " +
        a.pairs_per_direction.toLocaleString("zh-CN") +
        " 对移动采样点  ·  独立于上方预览  ·  误差越低越好";
    const rows = ["box", "vmf", "fit", "refine", "joint", "dual"].map((m) => {
        const i = modes.indexOf(m);
        const row = document.createElement("tr");
        row.classList.toggle("selected", m === winner);
        for (const text of [
            labels[m],
            a[m].highlight.toFixed(5),
            a[m].motion.toFixed(5),
            a[m].regressions + " / " + a.directions,
            el("save" + i).querySelector("small").textContent,
        ]) {
            const cell = document.createElement("td");
            cell.textContent = text;
            row.append(cell);
        }
        return row;
    });
    el("stats").replaceChildren(...rows);
    if (diagnostics) URL.revokeObjectURL(diagnostics);
    const audit = {
        version: assets.version,
        inputs: names.slice(),
        max_layers: oneLayer ? 1 : 2,
        selected: winner,
        channel: el("channel").value,
        flip_y: el("flip").checked,
        min_improvement: el("minGain").valueAsNumber,
        min_error_drop: el("minDrop").valueAsNumber,
        assessment: a,
    };
    diagnostics = URL.createObjectURL(
        new Blob([JSON.stringify(audit, null, 2)], { type: "application/json" }),
    );
    el("json").href = diagnostics;
    el("json").download = names[0].replace(/\.png$/i, "") + "-assessment.json";
    el("json").removeAttribute("aria-disabled");
}
el("one").onclick = () => {
    oneLayer = true;
    recommendation();
};
el("both").onclick = () => {
    oneLayer = false;
    recommendation();
};
function complete(results, report, text) {
    const fit = parseKTX(results[0], 1),
        refined = parseKTX(results[1], 1),
        dual = parseKTX(results[2], 2);
    const joint = parseKTX(results[3], 1);
    Preview(fit, refined, dual, joint);
    const maps = [fit, refined, dual, joint, parseKTX(results[4], 1), parseKTX(results[5], 1), parseKTX(results[6], 1), parseKTX(results[7], 1)];
    ShaderView.set(maps);
    Scene.set(maps);
    el("openScene").disabled = false;
    el("shader").disabled = false;
    el("title").textContent = title;
    el("meta").textContent =
        fit[0].w + " × " + fit[0].h + "   /   " + fit.length + " 级   /   RGBA8 UNORM";
    results.forEach((data, i) => {
        if (downloads[i]) URL.revokeObjectURL(downloads[i]);
        downloads[i] = URL.createObjectURL(new Blob([data], { type: "image/ktx2" }));
        const link = el("save" + i);
        link.download = names[0].replace(/\.png$/i, "") + "-" + (i === 8 ? "ellipse" : modes[i]) + ".ktx2";
        link.href = downloads[i];
        link.removeAttribute("aria-disabled");
        link.querySelector("small").textContent =
            data.byteLength >= 1048576
                ? (data.byteLength / 1048576).toFixed(1) + " MiB"
                : (data.byteLength / 1024).toFixed(1) + " KiB";
    });
    assessment = report;
    el("diagnose").disabled = false;
    const risk = report.radial_audit;
    el("radialAudit").textContent = "径向拟合预检　" + risk.risky + " / " + risk.directions +
        " 组有退化风险。建议在 3D 场景中扫光复测。";
    el("radialAudit").style.color = risk.risky ? "var(--orange)" : "var(--dim)";
    Compression.reset(true);
    recommendation();
    notice(text);
}
function setFile(i, blob, name) {
    files[i] = blob;
    names[i] = name;
    if (thumbs[i]) URL.revokeObjectURL(thumbs[i]);
    thumbs[i] = URL.createObjectURL(blob);
    el("thumb" + i).src = thumbs[i];
    el("name" + i).textContent = name;
    el("name" + i).title = name;
}
function selectDemo(i) {
    title = samples[i].textContent;
    samples.forEach((b, j) => b.setAttribute("aria-pressed", i === j));
    ["normal", "roughness"].forEach((role, j) => {
        const name = i === 3 ? ["rocks_ground_01_nor_gl.png","rocks_ground_01_Rough.png"][j] :
            ["grooves", "gloss", "waves"][i] + "-" + role + ".png";
        setFile(j, new Blob([fromBase64(assets.png[i][j])], { type: "image/png" }), name);
    });
    el("channel").value = "0";
    el("flip").checked = false;
    el("minGain").value = 0.1;
    el("minDrop").value = 0.005;
    if (i === 0)
        complete(
            assets.baked.map((b) => fromBase64(b).buffer),
            assets.assessment,
            "内置样例已就绪，可直接导出。",
        );
    else run();
}
function newInput(i, file) {
    if (job || !file) return;
    if (file.size < 1 || file.size > 32 * 1024 * 1024 || !/\.png$/i.test(file.name)) {
        notice("请选择不超过 32 MiB 的 PNG 文件。", true);
        return;
    }
    samples.forEach((b) => b.setAttribute("aria-pressed", false));
    setFile(i, file, file.name);
    title = "自选材质";
    changed();
}
for (const i of [0, 1]) {
    const input = el("file" + i),
        holder = el("slot" + i);
    input.onchange = () => {
        newInput(i, input.files[0]);
        input.value = "";
    };
    holder.ondragover = (e) => {
        e.preventDefault();
        holder.classList.add("over");
    };
    holder.ondragleave = () => holder.classList.remove("over");
    holder.ondrop = (e) => {
        e.preventDefault();
        holder.classList.remove("over");
        newInput(i, e.dataTransfer.files[0]);
    };
}
samples.forEach((b, i) => (b.onclick = () => selectDemo(i)));
for (const id of ["channel", "flip", "minGain", "minDrop"]) el(id).oninput = changed;
function stop() {
    job?.terminate();
    job = null;
    busy(false);
}
function fail(message) {
    stop();
    const known = {
        "Input image dimensions differ": "两张输入图尺寸不同，请使用对齐的同尺寸 PNG。",
        "Normal map contains negative Z. Expected RGB tangent normals.":
            "法线包含负 Z。请检查贴图顺序和蓝色通道。",
        "Expected finite nonzero upper-hemisphere normals and roughness in [0,1]":
            "输入法线必须是朝向正 Z 半球的非零向量。",
    };
    if (message.includes("exceeds pixel limit")) message = "图片超过 419 万像素，请使用原生 CLI。";
    notice(known[message] || "烘焙失败。" + message, true);
}
async function run() {
    if (job) {
        stop();
        notice("已取消。预览仍为上次完成的结果。");
        return;
    }
    changed();
    const threshold = el("minGain").valueAsNumber,
        drop = el("minDrop").valueAsNumber;
    if (!(threshold >= 0 && threshold <= 1 && drop >= 0 && drop <= 10)) {
        notice("请检查筛选参数。相对改善范围为 0 到 1，绝对降幅范围为 0 到 10。", true);
        return;
    }
    const t = performance.now();
    busy(true);
    notice("正在本地读取两张 PNG…");
    let current;
    try {
        current = new Worker(workerURL);
        job = current;
        current.onmessage = ({ data }) => {
            if (job !== current) return;
            if (data.error) {
                fail(data.error);
                return;
            }
            if (data.stage) {
                notice(data.stage === "fit" ? "正在拟合纹理并评估跨级采样…" : "正在写入 " + assets.baked.length + " 组 KTX2…");
                return;
            }
            stop();
            try {
                complete(
                    data.results,
                    data.assessment,
                    data.results.length + " 种方案已完成，用时 " + ((performance.now() - t) / 1000).toFixed(2) + " 秒。",
                );
            } catch (e) {
                fail(e.message);
            }
        };
        current.onerror = () => {
            if (job === current) fail("请用近期的 Chrome 或 Edge 打开下载后的 HTML。");
        };
        const png = await Promise.all(
            files.map(async (file) => new Uint8Array(await file.arrayBuffer())),
        );
        if (job !== current) return;
        const wasm = fromBase64(assets.wasm);
        current.postMessage(
            {
                wasm,
                files: png,
                channel: Number(el("channel").value),
                flip: el("flip").checked,
                threshold,
                drop,
            },
            [wasm.buffer, ...png.map((p) => p.buffer)],
        );
    } catch (e) {
        if (!current || job === current) fail(e.message);
    }
}
function studyPanel(motion) {
    el("studyFrame").srcdoc = motion ? assets.motion : assets.validation;
    el("studyMotion").setAttribute("aria-pressed", String(motion));
    el("studyArchive").setAttribute("aria-pressed", String(!motion));
}
el("studyArchive").onclick = () => studyPanel(false);
el("studyMotion").onclick = () => studyPanel(true);
el("validation").onclick = () => {
    studyPanel(true);
    el("study").showModal();
};
el("bake").onclick = run;
el("info").onclick = () => el("help").showModal();
selectDemo(0);
