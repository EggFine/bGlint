const fromBase64 = (data) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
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
    el("bake").textContent = value ? "取消烘焙" : "烘焙两种方案";
    el("bake").classList.toggle("busy", value);
    for (const c of document.querySelectorAll("aside input,aside select,.preset button"))
        c.disabled = value;
}
function changed() {
    for (const id of ["save0", "save1"]) {
        el(id).removeAttribute("href");
        el(id).setAttribute("aria-disabled", "true");
    }
    notice("参数已更改。重新烘焙后更新预览。");
}
function complete(results, text) {
    const fit = parseKTX(results[0], 1),
        dual = parseKTX(results[1], 2);
    Preview(fit, dual);
    el("title").textContent = title;
    el("meta").textContent =
        fit[0].w + " × " + fit[0].h + "   /   " + fit.length + " 级   /   RGBA8 UNORM";
    results.forEach((data, i) => {
        if (downloads[i]) URL.revokeObjectURL(downloads[i]);
        downloads[i] = URL.createObjectURL(new Blob([data], { type: "image/ktx2" }));
        const link = el("save" + i);
        link.download = names[0].replace(/\.png$/i, "") + (i ? "-dual" : "-fit") + ".ktx2";
        link.href = downloads[i];
        link.removeAttribute("aria-disabled");
        link.querySelector("small").textContent =
            data.byteLength >= 1048576
                ? (data.byteLength / 1048576).toFixed(1) + " MiB"
                : (data.byteLength / 1024).toFixed(1) + " KiB";
    });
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
        const name = ["grooves", "gloss", "waves"][i] + "-" + role + ".png";
        setFile(j, new Blob([fromBase64(assets.png[i][j])], { type: "image/png" }), name);
    });
    el("channel").value = "0";
    el("flip").checked = false;
    el("minGain").value = 0.1;
    el("minDrop").value = 0.005;
    if (i === 0)
        complete(
            assets.baked.map((b) => fromBase64(b).buffer),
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
                notice(data.stage === 2 ? "1 / 2　正在拟合单峰…" : "2 / 2　正在筛选双峰…");
                return;
            }
            stop();
            try {
                complete(
                    data.results,
                    "两种方案已完成，用时 " + ((performance.now() - t) / 1000).toFixed(2) + " 秒。",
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
el("bake").onclick = run;
el("info").onclick = () => el("help").showModal();
selectDemo(0);
