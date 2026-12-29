// Compare complete paths. The worst local increase locates trouble, it does
// not set the path verdict. Never manufacture a percentage against zero.
const Motion = (() => {
    function kind(poses) {
        const [yaw, pitch, degrees] = poses[0];
        const camera = poses.some(([x, y]) => x !== yaw || y !== pitch);
        const light = poses.some((p) => p[2] !== degrees);
        return light ? (camera ? "joint" : "light") : camera ? "camera" : "static";
    }
    const change = ([a, b]) => ({
        difference: b - a,
        relative: a ? (b - a) / a : null,
        above_limit: b > 1.01 * a,
    });
    function compare(report) {
        const { frames, log_rmse, delta_log_rmse } = report;
        const highlight = change(log_rmse), temporal = change(delta_log_rmse);
        const worst = (key) => {
            let best = null;
            frames.forEach((f, i) => {
                if (!f[key]) return;
                const local = change(f[key]);
                if (!best || local.difference > best.difference)
                    best = { frame: i + 1, ...local, errors: f[key] };
            });
            return best;
        };
        const insufficient = frames.some((f, i) => f.pixels < 64 ||
            (i && f.overlap < Math.max(64, 0.1 * Math.min(frames[i-1].pixels, f.pixels))));
        const status = insufficient ? "inconclusive" :
            (highlight.above_limit || temporal.above_limit) ? "exceeded" : "pass";
        return { status, highlight, temporal, worst_frame: worst("rmse"), worst_pair: worst("delta_rmse") };
    }
    // Adjacent 12-pose chunks share one endpoint. The continuous pass
    // visits that pose once and retains its pixels for the following step.
    function expand(poses, factor) {
        if (poses.length !== 12 || ![1,2,4].includes(factor))
            throw new Error("运动采样应为 12、23 或 45 帧。");
        const path = [];
        for (let i=0; i<11; i++) {
            const a=poses[i], b=poses[i+1];
            path.push(a);
            for (let j=1; j<factor; j++)
                path.push(a.map((x,k)=>x+(b[k]-x)*j/factor));
        }
        path.push(poses[11]);
        return path;
    }

    // Accumulate only two sums and a count per pixel. A mean over the entire
    // angle sequence is a diagnostic counterfactual, never a shader input.
    class Angular {
        constructor(size) {
            this.e = new Float64Array(size);
            this.c = new Float64Array(size);
            this.n = new Uint16Array(size);
        }
        add(i, left, right, ref) {
            const e = Math.log1p(left);
            this.e[i] += e - ref;
            this.c[i] += Math.log1p(right) - e;
            this.n[i]++;
        }
        finish(poses, sums, covered, drift) {
            if (drift > 1e-6 || !covered) return null;
            let pixels = 0, shift = 0;
            for (let i = 0; i < this.n.length; i++) {
                if (!this.n[i]) continue;
                if (this.n[i] !== poses) return null;
                const c = this.c[i];
                shift += c * (2 * this.e[i] + c) / poses;
                pixels++;
            }
            if (poses * pixels !== covered) return null;
            // Orthogonality holds for squared norms, not for RMSE ratios.
            const rms = v => Math.sqrt(Math.max(0, v) / covered);
            return { pixels, poses, mean_only_h: rms(sums[0] + shift),
                varying_only_h: rms(sums[1] - shift), mean_energy: shift,
                varying_energy: sums[1] - sums[0] - shift };
        }
    }

    class Controls {
        sums = [0, 0, 0, 0];
        deltas = [0, 0, 0, 0];
        points = [];
        add(values, k, target, overlap) {
            for (let j = 0; j < 4; j++) {
                const e = Math.log1p(values[k+j]) - target;
                if (!Number.isFinite(e)) throw new Error("诊断读回无效。");
                this.sums[j] += e * e;
                if (overlap) this.deltas[j] += (e - this.last[k+j]) ** 2;
                values[k+j] = e;
            }
        }
        finish(values, point) {
            this.last = values;
            this.points.push(point);
        }
        results(pixels, overlap, names=["base_direction", "no_loss", "off_peak_one", "confidence_one"]) {
            return names.map((name, j) => ({
                name, log_rmse: Math.sqrt(this.sums[j] / pixels),
                delta_log_rmse: Math.sqrt(this.deltas[j] / overlap),
            }));
        }
    }

    // CPU check of the exact tangent-space lighting and original mip-0
    // footprint at the reported pixel. The filtered input comes from the GPU.
    const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
    function unit(a) {
        const length = Math.sqrt(dot(a, a));
        return length < 1e-6 ? [0,0,1] : a.map(x => x/length);
    }
    function smooth(lo, hi, x) {
        const t = clamp((x-lo)/(hi-lo), 0, 1);
        return t*t*(3-2*t);
    }
    function reference(data, source, taps, gpuTruth, gpuRadial) {
        const uv = data.slice(0,2), dx = data.slice(2,4), dy = data.slice(4,6);
        const v = data.slice(6,9), l = data.slice(9,12), sample = data.slice(12);
        const h = unit(v.map((x,i) => x+l[i]));
        function ggx(n, r) {
            const nv = dot(n,v), nl = dot(n,l), nh = Math.min(1,dot(n,h));
            if (Math.min(nv,nl,nh) <= 0) return 0;
            const a2 = Math.max(.075,r)**4;
            const axis = n.map((_,i) => n[(i+1)%3]*h[(i+2)%3] - n[(i+2)%3]*h[(i+1)%3]);
            const d = dot(axis,axis) + nh*nh*a2;
            const g = nl*Math.sqrt(nv*nv*(1-a2)+a2) + nv*Math.sqrt(nl*nl*(1-a2)+a2);
            return .5*nl*a2/(Math.PI*d*d*g);
        }
        const { w, h:height, pixels } = source, side = Math.sqrt(taps);
        const f = Math.fround;
        let sum = 0;
        for (let j=0; j<side; j++) for (let i=0; i<side; i++) {
            const texel = (k, size) => {
                const q = f(f(uv[k] + f(dx[k]*((i+.5)/side-.5))) + f(dy[k]*((j+.5)/side-.5)));
                return Math.min(size-1, Math.floor(f(f(q-Math.floor(q))*size)));
            };
            const p = 4*(texel(0,w)+w*texel(1,height));
            sum += ggx(unit([0,1,2].map(k => pixels[p+k]*2/255-1)), pixels[p+3]/255);
        }
        const raw = sample.slice(0,3).map(x => 2*x-1), n = unit(raw);
        const loss = clamp(1-Math.sqrt(dot(raw,raw)),0,.22);
        const offPeak = 1-smooth(.7071067812,.8660254038,dot(n,h));
        const confidence = smooth(.5,.8660254038,dot(v,l));
        const radial = ggx(n,sample[3]-Math.min(sample[3],.85*loss)*offPeak*confidence);
        const rho = d => Math.hypot(d[0]*w,d[1]*height);
        const lod = clamp(Math.log2(Math.max(rho(dx),rho(dy))),0,Math.floor(Math.log2(Math.max(w,height))));
        return { uv, dx, dy, view:v, light:l, sample, isotropic_lod_estimate:lod,
            base_roughness:sample[3], normal_length:Math.sqrt(dot(raw,raw)),
            loss, off_peak:offPeak, confidence, cpu_reference:sum/taps, gpu_reference:gpuTruth,
            cpu_radial:radial, gpu_radial:gpuRadial };
    }

    function parse(data) {
        const valid = condition => {
            if (!condition) throw new Error("Invalid bglint-motion-1 file");
        };
        valid(data.schema === "bglint-motion-1" && Object.keys(data).length === 2 &&
            Array.isArray(data.tracks) && data.tracks.length && data.tracks.length <= 128);
        const names = new Set();
        for (const t of data.tracks) {
            valid(Object.keys(t).length === 6 && typeof t.name === "string" &&
                /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(t.name) && !names.has(t.name));
            names.add(t.name);
            valid(["ring","plane","bottle","sphere"].includes(t.mesh) &&
                [1,4,8,16].includes(t.af) && [1,2,4,8].includes(t.repeat) &&
                [64,256].includes(t.samples) && Array.isArray(t.frames) && t.frames.length === 12);
            for (const f of t.frames) valid(Array.isArray(f) && f.length === 3 &&
                f.every(Number.isFinite) && Math.abs(f[0]) <= Math.PI*2 &&
                Math.abs(f[1]) < Math.PI/2 && Math.abs(f[2]) <= 360);
            valid(kind(t.frames) !== "static");
        }
        return data.tracks;
    }
    let shaderURL, pathURL;
    function clear() {
        if (pathURL) URL.revokeObjectURL(pathURL);
        pathURL = null;
        el("scPath").removeAttribute("href");
    }
    function display(r, peak) {
        const show = r.diagnosis && r.left === peak;
        el("scVerdict").hidden = !show;
        if (!show) return;
        const { status, worst_frame, highlight, temporal } = r.motion;
        const d = r.diagnosis, p = d.footprints[1];
        const labels = { camera:"移镜", joint:"移镜＋扫光", light:"扫光", reverse:"反向扫光", static:"静止" };
        const states = { pass:"本轨迹未超限", exceeded:"超出 1%　建议常规单层", inconclusive:"证据不足" };
        const fmt = x => (x > 0 ? "+" : "") + x.toExponential(3);
        el("scStatus").textContent = labels[r.path] + "　" + states[status];
        el("scStatus").classList.toggle("worse", status !== "pass");
        el("scWorst").textContent = "最大增量　高光第 " + worst_frame.frame + " 帧　帧间 " + d.pair.join(" → ");
        const angular = d.angular;
        el("scAngular").hidden = !angular;
        if (angular) {
            const precise = v => v.toPrecision(5);
            el("scAngularText").textContent = (r.track || labels[r.path]) + "　·　" +
                angular.poses + " 个姿态，" + angular.pixels.toLocaleString("zh-CN") + " 个共同像素。高光 RMSE　常规 " +
                precise(r.log_rmse[0]) + "　径向 " + precise(r.log_rmse[1]) +
                "　只留均值 " + precise(angular.mean_only_h) +
                "　只留角度变化 " + precise(angular.varying_only_h) +
                "。后两项用整段扫光拆分，仅供分析。";
            const pairs = el("scAngles");
            pairs.replaceChildren();
            r.frames.slice(1).forEach((f,i) => {
                const [a,b] = f.delta_rmse;
                const degrees = j => r.frames[j].light_degrees.toFixed(1) + "°";
                const marker = i+2 === d.pair[1] ? "最差　" : "";
                const name = marker + (i+1) + " → " + (i+2) + "　" + degrees(i) +
                    " → " + degrees(i+1) + "　" + fmt(b-a);
                pairs.add(new Option(name, String(i+2)));
            });
            pairs.value = String(d.pair[1]);
        }
        const names = ["使用常规方向", "关闭长度亏损", "离峰权重固定为 1", "视线权重固定为 1"];
        el("scAblation").textContent = [
            "径向减常规　高光 " + fmt(highlight.difference) + "　帧间 " + fmt(temporal.difference),
            "末帧局部像素（左下原点）" + d.pixel_bottom_left.join(", ") +
            "　UV " + p.uv.map(x=>x.toFixed(4)).join(", ") +
            "　各向同性 LOD 估计 " + p.isotropic_lod_estimate.toFixed(2),
            r.frames.length+" 帧　·　保存轨迹保留 12 个关键帧，复现时请选择相同帧数。",
            "帧间平方误差增量 "+fmt(d.energy.difference)+"　交叉项 "+fmt(d.energy.cross)+
                "　修正项平方 "+fmt(d.energy.squared),
            ...d.gains.map((a,i)=>["半量修正","原量复算","1.5 倍修正"][i]+
                "　帧间 RMSE "+fmt(a.delta_log_rmse)),
            "以下为实验减原径向的误差变化，负数表示改善。分项之间可能有交互。",
            ...d.variants.map((a,i)=>names[i]+"　高光 "+fmt(a.log_rmse-r.log_rmse[1])+
                "　帧间 "+fmt(a.delta_log_rmse-r.delta_log_rmse[1]))
        ].join("\n");
        for (const [id, layout] of [["scFallback", peak], ["scRadial", "radial"]]) {
            const src = el("save"+modes.indexOf(layout));
            el(id).href = src.href;
            el(id).download = src.download;
        }
        if (!shaderURL) shaderURL = URL.createObjectURL(new Blob([
            "// Conventional: glintSingle(material, uv, v, l). Radial: glintRadial(material, uv, v, l).\n",
            el("glint-glsl").textContent
        ], {type:"text/plain"}));
        el("scShader").href = shaderURL;
        // The portable path schema uses the reset distance for each mesh.
        const poses = r.frames.filter((_,i)=>i%(r.sampling_factor||1)===0).map(f=>[f.yaw,f.pitch,f.light_degrees]);
        const canSave = r.distance === (r.mesh === "plane" ? 3.3 : 3.45) &&
            kind(poses) !== "static" && poses.every(p=>Math.abs(p[0])<=Math.PI*2);
        el("scPath").hidden = !canSave;
        if (canSave) {
            const track = {name:r.track || r.path, mesh:r.mesh, af:r.anisotropy,
                repeat:r.repeat, samples:r.samples_per_pixel, frames:poses};
            pathURL = URL.createObjectURL(new Blob([JSON.stringify({
                schema:"bglint-motion-1", tracks:[track]
            },null,2)], {type:"application/json"}));
            el("scPath").href = pathURL;
        }
    }
    return { kind, compare, expand, Angular, Controls, reference, display, parse, clear };
})();
