// Optional live test of the shipped GLSL against the JS double-precision
// sampler. No context is requested until the user opens the comparison.
const ShaderView = (() => {
    const dialog = el("gpu"),
        canvas = el("glCanvas");
    const vertex = `#version 300 es
        void main() {
            vec2 position = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
            gl_Position = vec4(position * 2.0 - 1.0, 0.0, 1.0);
        }`;
    const common =
        `#version 300 es
        precision highp float;
        precision highp int;
        precision highp sampler2D;
        precision highp sampler2DArray;
        ` +
        el("glint-glsl").textContent +
        `
        uniform vec3 viewDir, lightDir;
        uniform float lod;
    `;
    const display = `
        uniform sampler2D original;
        uniform vec2 extent, scale;
        uniform float split, offset, gain;
        out vec4 pixel;
        void main(){
            vec2 p=gl_FragCoord.xy/extent;
            vec2 uv=(vec2(p.x,1.-p.y)-0.5)*scale+vec2(.5+offset,.5);
            float spec=p.x<split ? glintSingleLod(original,uv,viewDir,lightDir,lod) : candidate(uv);
            vec3 light = gain*spec*vec3(.82,.39,.18);
            pixel=vec4((vec3(9,12,17)+vec3(246,241,218)*sqrt(light/(1.+light)))/255.,1.);
        }`;
    // The first two rows/columns touch the repeat seam. Supply negative UVs
    // directly to the sampler. Read back raw float bits without tone mapping.
    const readback = `
        layout(location=0) out uvec4 result;
        void main(){
            ivec2 p=ivec2(gl_FragCoord.xy);
            int i=p.x+32*p.y;
            vec2 uv=vec2(ivec2(1597*i,2657*i) & 4095)/4096.;
            if(p.x < 2) uv.x=float(p.x-1)/4096.;
            if(p.y < 2) uv.y=1.+float(1-p.y)/4096.;
            result=uvec4(floatBitsToUint(candidate(uv)),0u,0u,1u);
        }`;
    let gl,
        maps,
        pending,
        candidateIndex,
        programs = new Map();
    let comparison, original, target, attachment;

    function program(dual, test) {
        const key = Number(dual) + 2 * Number(test);
        if (programs.has(key)) return programs.get(key);
        const source =
            common +
            (dual
                ? "uniform sampler2DArray material; float candidate(vec2 uv){return glintSpecularLod(material,uv,viewDir,lightDir,lod);}"
                : "uniform sampler2D material; float candidate(vec2 uv){return glintSingleLod(material,uv,viewDir,lightDir,lod);}") +
            (test ? readback : display);
        const obj = gl.createProgram();
        try {
            for (const [type, code] of [
                [gl.VERTEX_SHADER, vertex],
                [gl.FRAGMENT_SHADER, source],
            ]) {
                const stage = gl.createShader(type);
                gl.shaderSource(stage, code);
                gl.compileShader(stage);
                gl.attachShader(obj, stage);
                gl.deleteShader(stage);
                if (!gl.getShaderParameter(stage, gl.COMPILE_STATUS))
                    throw new Error(gl.getShaderInfoLog(stage));
            }
            gl.linkProgram(obj);
            if (!gl.getProgramParameter(obj, gl.LINK_STATUS))
                throw new Error(gl.getProgramInfoLog(obj));
            programs.set(key, obj);
            return obj;
        } catch (e) {
            gl.deleteProgram(obj);
            throw e;
        }
    }
    function check() {
        const error = gl.getError();
        if (error !== gl.NO_ERROR || gl.isContextLost())
            throw new Error("WebGL 2 采样失败 (" + error + ")。请关闭对比并尝试较小的贴图。");
    }
    function upload(chain, unit) {
        const obj = gl.createTexture();
        const { w, h, count } = chain[0],
            dual = count === 2;
        const type = dual ? gl.TEXTURE_2D_ARRAY : gl.TEXTURE_2D;
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(type, obj);
        try {
            gl.texParameteri(type, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
            gl.texParameteri(type, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
            for (const dir of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
                gl.texParameteri(type, dir, gl.REPEAT);
            if (dual) gl.texStorage3D(type, chain.length, gl.RGBA8, w, h, 2);
            else gl.texStorage2D(type, chain.length, gl.RGBA8, w, h);
            chain.forEach(({ w, h, pixels }, i) => {
                if (dual)
                    gl.texSubImage3D(type, i, 0, 0, 0, w, h, 2, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
                else gl.texSubImage2D(type, i, 0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
            });
            check();
            return obj;
        } catch (e) {
            gl.deleteTexture(obj);
            throw e;
        }
    }
    function render(test) {
        const index = modes.indexOf(el("glMode").value);
        const chain = maps[index],
            dual = chain[0].count === 2;
        if (!original) original = upload(maps[0], 0);
        if (index !== candidateIndex) {
            gl.deleteTexture(comparison);
            comparison = upload(chain, 1);
            candidateIndex = index;
        }
        const obj = program(dual, test);
        gl.useProgram(obj);
        const at = (name) => gl.getUniformLocation(obj, name);
        const lod = Math.fround(+el("glLod").value);
        const d = direction(+el("glAngle").value, +el("glView").value);
        gl.uniform1i(at("material"), 1);
        gl.uniform3f(at("viewDir"), d.vx, 0, d.vz);
        gl.uniform3f(at("lightDir"), d.x, 0, d.z);
        gl.uniform1f(at("lod"), lod);
        if (test) {
            if (!target) {
                target = gl.createFramebuffer();
                gl.bindFramebuffer(gl.FRAMEBUFFER, target);
                gl.activeTexture(gl.TEXTURE2);
                attachment = gl.createTexture();
                gl.bindTexture(gl.TEXTURE_2D, attachment);
                gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32UI, 32, 32);
                gl.framebufferTexture2D(
                    gl.FRAMEBUFFER,
                    gl.COLOR_ATTACHMENT0,
                    gl.TEXTURE_2D,
                    attachment,
                    0,
                );
            } else gl.bindFramebuffer(gl.FRAMEBUFFER, target);
            if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE)
                throw new Error("当前 WebGL 2 实现不支持整数读回。");
            gl.viewport(0, 0, 32, 32);
        } else {
            gl.bindFramebuffer(gl.FRAMEBUFFER, null);
            gl.viewport(0, 0, canvas.width, canvas.height);
            const ratio = ((canvas.width / canvas.height) * chain[0].h) / chain[0].w;
            gl.uniform2f(at("scale"), Math.min(1, ratio), Math.min(1, 1 / ratio));
            gl.uniform2f(at("extent"), canvas.width, canvas.height);
            gl.uniform1i(at("original"), 0);
            gl.uniform1f(at("split"), +el("glSplit").value / 100);
            gl.uniform1f(at("offset"), +el("glOffset").value / 100);
            gl.uniform1f(at("gain"), 2 ** Number(el("gain").value));
        }
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        check();
        if (!test) return;
        const raw = new Uint32Array(32 * 32 * 4);
        gl.readPixels(0, 0, 32, 32, gl.RGBA_INTEGER, gl.UNSIGNED_INT, raw);
        check();
        const gpu = new Float32Array(raw.buffer),
            lo = Math.floor(lod),
            f = lod - lo;
        const scratch = { w: 1, h: 1, count: dual ? 2 : 1, pixels: new Float64Array(dual ? 8 : 4) };
        let total = 0,
            worst = 0;
        for (let i = 0; i < 1024; i++) {
            const x = i % 32,
                y = i >> 5;
            const u = x < 2 ? ((x + 4095) % 4096) / 4096 : ((1597 * i) % 4096) / 4096;
            const v = y < 2 ? (1 - y) / 4096 : ((2657 * i) % 4096) / 4096;
            scratch.pixels.fill(0);
            bilinear(chain[lo], u, v, 1 - f, scratch.pixels);
            if (f) bilinear(chain[lo + 1], u, v, f, scratch.pixels);
            const delta = Math.abs(Math.log1p(shade(scratch, 0, d)) - Math.log1p(gpu[4 * i]));
            if (raw[4 * i + 3] !== 1 || !Number.isFinite(delta))
                throw new Error("读回结果不完整。");
            total += delta * delta;
            worst = Math.max(worst, delta);
        }
        return { rms: Math.sqrt(total / 1024), worst };
    }
    function clearResult() {
        el("glRms").textContent = el("glMax").textContent = "—";
    }
    function fail(e) {
        el("glBody").hidden = true;
        el("glError").textContent = e.message + " 主界面的 CPU 预览和导出仍可使用。";
    }
    function draw() {
        if (!dialog.open || el("glBody").hidden) return;
        try {
            render(false);
        } catch (e) {
            fail(e);
        }
    }
    function refresh() {
        el("glDivider").style.left = el("glSplit").value + "%";
        for (const [name, suffix] of [
            ["glLod", ""],
            ["glView", "°"],
            ["glAngle", "°"],
            ["glOffset", "%"],
        ])
            el(name).previousElementSibling.textContent = el(name).value + suffix;
        cancelAnimationFrame(pending);
        pending = requestAnimationFrame(draw);
    }
    function verify() {
        try {
            const { rms, worst } = render(true);
            el("glRms").textContent = rms.toFixed(6);
            el("glMax").textContent = worst.toFixed(6);
            return { rms, worst };
        } catch (e) {
            fail(e);
        } finally {
            if (gl) gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        }
    }
    for (const id of ["glSplit", "glLod", "glView", "glAngle", "glOffset", "glMode"])
        el(id).oninput = () => {
            if (id !== "glSplit" && id !== "glOffset") clearResult();
            refresh();
        };
    el("glCheck").onclick = verify;
    el("shader").onclick = () => {
        dialog.showModal();
        el("glError").textContent = "";
        el("glBody").hidden = false;
        try {
            gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false });
            if (!gl || gl.isContextLost()) throw new Error("当前浏览器没有可用的 WebGL 2 上下文。");
            if (Math.max(maps[0][0].w, maps[0][0].h) > gl.getParameter(gl.MAX_TEXTURE_SIZE))
                throw new Error("贴图边长超过当前设备的 WebGL 2 限制。");
            el("glName").textContent = el("title").textContent;
            const choice = oneLayer ? assessment.single : assessment.selected;
            el("glMode").value = choice === "fit" ? (oneLayer ? "joint" : "dual") : choice;
            el("glSplit").value = 50;
            el("glOffset").value = 0;
            el("glLod").max = maps[0].length - 1;
            el("glLod").value = el("lod").value;
            el("glAngle").value = el("angle").value;
            el("glView").value = el("view").value;
            clearResult();
            refresh();
        } catch (e) {
            fail(e);
        }
    };
    function dispose() {
        cancelAnimationFrame(pending);
        if (gl) {
            gl.deleteTexture(original);
            gl.deleteTexture(comparison);
            gl.deleteTexture(attachment);
            gl.deleteFramebuffer(target);
        }
        candidateIndex = original = comparison = target = attachment = null;
    }
    dialog.onclose = dispose;
    canvas.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        programs.clear();
        dispose();
        fail(new Error("着色器上下文丢失，请关闭对比并重试。"));
    });
    return {
        set(chains) {
            dispose();
            maps = chains;
        },
        verify,
    };
})();
