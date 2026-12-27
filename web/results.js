// Replay the checked-in camera scores, separate from the current bake and its
// 12-direction selection probes. Use byte counts once per asset, not per track.
(() => {
    const data = assets.benchmark;
    const titles = { near: "近轴光", off: "侧光", oblique: "斜视", sweep: "变角跨接缝" };
    const sum = (items, key) => items.reduce((total, row) => total + row[key], 0);
    const pct = (n) => (n > 0 ? "+" : "") + n.toFixed(2) + "%";
    const paint = (node, n) => {
        node.textContent = pct(n);
        node.className = n > 0 ? "lime" : n < 0 ? "orange" : "";
    };
    function show() {
        const scope = el("scope").value,
            mode = el("mode").value,
            filter = el("track").value;
        const metric = el("metric").value,
            list = [];
        const grouped = el("group").checked && filter === "all";
        el("group").disabled = filter !== "all";
        let materials = 0;
        let win = 0,
            loss = 0,
            baseBytes = 0,
            bytes = 0;
        for (const asset of data) {
            if (scope !== "all" && (scope === "new") !== asset.validation) continue;
            const choice = asset[mode] || mode;
            const idx = modes.indexOf(choice);
            materials++;
            baseBytes += asset.bytes[0];
            bytes += asset.bytes[idx];
            let fit = 0,
                chosen = 0,
                count = 0;
            for (const [tag, values] of Object.entries(asset.tracks)) {
                if (filter !== "all" && tag !== filter) continue;
                const before = values[0][metric],
                    after = values[idx][metric];
                fit += before;
                chosen += after;
                count++;
                if (before > after) win++;
                if (before < after) loss++;
                if (!grouped)
                    list.push({
                        asset: asset.name,
                        tag: titles[tag],
                        method: labels[choice],
                        fit: before,
                        chosen: after,
                        count: 1,
                        gain: 100 * (1 - after / before),
                    });
            }
            if (grouped)
                list.push({
                    asset: asset.name,
                    tag: "平均",
                    method: labels[choice],
                    count,
                    fit: fit / count,
                    chosen: chosen / count,
                    gain: 100 * (1 - chosen / fit),
                });
        }
        const total = sum(list, "count");
        paint(el("improvement"), 100 * (1 - sum(list, "chosen") / sum(list, "fit")));
        el("wins").textContent = win + " / " + (total - win - loss) + " / " + loss;
        el("overhead").textContent = pct(100 * (bytes / baseBytes - 1));
        el("sampleCount").textContent = materials + " 组材质 · " + total + " 条轨迹 · 每条 96 帧";
        list.sort((a, b) => a.gain - b.gain || a.asset.localeCompare(b.asset));
        const rows = list.map((entry) => {
            const tr = document.createElement("tr");
            for (const text of [
                entry.asset,
                entry.tag,
                entry.method,
                entry.fit.toFixed(5),
                entry.chosen.toFixed(5),
            ]) {
                const td = document.createElement("td");
                td.textContent = text;
                tr.append(td);
            }
            const gain = document.createElement("td");
            paint(gain, entry.gain);
            tr.append(gain);
            return tr;
        });
        el("records").replaceChildren(...rows);
        el("scrollResults").scrollTop = 0;
    }
    for (const key of ["scope", "mode", "track", "metric", "group"]) el(key).onchange = show;
    el("results").onclick = () => {
        show();
        el("evidence").showModal();
    };
})();
