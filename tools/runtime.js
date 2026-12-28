// Strict reader for bGlint's linear RGBA8 KTX2 profile. No implicit transcoding.
const GlintRuntime = (() => {
    const layouts = new Map([
        ["", ["Single",1]], ["clamp-xyz-r-v1", ["Atlas",1]],
        ["radial-xyz-peak-v1", ["Radial",1]], ["directional-xy-tail-peak-v1", ["Directional",1]],
        ["ellipse-xyz-r-q-v1", ["Ellipse",2]], ["dual-xy-r-weight-v1", ["Specular",2]],
    ]);
    function parse(buffer) {
        const v = new DataView(buffer), bytes = new Uint8Array(buffer);
        const u = i => v.getUint32(i,true);
        const expect = (ok, what) => { if (!ok) throw Error("Invalid bGlint KTX2 · " + what); };
        const hex = (i,n) => Array.from(bytes.subarray(i,i+n), b => b.toString(16).padStart(2,"0")).join("");
        expect(bytes.length >= 104 && hex(0,12) === "ab4b5458203230bb0d0a1a0a", "identifier");
        const width=u(20), height=u(24), levels=u(40), layers=u(32)||1;
        expect(u(12)===37 && u(16)===1 && width && height && width<=8192 && height<=8192 &&
               !u(28) && (u(32)===0 || u(32)===2) && u(36)===1 && !u(44) && !u(64) && !u(68) && !u(72) && !u(76),"profile");
        const full = 1+Math.floor(Math.log2(Math.max(width,height)));
        const dfd=u(48), kv=u(56), size=u(60);
        expect(levels>0 && levels<=full && dfd===80+24*levels && u(52)===92 && kv===dfd+92 &&
               size>=24 && size<=4096 && kv+size<=bytes.length, "metadata bounds");
        // DFD fixed by the writer. Reject sRGB, reordered channels and non-linear transfer.
        expect(hex(dfd,92)==="5c000000000000000200580001000100000000000400000000000000000007000000000000000000ff000000080007010000000000000000ff000000100007020000000000000000ff0000001800070f0000000000000000ff000000","DFD");
        const n=u(kv);
        expect(n>=20 && Math.ceil(n/4)*4+4===size &&
               bytes.subarray(kv+3+n,kv+size).every(x=>x===0),"writer length");
        const tag=new TextDecoder("utf-8",{fatal:true}).decode(bytes.subarray(kv+4,kv+3+n));
        const match=/^KTXwriter\0bGlint (\d+\.\d+\.\d+)(?: \(([-\w]+)\))?$/.exec(tag);
        const spec=match && layouts.get(match[2]||"");
        expect(spec && spec[1]===layers,"shader layout");
        const mode=spec[0], clamp=mode==="Atlas";
        expect(clamp || levels===full,"incomplete chain");
        const chain=[];
        let end=bytes.length;
        for(let i=0;i<levels;i++){
            const p=80+24*i, w=Math.max(1,width>>i), h=Math.max(1,height>>i), length=4*w*h*layers;
            const start=u(p);
            expect(!u(p+4) && start>=kv+size && start%4===0 && start+length===end &&
                   u(p+8)===length && !u(p+12) && u(p+16)===length && !u(p+20),"mip "+i);
            chain.push({w,h,data:new Uint8Array(buffer,start,length)});
            end=start;
        }
        expect(end===kv+size,"payload start");
        return {mode,width,height,layers,chain,clamp,last:levels-1,version:match[1]};
    }
    function upload(gl,info) {
        const {layers,width,height,chain,clamp,last}=info;
        const target=layers===2?gl.TEXTURE_2D_ARRAY:gl.TEXTURE_2D;
        if(Math.max(width,height)>gl.getParameter(gl.MAX_TEXTURE_SIZE)) throw Error("Texture exceeds device limit");
        const texture=gl.createTexture();
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(target,texture);
        gl.pixelStorei(gl.UNPACK_ALIGNMENT,4);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
        if(layers===2) gl.texStorage3D(target,chain.length,gl.RGBA8,width,height,layers);
        else gl.texStorage2D(target,chain.length,gl.RGBA8,width,height);
        chain.forEach(({w,h,data},i)=>{
            if(layers===2) gl.texSubImage3D(target,i,0,0,0,w,h,layers,gl.RGBA,gl.UNSIGNED_BYTE,data);
            else gl.texSubImage2D(target,i,0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,data);
        });
        for(const axis of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])
            gl.texParameteri(target,axis,clamp?gl.CLAMP_TO_EDGE:gl.REPEAT);
        gl.texParameteri(target,gl.TEXTURE_MAX_LEVEL,last);
        gl.texParameteri(target,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(target,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
        if(gl.getError()!==gl.NO_ERROR) {
            gl.deleteTexture(texture);
            throw Error("Texture upload failed");
        }
        return {texture,target};
    }
    function program(gl,info,library) {
        const p=gl.createProgram();
        function add(type,code) {
            const shader=gl.createShader(type);
            gl.shaderSource(shader,"#version 300 es\n"+code);
            gl.compileShader(shader);
            if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)){
                const message=gl.getShaderInfoLog(shader);
                gl.deleteShader(shader);gl.deleteProgram(p);throw Error(message);
            }
            gl.attachShader(p,shader);
            gl.deleteShader(shader);
        }
        add(gl.VERTEX_SHADER,`out vec2 coord;
            void main(){coord=vec2((gl_VertexID<<1)&2, gl_VertexID&2);gl_Position=vec4(coord*2.-1.,0.,1.);}`);
        const evalLod = info.clamp ?
            "glintEvaluateSingle(glintAtlasLod(tex,uv,axis,level,last,taps),v,l)" :
            "glint"+info.mode+"Lod(tex,uv,v,l,level)";
        add(gl.FRAGMENT_SHADER,`precision highp float; precision highp sampler2DArray;
            uniform highp ${info.layers===2?"sampler2DArray":"sampler2D"} tex;
            uniform float lod, azimuth; uniform int last, taps; uniform vec2 axis;
            in vec2 coord; out vec4 color;
            ${library}
            void main(){
                vec2 uv=vec2(coord.x,1.-coord.y);
                float level=clamp(lod,0.,float(last));
                vec3 v=normalize(vec3(.35,.11,1.)), l=normalize(vec3(.52*cos(azimuth),.52*sin(azimuth),1.));
                float f=${evalLod};
                color=vec4(pow(vec3(f/(1.+f)),vec3(1./2.2)),1.);
            }`);
        gl.linkProgram(p);
        if(!gl.getProgramParameter(p,gl.LINK_STATUS)) {
            const message=gl.getProgramInfoLog(p);gl.deleteProgram(p);throw Error(message);
        }
        return p;
    }
    return {parse,upload,program};
})();
