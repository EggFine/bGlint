// WebGL 2 material lab. Rendering and independent measurements share the
// indexed mesh, UV gradients and shipped GGX implementation.
const Scene = (() => {
    const dialog = el("scene"),
        canvas = el("render");
    const choice = el("scChoice"),
        mesh = el("scMesh"),
        split = el("scSplit");
    const af = el("scAF"),
        taa = el("scTAA"),
        play = el("scPlay"),
        run = el("scRun"),
        timingButton = el("scTime");
    const probeW = 192,
        probeH = 108,
        frames = 12;
    const vertex = `#version 300 es
        layout(location=0) in vec3 position;
        layout(location=1) in vec3 normal;
        layout(location=2) in vec4 tangent;
        layout(location=3) in vec2 texcoord;
        uniform mat3 view, previousView;
        uniform vec3 lens;
        uniform vec4 jitter;
        uniform float repeatCount;
        out vec3 P, N;
        out vec4 T, prior;
        out vec2 uv;
        vec4 project(mat3 basis, vec2 shift) {
            vec3 q = transpose(basis)*position;
            float z = lens.x-q.z;
            // 0.1 ... 20 view-space depth
            return vec4(q.xy*lens.yz + shift*z, (20.1*z-4.)/19.9, z);
        }
        void main() {
            P=position; N=normal; T=tangent; uv=texcoord*repeatCount;
            gl_Position = project(view, jitter.xy);
            prior = project(previousView, jitter.zw);
        }`;
    const surface = `
        in vec3 P, N;
        in vec4 T, prior;
        in vec2 uv;
        uniform vec3 eye, light, tint;
        uniform float metallic, divider;
        uniform bool environment;
        uniform sampler2D leftMap, sourceMap;
        #ifdef DUAL
        uniform sampler2DArray rightMap;
        #else
        uniform sampler2D rightMap;
        #endif
        #ifdef PAIR
        uniform sampler2D roughMap;
        #endif
        #ifdef PROBE
        layout(location=0) out uvec4 metrics;
        #ifdef RADIAL
        layout(location=1) out uvec4 controls;
        layout(location=2) out uvec4 lighting;
        layout(location=3) out uvec4 filtered;
        #endif
        #else
        layout(location=0) out vec4 color;
        #ifndef PROFILE
        layout(location=1) out vec4 motion;
        #endif
        #endif

        // Analytical proxy for a studio HDR environment. Integrate spherical
        // Gaussian panels with a roughness-dependent, energy-scaled width.
        float panel(vec3 r,vec3 center,float width,float spread) {
            float w=width+spread;
            return width/w * exp((dot(r,normalize(center))-1.)/w);
        }
        vec3 studio(vec3 r,float rough) {
            float s=.003+rough*rough*rough*rough*.68;
            vec3 sky=mix(vec3(.052,.063,.08),vec3(.39,.47,.64),smoothstep(-.12,.9,r.y));
            return sky+vec3(4.7,4.2,3.5)*panel(r,vec3(-1.,.8,.45),.065,s)
                +vec3(2.9,3.8,5.8)*panel(r,vec3(.85,.28,-.6),.035,s)
                +vec3(6.,4.2,2.9)*panel(r,vec3(-.25,.7,-.8),.016,s);
        }
        vec3 shade(mat3 basis,vec3 n,float rough,vec3 v,vec3 l,float skyRough) {
            rough=max(.075,rough);
            vec3 h=normalize(v+l);
            vec3 f0=mix(vec3(.04),tint,metallic);
            vec3 f=f0+(1.-f0)*pow(1.-clamp(dot(v,h),0.,1.),5.);
            float nl=max(0.,dot(n,l));
            vec3 diffuse=tint*(1.-metallic);
            vec3 value=vec3(3.1,2.97,2.8)*(diffuse*nl/3.141593+f*glintGGX(n,rough,v,l,h));
            if(environment) {
                skyRough=max(.075,skyRough);
                vec3 r=basis*reflect(-v,n);
                float grazing=pow(1.-clamp(dot(n,v),0.,1.),5.);
                vec3 fresnel=f0+(max(vec3(1.-skyRough),f0)-f0)*grazing;
                value+=studio(r,skyRough)*fresnel+diffuse*(.17+.12*(basis*n).y);
            }
            return value;
        }
        void main() {
            vec3 z=normalize(N), x=normalize(T.xyz-z*dot(T.xyz,z));
            mat3 basis=mat3(x,cross(z,x)*T.w,z);
            vec3 v=transpose(basis)*normalize(eye-P);
            vec3 l=transpose(basis)*light;
            vec2 dx=dFdx(uv),dy=dFdy(uv);
            #ifndef PROFILE
            vec4 base=textureGrad(leftMap,uv,dx,dy);
            vec3 baseN=normalize(base.rgb*2.-1.);
            #endif
            #ifdef DUAL
            vec4 a=textureGrad(rightMap,vec3(uv,0.),dx,dy);
            vec4 b=textureGrad(rightMap,vec3(uv,1.),dx,dy);
            #else
            vec4 a=textureGrad(rightMap,uv,dx,dy);
            #if defined(PAIR) && (defined(RADIAL) || defined(DIRECTIONAL))
            a.ba=textureGrad(roughMap,uv,dx,dy).rg;
            #endif
            #if defined(PAIR) && !defined(RADIAL) && !defined(DIRECTIONAL)
            vec3 n=glintNormal(a.rg);
            float rough=textureGrad(roughMap,uv,dx,dy).g;
            #elif defined(RADIAL)
            vec3 n=glintRadialNormal(a);
            float rough=glintRadialRoughness(a,n,normalize(v+l),dot(v,l));
            #elif defined(DIRECTIONAL)
            vec3 n=glintNormal(a.rg);
            float rough=glintDirectionalRoughness(a,n,normalize(v+l));
            #else
            vec3 n=normalize(a.rgb*2.-1.);
            float rough=a.a;
            #endif
            #endif
            #ifdef PROBE
            #ifdef CAPTURE
            metrics=floatBitsToUint(vec4(uv,dx));
            controls=floatBitsToUint(vec4(dy,v.xy));
            lighting=floatBitsToUint(vec4(v.z,l));
            filtered=floatBitsToUint(a);
            #else
            // Pixel footprint in UV space. Keep the interpolated frame and
            // light fixed while integrating original texel responses.
            ivec2 extent=textureSize(sourceMap,0);
            float truth=0.;
            vec3 h=normalize(v+l);
            for(int j=0;j<SIDE;++j)for(int i=0;i<SIDE;++i){
                vec2 offset=(vec2(i,j)+.5)/float(SIDE)-.5;
                vec2 q=fract(uv+dx*offset.x+dy*offset.y);
                vec4 p=texelFetch(sourceMap,min(ivec2(q*vec2(extent)),extent-1),0);
                truth+=glintGGX(normalize(p.rgb*2.-1.),p.a,v,l,h);
            }
            float lhs=glintGGX(baseN,base.a,v,l,h);
            #ifdef DUAL
            float rhs=glintEvaluateDual(a,b,v,l);
            #elif defined(RADIAL)
            float rhs=glintEvaluateRadial(a,v,l);
            // One change per diagnostic, on the same hardware-filtered sample.
            float loss=clamp(1.-length(a.rgb*2.-1.),0.,.22);
            float tail=min(a.a,.85*loss);
            float offPeak=1.-smoothstep(.7071067812,.8660254038,dot(n,h));
            float confidence=smoothstep(.5,.8660254038,dot(v,l));
            // Probe attachments only. The production shader stays unchanged.
            float change=tail*offPeak*confidence;
            lighting=floatBitsToUint(vec4(
                glintGGX(n,max(0.,a.a-.5*change),v,l,h),
                glintGGX(n,a.a-change,v,l,h),
                glintGGX(n,max(0.,a.a-1.5*change),v,l,h),0.));
            filtered=floatBitsToUint(a);
            controls=floatBitsToUint(vec4(
                glintGGX(baseN,glintRadialRoughness(a,baseN,h,dot(v,l)),v,l,h),
                glintGGX(n,a.a,v,l,h),
                glintGGX(n,a.a-tail*confidence,v,l,h),
                glintGGX(n,a.a-tail*offPeak,v,l,h)));
            #elif defined(DIRECTIONAL)
            float rhs=glintEvaluateDirectional(a,v,l);
            #else
            float rhs=glintGGX(n,rough,v,l,h);
            #endif
            metrics=uvec4(floatBitsToUint(vec3(lhs,rhs,truth/float(SIDE*SIDE))),1u);
            #endif
            #else
            vec3 radiance;
            #ifndef PROFILE
            if(gl_FragCoord.x<divider)radiance=shade(basis,baseN,base.a,v,l,base.a);
            else
            #endif
            {
                #ifdef DUAL
                radiance=a.a*shade(basis,glintNormal(a.rg),a.b,v,l,a.b)
                    +b.a*shade(basis,glintNormal(b.rg),b.b,v,l,b.b);
                #elif defined(DIRECTIONAL) || defined(RADIAL)
                radiance=shade(basis,n,rough,v,l,a.a);
                #else
                radiance=shade(basis,n,rough,v,l,rough);
                #endif
            }
            color=vec4(radiance/(vec3(1.)+radiance),.1/gl_FragCoord.w);
            #ifndef PROFILE
            motion=vec4(.5*prior.xy/prior.w+.5,prior.w*.1,1.);
            #endif
            #endif
        }`;
    const triangle = `#version 300 es
        out vec2 at;
        void main(){
            at=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));
            gl_Position=vec4(at*2.-1.,0.,1.);
        }`;
    const resolve = `#version 300 es
        precision highp float;
        in vec2 at;
        uniform highp sampler2D image,history,velocity;
        uniform bool reuse;
        uniform float blend, boundary;
        out vec4 result;
        void main(){
            ivec2 p=ivec2(gl_FragCoord.xy);
            vec4 c=texelFetch(image,p,0);
            result=c;
            if(!reuse||c.a>=.999)return;
            vec3 q=texelFetch(velocity,p,0).xyz;
            if(any(lessThan(q.xy,vec2(0.)))||any(greaterThan(q.xy,vec2(1.))))return;
            // A reprojected point must never reuse the opposite material.
            if ((at.x<boundary)!=(q.x<boundary))return;
            if (abs(q.x-boundary)*float(textureSize(image,0).x)<.5)return;
            vec4 old=texture(history,q.xy);
            if(abs(old.a-q.z)>.006)return;
            vec3 lo=c.rgb,hi=c.rgb;
            ivec2 end=textureSize(image,0)-1;
            for(int j=-1;j<=1;++j)for(int i=-1;i<=1;++i){
                ivec2 pixel=clamp(p+ivec2(i,j),ivec2(0),end);
                if (((float(pixel.x)+.5)/(float(end.x)+1.)<boundary)!=(at.x<boundary))continue;
                vec4 tap=texelFetch(image,pixel,0);
                if(abs(tap.a-c.a)<.01){lo=min(lo,tap.rgb);hi=max(hi,tap.rgb);}
            }
            result.rgb=mix(c.rgb,clamp(old.rgb,lo,hi),blend);
        }`;
    const display = `#version 300 es
        precision highp float;
        in vec2 at;
        uniform highp sampler2D accum;
        out vec4 result;
        void main(){
            vec4 c=texture(accum,at);
            vec2 d=at-vec2(.48,.61);
            vec3 bg=vec3(.055,.068,.085)+vec3(.23,.25,.27)*exp(-3.75*dot(d,d));
            float shadow=exp(-dot(pow(abs(at-vec2(.5,.085)),vec2(2.)),vec2(25.,510.)));
            vec3 srgb=pow(max(vec3(0.),c.rgb),vec3(1./2.2));
            result=vec4(c.a>=.999?bg*(1.-.68*shadow):srgb,1.);
        }`;
    let gl, extensions, geometry, main, buffers, probe, profileTarget, models, maps, right, left, selected;
    let timingURL;
    let previous,
        index,
        step,
        raf,
        ticket,
        query,
        timerResult,
        logURL,
        busy = false;
    const programs = new Map(),
        textures = new Map();
    let yaw,
        pitch,
        radius,
        pointer,
        playing = false;
    const width = canvas.width,
        height = canvas.height;
    const note = (text) => {
        el("scNote").textContent = text;
    };
    const alert = (text = "") => {
        el("sceneAlert").hidden = !text;
        el("sceneAlert").textContent = text;
    };
    function program(name, vs, fs) {
        if (programs.has(name)) return programs.get(name);
        const id = gl.createProgram(),
            locations = new Map();
        for (const [stage, source] of [
            [gl.VERTEX_SHADER, vs],
            [gl.FRAGMENT_SHADER, fs],
        ]) {
            const shader = gl.createShader(stage);
            gl.shaderSource(shader, source);
            gl.compileShader(shader);
            if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS))
                throw new Error(gl.getShaderInfoLog(shader));
            gl.attachShader(id, shader);
            gl.deleteShader(shader);
        }
        gl.linkProgram(id);
        if (!gl.getProgramParameter(id, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(id));
        const uniform = (key) => {
            if (!locations.has(key)) locations.set(key, gl.getUniformLocation(id, key));
            return locations.get(key);
        };
        const result = { id, uniform };
        programs.set(name, result);
        return result;
    }
    function meshProgram(kind, test, profile = false) {
        const side = test && el("scSamples").value === "256" ? 16 : 8;
        const name = kind + test + side + profile;
        if (programs.has(name)) return programs.get(name);
        const prefix =
            "#version 300 es\nprecision highp float;\nprecision highp int;\n" +
            "precision highp sampler2D;\nprecision highp sampler2DArray;\n" +
            (kind === "dual" ? "#define DUAL\n" : kind.endsWith("pair") ? "#define PAIR\n" : "") +
            (profile ? "#define PROFILE\n" : "") +
            (kind.startsWith("radial") ? "#define RADIAL\n" : "") +
            (kind.startsWith("directional") ? "#define DIRECTIONAL\n" : "") +
            (test === "capture" ? "#define CAPTURE\n" : "") +
            (test ? "#define PROBE\n#define SIDE " + side + "\n" : "");
        return program(name, vertex, prefix + el("glint-glsl").textContent + surface);
    }
    function target(w, h, count, integer = false, profile = false) {
        const fbo = gl.createFramebuffer(),
            colors = [];
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        const internal = integer ? gl.RGBA32UI : extensions.hdr && !profile ? gl.RGBA16F : gl.RGBA8;
        for (let i = 0; i < count; i++) {
            const tex = gl.createTexture();
            gl.bindTexture(gl.TEXTURE_2D, tex);
            gl.texStorage2D(gl.TEXTURE_2D, 1, internal, w, h);
            for (const param of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER])
                gl.texParameteri(gl.TEXTURE_2D, param, integer ? gl.NEAREST : gl.LINEAR);
            for (const param of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
                gl.texParameteri(gl.TEXTURE_2D, param, gl.CLAMP_TO_EDGE);
            gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, tex, 0);
            colors.push(tex);
        }
        gl.drawBuffers(colors.map((_, i) => gl.COLOR_ATTACHMENT0 + i));
        if (integer || count === 2 || profile) {
            const z = gl.createRenderbuffer();
            gl.bindRenderbuffer(gl.RENDERBUFFER, z);
            gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
            gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, z);
        }
        if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE)
            throw new Error("当前设备不支持所需的离屏帧缓冲。");
        return { fbo, colors };
    }
    function boot() {
        if (gl && !gl.isContextLost() && probe) return;
        gl = canvas.getContext("webgl2", {
            alpha: false,
            antialias: false,
            depth: false,
        });
        if (!gl || gl.isContextLost()) throw new Error("当前浏览器无法运行 WebGL 2，仍可使用主工作台。");
        const ext = (key) => gl.getExtension(key);
        const device = ext("WEBGL_debug_renderer_info");
        extensions = {
            hdr: ext("EXT_color_buffer_float"),
            af: ext("EXT_texture_filter_anisotropic"),
            timer: ext("EXT_disjoint_timer_query_webgl2"),
            bc5: ext("EXT_texture_compression_rgtc"),
            bc7: ext("EXT_texture_compression_bptc"),
            renderer: gl.getParameter(device ? device.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
        };
        const max = (extensions.maxAF = extensions.af
            ? gl.getParameter(extensions.af.MAX_TEXTURE_MAX_ANISOTROPY_EXT)
            : 1);
        for (const option of af.options) option.disabled = Number(option.value) > max;
        if (Number(af.value) > max) af.value = "1";
        af.disabled = max === 1;
        el("scDevice").textContent =
            extensions.renderer +
            "　·　" +
            (extensions.hdr ? "RGBA16F" : "RGBA8") +
            "　·　AF " +
            max +
            "×　·　" +
            (extensions.timer ? "支持 GPU 计时" : "GPU 计时不可用");
        models = new Map();
        main = target(width, height, 2);
        buffers = [target(width, height, 1), target(width, height, 1)];
        profileTarget = null;
        probe = target(probeW, probeH, 4, true);
    }
    function geometryFor(name) {
        if (models.has(name)) return models.get(name);
        const { vertices, indices } = sceneMesh(name);
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
        let offset = 0;
        [3, 3, 4, 2].forEach((n, i) => {
            gl.enableVertexAttribArray(i);
            gl.vertexAttribPointer(i, n, gl.FLOAT, false, 48, offset);
            offset += n * 4;
        });
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
        const result = { vao, count: indices.length };
        models.set(name, result);
        return result;
    }
    function compressed(data) {
        // Only accept complete, tightly sized mip chains from this Studio bake.
        const d = new DataView(data),
            u = (i) => d.getUint32(i, true);
        let w = u(20),
            h = u(24);
        const fmt = u(12),
            levels = [];
        if (![141, 145].includes(fmt) || w !== maps[0][0].w || h !== maps[0][0].h || u(40) !== maps[0].length)
            throw new Error("压缩贴图尺寸或格式不匹配。");
        for (let i = 0; i < u(40); ++i) {
            const offset = u(80 + 24 * i),
                length = u(88 + 24 * i);
            if (length !== 16 * Math.ceil(w / 4) * Math.ceil(h / 4)) throw new Error("压缩层长度错误。");
            levels.push({ w, h, pixels: new Uint8Array(data, offset, length), fmt });
            w = Math.max(1, w >> 1);
            h = Math.max(1, h >> 1);
        }
        return levels;
    }
    function upload(key, chain) {
        if (textures.has(key)) return textures.get(key);
        const { w, h, count, fmt } = chain[0];
        if (Math.max(w, h) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) throw new Error("纹理超出设备大小上限。");
        const array = count === 2,
            type = array ? gl.TEXTURE_2D_ARRAY : gl.TEXTURE_2D;
        const id = gl.createTexture();
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(type, id);
        gl.texParameteri(type, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(type, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        if (array) gl.texStorage3D(type, chain.length, gl.RGBA8, w, h, 2);
        else if (!fmt) gl.texStorage2D(type, chain.length, gl.RGBA8, w, h);
        for (const [i, l] of chain.entries()) {
            if (fmt) {
                const code =
                    fmt === 141
                        ? extensions.bc5.COMPRESSED_RED_GREEN_RGTC2_EXT
                        : extensions.bc7.COMPRESSED_RGBA_BPTC_UNORM_EXT;
                gl.compressedTexImage2D(type, i, code, l.w, l.h, 0, l.pixels);
            } else if (array)
                gl.texSubImage3D(type, i, 0, 0, 0, l.w, l.h, 2, gl.RGBA, gl.UNSIGNED_BYTE, l.pixels);
            else gl.texSubImage2D(type, i, 0, 0, l.w, l.h, gl.RGBA, gl.UNSIGNED_BYTE, l.pixels);
        }
        const err = gl.getError();
        if (err !== gl.NO_ERROR) {
            gl.deleteTexture(id);
            throw new Error("纹理上传失败（" + err + "），可切换未压缩结果。");
        }
        const texture = { id, type };
        textures.set(key, texture);
        return texture;
    }
    function configure() {
        geometry = geometryFor(mesh.value);
        el("scDegrees").textContent = el("scLight").value + "°";
        left = el("scBase").value;
        if (left === "single") left = assessment.single;
        selected = choice.value;
        if (selected === "single") selected = assessment.single;
        if (selected === "auto") selected = oneLayer ? assessment.single : assessment.selected;
        el("scLeft").textContent = labels[left];
        el("scRight").textContent = labels[selected];
        upload("fit", maps[0]);
        upload(left, maps[modes.indexOf(left)]);
        if (selected === "bc") {
            const { planes, report } = Compression.current;
            right = (report.angular_method || "") + (planes.length === 2 ? "pair" : "single");
            upload("bc", compressed(planes[0]));
            if (planes.length === 2) upload("rough", compressed(planes[1]));
            el("scRight").textContent = report.format.toUpperCase() + " · " + labels[report.angular_method || report.selected];
        } else {
            right = ["dual", "directional", "radial"].includes(selected) ? selected : "single";
            upload(selected, maps[modes.indexOf(selected)]);
        }
        if (extensions.af)
            for (const { type, id } of textures.values()) {
                gl.bindTexture(type, id);
                gl.texParameterf(type, extensions.af.TEXTURE_MAX_ANISOTROPY_EXT, Number(af.value));
            }
        meshProgram(right, false);
    }
    const radians = (x) => (x * Math.PI) / 180;
    function camera(angle, tilt) {
        const c = Math.cos(angle),
            s = Math.sin(angle),
            x = Math.sin(tilt),
            z = Math.cos(tilt);
        return [c, 0, -s, -s * x, z, -c * x, s * z, x, c * z];
    }
    function bind(loc, slot, tex, type = gl.TEXTURE_2D) {
        gl.activeTexture(gl.TEXTURE0 + slot);
        gl.bindTexture(type, tex);
        gl.uniform1i(loc, slot);
    }
    function drawMesh(view, offset, test, profileSide = null, degrees = Number(el("scLight").value)) {
        const profile = profileSide !== null;
        const f = profile ? profileTarget : test ? probe : main;
        const kind = profileSide === 0 ? "single" : right;
        gl.bindFramebuffer(gl.FRAMEBUFFER, f.fbo);
        gl.viewport(0, 0, test ? probeW : width, test ? probeH : height);
        gl.enable(gl.DEPTH_TEST);
        gl.clear(gl.DEPTH_BUFFER_BIT);
        if (test) {
            const count = test === "capture" || kind === "radial" ? 4 : 1;
            gl.drawBuffers(probe.colors.map((_, i) => i < count ? gl.COLOR_ATTACHMENT0 + i : gl.NONE));
            gl.readBuffer(gl.COLOR_ATTACHMENT0);
            gl.clearBufferuiv(gl.COLOR, 0, new Uint32Array(4));
        }
        else {
            gl.clearBufferfv(gl.COLOR, 0, [0, 0, 0, 1]);
            if (!profile) gl.clearBufferfv(gl.COLOR, 1, [0, 0, 0, 0]);
        }
        const { id, uniform: u } = meshProgram(kind, test, profile);
        gl.useProgram(id);
        gl.bindVertexArray(geometry.vao);
        const back = previous || { view, offset };
        gl.uniformMatrix3fv(u("view"), false, view);
        gl.uniformMatrix3fv(u("previousView"), false, back.view);
        gl.uniform4f(u("jitter"), ...offset, ...back.offset);
        gl.uniform3f(u("lens"), radius, (2.45 * height) / width, 2.45);
        gl.uniform3f(u("eye"), radius * view[6], radius * view[7], radius * view[8]);
        gl.uniform1f(u("repeatCount"), Number(el("scRepeat").value));
        const a = radians(degrees);
        gl.uniform3f(u("light"), Math.sin(a) * 0.8, 0.6, Math.cos(a) * 0.8);
        const surfaceName = el("scTint").value;
        const colors = {
            copper: [0.91, 0.39, 0.17],
            silver: [0.72, 0.76, 0.81],
            ceramic: [0.05, 0.22, 0.37],
        };
        gl.uniform3fv(u("tint"), colors[surfaceName]);
        gl.uniform1f(u("metallic"), surfaceName === "ceramic" ? 0 : 0.94);
        gl.uniform1i(u("environment"), Number(!profile && el("scEnv").checked));
        gl.uniform1f(u("divider"), (Number(split.value) * width) / 100);
        const use = (name, i, key) => {
            const texture = textures.get(key);
            bind(u(name), i, texture.id, texture.type);
        };
        if (!profile) use("leftMap", 0, left);
        use("rightMap", 1, profileSide === 0 ? left : selected);
        if (test) use("sourceMap", 2, "fit");
        if (kind.endsWith("pair")) use("roughMap", 3, "rough");
        gl.drawElements(gl.TRIANGLES, geometry.count, gl.UNSIGNED_SHORT, 0);
        gl.bindVertexArray(null);
        gl.disable(gl.DEPTH_TEST);
    }
    const halton = [
        [0, -1 / 6],
        [-0.25, 1 / 6],
        [0.25, -7 / 18],
        [-0.375, -1 / 18],
        [0.125, 5 / 18],
        [-0.125, -5 / 18],
        [0.375, 1 / 18],
        [-0.4375, 7 / 18],
    ];
    function draw() {
        const view = camera(yaw, pitch),
            jitter = halton[step % halton.length];
        const offset = taa.checked ? [(2 * jitter[0]) / width, (2 * jitter[1]) / height] : [0, 0];
        const timer = extensions.timer;
        if (timer && gl.getParameter(timer.GPU_DISJOINT_EXT)) {
            if (query) gl.deleteQuery(query);
            query = timerResult = null;
        } else if (timer && query && gl.getQueryParameter(query, gl.QUERY_RESULT_AVAILABLE)) {
            timerResult = gl.getQueryParameter(query, gl.QUERY_RESULT) / 1e6;
            gl.deleteQuery(query);
            query = null;
        }
        const timing = timer && !query;
        if (timing) {
            query = gl.createQuery();
            gl.beginQuery(timer.TIME_ELAPSED_EXT, query);
        }
        drawMesh(view, offset, false);
        const work = program("resolve", triangle, resolve);
        gl.bindFramebuffer(gl.FRAMEBUFFER, buffers[index].fbo);
        gl.useProgram(work.id);
        bind(work.uniform("image"), 0, main.colors[0]);
        bind(work.uniform("velocity"), 1, main.colors[1]);
        bind(work.uniform("history"), 2, buffers[1 - index].colors[0]);
        gl.uniform1i(work.uniform("reuse"), Number(taa.checked && Boolean(previous)));
        gl.uniform1f(work.uniform("boundary"), Number(split.value) / 100);
        gl.uniform1f(work.uniform("blend"), Math.min(0.875, step / (step + 1)));
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        const screen = program("display", triangle, display);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.useProgram(screen.id);
        bind(screen.uniform("accum"), 0, buffers[index].colors[0]);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        if (timing) gl.endQuery(timer.TIME_ELAPSED_EXT);
        previous = { view, offset };
        index = 1 - index;
        step++;
        el("scView").textContent =
            geometry.count / 3 +
            " tris  ·  " +
            (taa.checked ? "TAA " + Math.min(step, 8) + "/8" : "TAA off") +
            (timerResult === null ? "" : "  ·  GPU " + timerResult.toFixed(2) + " ms") +
            (medianInterval() === null ? "" : "  ·  帧间隔 " + medianInterval().toFixed(1) + " ms");
        const err = gl.getError();
        if (err !== gl.NO_ERROR) throw new Error("WebGL 绘制失败（" + err + "）。");
    }

    // Display browser frame pacing separately from optional hardware timer queries.
    const intervals = [];
    function medianInterval() {
        if (intervals.length < 8) return null;
        const times = intervals.slice().sort((x, y) => x - y),
            i = times.length >> 1;
        return (times[i] + times[(times.length - 1) >> 1]) * 0.5;
    }
    function clearTiming() {
        if (query) gl.deleteQuery(query);
        query = timerResult = null;
        intervals.length = 0;
        lastTime = 0;
    }
    let lastTime = 0;
    function toggle(on) {
        playing = on;
        play.setAttribute("aria-pressed", on);
        play.textContent = on ? "暂停" : "环绕";
        lastTime = 0;
    }
    function frame(now) {
        if (!dialog.open || busy) return;
        if (playing && lastTime) {
            const elapsed = now - lastTime;
            yaw += Math.min(80, elapsed) * 0.00045;
            if (elapsed > 0 && elapsed < 1000 && !document.hidden) {
                intervals.push(elapsed);
                if (intervals.length > 60) intervals.shift();
            } else intervals.length = 0;
        }
        lastTime = now;
        try {
            draw();
            if (playing || (taa.checked && step < 8)) raf = requestAnimationFrame(frame);
        } catch (e) {
            toggle(false);
            alert(e.message);
        }
    }
    function refresh(clear = true) {
        if (!dialog.open || busy) return;
        if (clear) {
            previous = null;
            step = 0;
            el("scView").textContent = "";
        }
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(frame);
    }
    const timingNote = (text) => {
        el("scTimeNote").textContent = text;
    };
    function clearCost() {
        if (timingURL) URL.revokeObjectURL(timingURL);
        timingURL = null;
        el("scTimeExport").removeAttribute("href");
        el("scTimeExport").setAttribute("aria-disabled", "true");
        el("scMedian").textContent = el("scP95").textContent = "—";
        timingNote(
            extensions?.timer
                ? "设备计时　·　每侧单独绘制，预热后交替测量 24 对画面。"
                : "同步计时　·　含 CPU 提交与读回，无法单独测量 GPU。",
        );
    }
    function showHeat(highlights, motion, report, temporal = false) {
        const maps = temporal ? motion : highlights;
        const button = el("scMotion");
        el("scMapTitle").textContent = temporal ? "帧间误差变化" : "高光误差变化";
        el("scMap").setAttribute("aria-label", el("scMapTitle").textContent);
        button.textContent = temporal ? "查看高光误差图" : "查看帧间误差图";
        button.setAttribute("aria-pressed", String(temporal));
        button.onclick = () => showHeat(highlights, motion, report, !temporal);
        const scores = f => temporal ? f.delta_rmse : f.rmse;
        const slider = el("scFrame"),
            list = report.frames;
        const loss = (f) => scores(f) ? scores(f)[1] - scores(f)[0] : -Infinity;
        const worst = list.reduce((best, f, i) => (loss(f) > loss(list[best]) ? i : best), 0);
        const bad = list.filter((f) => scores(f) && scores(f)[1] > 1.01 * scores(f)[0]).length;
        if (!temporal) report.risk = {
            frames_above_one_percent: bad,
            largest_increase_frame: worst + 1,
        };
        el("scRisk").textContent = temporal
            ? (list.length - 1) + " 对相邻帧中有 " + bad + " 对帧间误差上升超过 1%。"
            : list.length + " 帧中有 " + bad + " 帧高光误差上升超过 1%。";
        slider.min = temporal ? 2 : 1;
        el("scRisk").classList.toggle("worse", bad > 0);
        slider.max = list.length;
        slider.value = worst + 1;
        slider.oninput = () => {
            const index = Number(slider.value) - 1,
                f = list[index];
            const ctx = el("scMap").getContext("2d");
            const image = ctx.createImageData(probeW, probeH);
            for (let i = 0; i < maps[index].length; i++) {
                const d = maps[index][i];
                const k = 4 * ((probeH - 1 - Math.floor(i / probeW)) * probeW + (i % probeW));
                const t = Math.min(1, Math.abs(d) / Math.max(1e-6, temporal ? report.delta_log_rmse[0] : report.log_rmse[0]));
                image.data[k] = 15 + t * (d > 0 ? 240 : 26);
                image.data[k + 1] = 21 + t * (d > 0 ? 102 : 205);
                image.data[k + 2] = 26 + t * (d > 0 ? 22 : 178);
                image.data[k + 3] = 255;
            }
            ctx.putImageData(image, 0, 0);
            el("scDetail").textContent =
                "第 " + (temporal ? (Number(slider.value)-1) + " → " : "") +
                slider.value +
                " 帧　灯光 " +
                f.light_degrees.toFixed(1) +
                "°　左 / 右　" +
                scores(f).map((x) => x.toFixed(5)).join(" / ");
        };
        slider.oninput();
        el("scHeat").hidden = false;
    }
    el("scJumpPair").onclick = () => {
        const target = el("scAngles").value;
        if (!target || el("scHeat").hidden) return;
        if (el("scMotion").getAttribute("aria-pressed") !== "true") el("scMotion").click();
        const slider = el("scFrame");
        slider.value = target;
        slider.oninput();
        el("scHeat").scrollIntoView({block:"nearest"});
    };
    function clearMetrics() {
        el("scHeat").hidden = true;
        el("scVerdict").hidden = true;
        Motion.clear();
        el("scFrame").oninput = null;
        el("scMotion").onclick = null;
        clearCost();
        if (logURL) URL.revokeObjectURL(logURL);
        logURL = null;
        el("scExport").removeAttribute("href");
        el("scExport").setAttribute("aria-disabled", "true");
        el("scRms").textContent = el("scDelta").textContent = "—";
        el("scNote").classList.remove("worse");
        note("拖动旋转，滚轮缩放。测量使用独立的 12 帧直射高光轨迹。");
    }
    function reset() {
        clearTiming();
        yaw = mesh.value === "bottle" ? Math.PI : 0.54;
        pitch = mesh.value === "plane" ? 0.36 : 0.24;
        radius = mesh.value === "plane" ? 3.3 : 3.45;
        toggle(false);
        clearMetrics();
        refresh();
    }
    function lock(state, timing = false) {
        busy = state;
        run.disabled = state && timing;
        timingButton.disabled = state && !timing;
        run.textContent = state && !timing ? "取消测量" : "测量移动误差";
        timingButton.textContent = state && timing ? "取消计时" : "测量绘制耗时";
        for (const e of dialog.querySelectorAll(
            ".sceneControls input,.sceneControls select,.scTransport button,.scTransport input,.scTransport select",
        ))
            e.disabled = state;
        af.disabled = state || !(extensions?.maxAF > 1);
    }
    function cancel() {
        ++ticket;
        lock(false);
    }
    function pose(i, count) {
        const t = i / (count - 1);
        return [yaw + 0.32 * t, pitch + 0.045 * Math.sin(Math.PI * t)];
    }
    async function profile() {
        if (busy) {
            cancel();
            timingNote("已取消计时。");
            refresh();
            return;
        }
        toggle(false);
        clearTiming();
        clearCost();
        lock(true, true);
        cancelAnimationFrame(raf);
        const job = ++ticket,
            count = 24;
        try {
            if (!profileTarget) profileTarget = target(width, height, 1, false, true);
            const sweep = el("scTimePath").value === "light";
            const path = Array.from({ length: count }, (_, i) => sweep ? [yaw, pitch] : pose(i, count));
            const lights = Array.from({ length: count }, (_, i) =>
                sweep ? -148 + 180 * i / (count - 1) : Number(el("scLight").value));
            const active = () => job === ticket && dialog.open;
            const measurements = await timeDrawPairs({
                gl,
                timer: extensions.timer,
                active,
                count,
                draw: (side, i) => drawMesh(camera(...path[i]), [0, 0], false, side, lights[i]),
                progress: (i, n, warm) => timingNote((warm ? "预热 " : "交替计时 ") + (i + 1) + " / " + n),
            });
            if (!active()) return;
            const stats = measurements.gpu_ms ?? measurements.sync_ms;
            const report = {
                version: assets.version,
                inputs: names.slice(),
                renderer: extensions.renderer,
                software_renderer_detected:
                    /SwiftShader|llvmpipe|softpipe|software rasterizer|Microsoft Basic Render/i.test(
                        extensions.renderer,
                    ),
                mesh: mesh.value,
                triangles: geometry.count / 3,
                resolution: [width, height],
                framebuffer: "RGBA8",
                lighting: "direct",
                taa: false,
                environment: false,
                left,
                right: selected,
                texture_size: [maps[0][0].w, maps[0][0].h],
                peak_source: ["directional", "radial"].includes(selected) ? assessment.single : null,
                compression: selected === "bc" ? Compression.current.report : null,
                channel: el("channel").value,
                flip_y: el("flip").checked,
                tint: el("scTint").value,
                repeat: Number(el("scRepeat").value),
                anisotropy: Number(af.value),
                light_degrees: Number(el("scLight").value),
                distance: radius,
                motion_path: sweep ? "light" : "camera",
                light_path_degrees: lights,
                camera_yaw_pitch_radians: path,
                ...measurements,
            };
            timingURL = URL.createObjectURL(
                new Blob([JSON.stringify(report, null, 2)], {
                    type: "application/json",
                }),
            );
            el("scTimeExport").href = timingURL;
            el("scTimeExport").removeAttribute("aria-disabled");
            for (const [id, key] of [
                ["scMedian", "median_ms"],
                ["scP95", "p95_ms"],
            ])
                el(id).textContent = stats.map((row) => row[key].toFixed(3)).join(" / ");
            timingNote(
                (report.software_renderer_detected ? "软件渲染　·　" : "") +
                    (measurements.gpu_ms ? "设备计时查询" : "同步耗时（含 CPU 与读回）") +
                    "　·　24 对独立绘制　·　960 × 540　·　直射光",
            );
        } catch (e) {
            if (job === ticket) timingNote(e.message);
        } finally {
            if (job === ticket) {
                lock(false);
                refresh();
            }
        }
    }
    function readProbe(index, x, y, w = 1, h = 1) {
        const data = new Uint32Array(4 * w * h);
        gl.readBuffer(gl.COLOR_ATTACHMENT0 + index);
        gl.readPixels(x, y, w, h, gl.RGBA_INTEGER, gl.UNSIGNED_INT, data);
        if (gl.getError() !== gl.NO_ERROR) throw new Error("无法读取诊断数据。");
        return new Float32Array(data.buffer);
    }
    function capture(frame, k, reference, radial) {
        const x = k % probeW, y = Math.floor(k / probeW);
        gl.enable(gl.SCISSOR_TEST);
        gl.scissor(x, y, 1, 1);
        try {
            drawMesh(camera(frame.yaw, frame.pitch), [0, 0], "capture", null, frame.light_degrees);
            const data = [0, 1, 2, 3].flatMap(i => [...readProbe(i, x, y)]);
            return Motion.reference(data, maps[0][0], Number(el("scSamples").value), reference, radial);
        } finally {
            gl.disable(gl.SCISSOR_TEST);
            gl.readBuffer(gl.COLOR_ATTACHMENT0);
        }
    }
    async function measure(sweep = false, track = null, factor = 1) {
        if (busy) {
            cancel();
            note("已取消测量。");
            refresh();
            return;
        }
        toggle(false);
        clearMetrics();
        lock(true);
        cancelAnimationFrame(raf);
        const job = ++ticket;
        const path = [],
            heat = [], motionHeat = [],
            w = probeW,
            h = probeH;
        const controls = right === "radial" ? new Motion.Controls() : null;
        const gains = controls && new Motion.Controls();
        let maxDrift = 0;
        const sums = [0, 0],
            deltas = [0, 0];
        let count = 0,
            pairs = 0,
            prior = null;
        try {
            const poses = track ? track.frames : Array.from({length: frames}, (_,i) => {
                const angles = sweep && sweep !== 2 ? [yaw,pitch] : pose(i,frames);
                const light = sweep ? (sweep<0 ? -148+180*i/(frames-1) : 32-180*i/(frames-1)) : Number(el("scLight").value);
                return [...angles,light];
            });
            const samples=Motion.expand(poses,factor);
            const angular = controls && Motion.kind(samples) === "light" && left === assessment.single
                ? new Motion.Angular(w*h) : null;
            for (let i = 0; i < samples.length; ++i) {
                note("测量直射高光　" + (i + 1) + " / " + samples.length);
                await new Promise(requestAnimationFrame);
                if (job !== ticket || !dialog.open) return;
                const [theta, phi, degrees] = samples[i];
                const map = new Float32Array(w * h);
                heat.push(map);
                const changes = new Float32Array(w*h);
                motionHeat.push(changes);
                drawMesh(camera(theta, phi), [0, 0], true, null, degrees);
                const raw = new Uint32Array(w * h * 4),
                    values = new Float32Array(raw.buffer);
                gl.readPixels(0, 0, w, h, gl.RGBA_INTEGER, gl.UNSIGNED_INT, raw);
                if (gl.getError() !== gl.NO_ERROR) throw new Error("当前设备不支持整数读回。");
                const variants = controls && readProbe(1, 0, 0, w, h);
                const weights = controls && readProbe(2, 0, 0, w, h);
                const filtered = controls && readProbe(3, 0, 0, w, h);
                let cross = 0, squared = 0;
                let pixels = 0, worst = -Infinity, point = null;
                const per = [0, 0], motion = [0, 0], previousPairs = pairs;
                for (let k = 0; k < raw.length; k += 4) {
                    if (raw[k + 3] !== 1) continue;
                    pixels++;
                    const target = Math.log1p(values[k + 2]);
                    const overlap = prior?.raw[k+3] === 1;
                    if (controls) {
                        if (angular) angular.add(k/4, values[k], values[k+1], target);
                        controls.add(variants,k,target,overlap);
                        gains.add(weights,k,target,overlap);
                        if (overlap) {
                            for (let j=0; j<4; j++)
                                maxDrift=Math.max(maxDrift,Math.abs(filtered[k+j]-prior.filtered[k+j]));
                            const x=prior.values;
                            const ds=Math.log1p(values[k])-Math.log1p(x[k]);
                            const de=ds-(target-Math.log1p(x[k+2]));
                            const dc=Math.log1p(values[k+1])-Math.log1p(x[k+1])-ds;
                            cross+=2*de*dc;
                            squared+=dc*dc;
                        }
                    }
                    for (let j = 0; j < 2; ++j) {
                        const e = Math.log1p(values[k + j]) - target;
                        if (!Number.isFinite(e)) throw new Error("高光读回无效。");
                        per[j] += e * e;
                        map[k / 4] += j ? Math.abs(e) : -Math.abs(e);
                        if (prior && prior.raw[k + 3] === 1) {
                            const d = e - (Math.log1p(prior.values[k + j]) - Math.log1p(prior.values[k + 2]));
                            deltas[j] += d * d;
                            motion[j] += d * d;
                            changes[k/4] += j ? Math.abs(d) : -Math.abs(d);
                            if (j === 0) pairs++;
                            else if (controls && changes[k/4] > worst) {
                                worst = changes[k/4];
                                point = { pixel: k/4, increase: worst,
                                    samples: [prior.values, values].map(p => [p[k+2], p[k+1]]) };
                            }
                        }
                    }
                }
                if (!pixels) throw new Error("当前角度无有效像素，请调整镜头。");
                for (let j = 0; j < 2; j++) sums[j] += per[j];
                count += pixels;
                path.push({
                    yaw: theta,
                    pitch: phi,
                    light_degrees: degrees,
                    pixels,
                    rmse: per.map((x) => Math.sqrt(x / pixels)),
                    overlap: pairs - previousPairs,
                    energy: controls && pairs > previousPairs
                        ? {cross, squared, difference:motion[1]-motion[0]} : null,
                    delta_rmse: pairs > previousPairs ? motion.map((x) => Math.sqrt(x / (pairs - previousPairs))) : null,
                });
                if (controls) controls.finish(variants, point);
                if (gains) gains.finish(weights,null);
                prior = { raw, values, filtered };
            }
            if (!pairs) throw new Error("相邻帧没有重叠覆盖。");
            const rms = sums.map((v) => Math.sqrt(v / count)),
                delta = deltas.map((v) => Math.sqrt(v / pairs));
            const show = (values) => values.map((x) => x.toFixed(5)).join(" / ");
            el("scRms").textContent = show(rms);
            el("scDelta").textContent = show(delta);
            const report = {
                version: assets.version,
                inputs: names.slice(),
                mesh: mesh.value,
                triangles: geometry.count / 3,
                renderer: extensions.renderer,
                preview_gpu_ms: timerResult,
                preview_median_interval_ms: medianInterval(),
                preview_interval_count: intervals.length,
                preview: {
                    resolution: [width, height],
                    environment: el("scEnv").checked,
                    tint: el("scTint").value,
                    taa: taa.checked,
                    split: Number(split.value),
                },
                channel: el("channel").value,
                flip_y: el("flip").checked,
                resolution: [w, h],
                samples_per_pixel: Number(el("scSamples").value),
                peak_source: ["directional", "radial"].includes(selected) ? assessment.single : null,
                lighting: "direct GGX, F=1",
                taa: false,
                left,
                right: selected,
                texture_size: [maps[0][0].w, maps[0][0].h],
                compression: selected === "bc" ? Compression.current.report : null,
                light_degrees: Number(el("scLight").value),
                repeat: Number(el("scRepeat").value),
                anisotropy: Number(af.value),
                distance: radius,
                covered: count,
                overlap: pairs,
                log_rmse: rms,
                delta_log_rmse: delta,
                path: track ? Motion.kind(track.frames) : sweep === 2 ? "joint" : sweep < 0 ? "reverse" : sweep ? "light" : "camera",
                frames: path, sampling_factor: factor,
            };
            if (track) {
                report.track = track.name;
                report.light_degrees = report.path === "camera" ? path[0].light_degrees : null;
            } else if (sweep) report.light_degrees = null;
            report.motion = Motion.compare(report);
            if (controls) {
                const end = report.motion.worst_pair.frame;
                const { pixel, increase, samples } = controls.points[end-1];
                report.diagnosis = {
                    angular: angular?.finish(path.length, sums, count, maxDrift) ?? null,
                    variants: controls.results(count, pairs),
                    gains: gains.results(count,pairs,["half","unit","increased"]),
                    max_filtered_change: maxDrift,
                    energy: {
                        cross:path.reduce((s,f)=>s+(f.energy?.cross||0),0),
                        squared:path.reduce((s,f)=>s+(f.energy?.squared||0),0),
                        difference:deltas[1]-deltas[0],
                    },
                    pair: [end-1, end],
                    pixel_bottom_left: [pixel % w, Math.floor(pixel / w)],
                    change_in_absolute_error: increase,
                    footprints: samples.map(([ref, radial], i) => capture(path[end-2+i], pixel, ref, radial)),
                };
            }
            showHeat(heat, motionHeat, report);
            Motion.display(report, assessment.single);
            logURL = URL.createObjectURL(
                new Blob([JSON.stringify(report, null, 2)], {
                    type: "application/json",
                }),
            );
            el("scExport").href = logURL;
            el("scExport").removeAttribute("aria-disabled");
            const describe = ([base, value]) => {
                if (base === value) return "持平";
                if (!base) return "上升（基准为零）";
                const percent = (100 * Math.abs(value - base)) / base;
                return (
                    (value > base ? "上升 " : "降低 ") + (percent < 0.01 ? "<0.01" : percent.toFixed(2)) + "%"
                );
            };
            el("scNote").classList.toggle("worse", rms[1] > rms[0] || delta[1] > delta[0]);
            note(
                "本轨迹右侧相对左侧　高光误差" +
                    describe(rms) +
                    "，帧间误差" +
                    describe(delta) +
                    "　·　" +
                    count.toLocaleString("zh-CN") +
                    " 个有效像素",
            );
            return report;
        } catch (e) {
            note(e.message);
            if (track) throw e;
        } finally {
            if (job === ticket) {
                lock(false);
                refresh();
            }
        }
    }
    function release() {
        cancelAnimationFrame(raf);
        toggle(false);
        cancel();
        pointer = null;
        clearTiming();
        for (const value of textures.values()) gl.deleteTexture(value.id);
        textures.clear();
        clearMetrics();
    }
    function update() {
        clearTiming();
        clearMetrics();
        try {
            configure();
            alert();
            run.disabled = timingButton.disabled = false;
            refresh();
        } catch (e) {
            toggle(false);
            cancelAnimationFrame(raf);
            run.disabled = timingButton.disabled = true;
            alert(e.message);
        }
    }
    ticket = 0;
    el("openScene").onclick = () => {
        dialog.showModal();
        el("sceneName").textContent = el("title").textContent;
        el("stage").hidden = false;
        try {
            boot();
            index = 0;
            timerResult = null;
            reset();
            const bc = Compression.current;
            const available = bc && extensions.bc7 && (bc.planes.length === 1 || extensions.bc5);
            const option = choice.querySelector('[value="bc"]');
            option.disabled = !available;
            option.textContent = available
                ? bc.report.format.toUpperCase()
                : bc
                  ? "设备不支持 BC"
                  : "请先压缩";
            choice.value = available ? "bc" : "auto";
            update();
        } catch (e) {
            el("stage").hidden = true;
            alert(e.message);
        }
    };
    dialog.addEventListener("close", release);
    canvas.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        release();
        probe = null;
        programs.clear();
        el("stage").hidden = true;
        alert("WebGL 上下文丢失，恢复后请重新打开场景。");
    });
    for (const control of dialog.querySelectorAll(".sceneControls select,.sceneControls input")) {
        control.oninput = () => {
            if (control === mesh) reset();
            update();
        };
    }
    split.oninput = () => {
        el("scRule").style.left = split.value + "%";
        clearTiming();
        refresh();
    };
    el("scGrazing").onclick = () => {
        mesh.value = "plane";
        el("scBase").value = "single";
        choice.value = "directional";
        el("scLight").value = "32";
        el("scSamples").value = "64";
        el("scRepeat").value = "2";
        af.value = extensions.maxAF >= 4 ? "4" : "1";
        split.value = "50";
        el("scRule").style.left = "50%";
        reset();
        update();
        if (!run.disabled) measure();
    };
    el("scReset").onclick = reset;
    play.onclick = () => {
        if (!playing) clearTiming();
        toggle(!playing);
        clearMetrics();
        refresh(false);
    };
    canvas.onpointerdown = (e) => {
        if (busy) return;
        toggle(false);
        clearMetrics();
        canvas.setPointerCapture(e.pointerId);
        clearTiming();
        pointer = [e.clientX, e.clientY, yaw, pitch];
    };
    canvas.onpointermove = (e) => {
        if (!pointer || busy) return;
        yaw = pointer[2] - (e.clientX - pointer[0]) * 0.009;
        pitch = clamp(
            pointer[3] + (e.clientY - pointer[1]) * 0.009,
            mesh.value === "plane" ? 0.055 : -1.35,
            1.35,
        );
        refresh();
    };
    canvas.onlostpointercapture = () => {
        pointer = null;
    };
    canvas.onwheel = (e) => {
        if (busy) return;
        e.preventDefault();
        clearTiming();
        radius = clamp(radius * Math.exp(e.deltaY * 0.001), 1.8, 8);
        clearMetrics();
        refresh();
    };
    el("scTimePath").oninput = clearCost;
    timingButton.onclick = profile;
    el("scDensity").onchange = clearMetrics;
    el("scImport").onclick = () => el("scFile").click();
    let project = [];
    const projectStatus = (s) => el("scFileStatus").textContent = s;
    el("scFile").onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        e.target.value = "";
        try {
            if (file.size > 1024*1024) throw new Error("轨迹文件须小于 1 MiB。");
            project = Motion.parse(JSON.parse(await file.text()));
            el("scProject").replaceChildren(...project.map((t,i) => new Option(t.name, i)));
            el("scReview").hidden = el("scProject").hidden = false;
            projectStatus(project.length + " 条轨迹　·　使用标准镜头距离");
        } catch (error) {
            el("scReview").hidden = el("scProject").hidden = true;
            project = [];
            projectStatus("无法读取项目轨迹。");
        }
    };
    el("scReview").onclick = async () => {
        try {
            const track = project[Number(el("scProject").value)];
            projectStatus(track.name);
            await Scene.check(track, Number(el("scDensity").value));
            if (el("scMotion").getAttribute("aria-pressed") === "false") el("scMotion").click();
        } catch (e) {
            projectStatus(e.message);
        }
    };
    el("scCamera").onclick = () => sweepLight(0);
    el("scJoint").onclick = () => sweepLight(2);
    el("scSweep").onclick = () => sweepLight(1);
    el("scReverse").onclick = () => sweepLight(-1);
    function sweepLight(direction) {
        el("scBase").value = "single";
        choice.value = "radial";
        update();
        if (!run.disabled) measure(direction, null, Number(el("scDensity").value));
    }
    async function checkPair(track, factor, slot) {
        if (busy || !dialog.open || !extensions || track.frames.length !== frames ||
            track.af > extensions.maxAF) throw new Error("轨迹或过滤倍率不可用。");
        for (const [control, value] of [[mesh, track.mesh], [af, track.af],
            [el("scRepeat"), track.repeat], [el("scSamples"), track.samples]]) {
            control.value = value;
            if (control.value !== String(value)) throw new Error("不支持的轨迹参数。");
        }
        taa.checked = false;
        el("scBase").value = "single";
        choice.value = slot;
        reset();
        update();
        if (run.disabled) throw new Error(el("sceneAlert").textContent);
        const result = await measure(0, track, factor);
        if (!result) throw new Error("复核中断。");
        return result;
    }
    run.onclick = () => measure();
    return {
        device() {
            return { renderer: extensions.renderer, maxAF: extensions.maxAF,
                version: gl.getParameter(gl.VERSION), shading: gl.getParameter(gl.SHADING_LANGUAGE_VERSION) };
        },
        check(track, factor = 1) {
            return checkPair(track, factor, "radial");
        },
        // Research-only comparison. The harness installs a separate full
        // conventional chain in this slot. The project gate never calls it.
        checkConventional(track) {
            return checkPair(track, 1, assessment.single === "joint" ? "refine" : "joint");
        },
        set(value) {
            maps = value;
        },
    };
})();
