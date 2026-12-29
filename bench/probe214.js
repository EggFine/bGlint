// Shader evaluation of explicit neighborhoods. Native sampler positions are unknown.
// Each row contains 11x11 level-zero cells followed by two chains of 2x2 mip taps.
([include, bytes, offsets, count]) => {
    const gl = document.createElement("canvas").getContext("webgl2", {antialias:false});
    if (!gl) throw new Error("WebGL 2 required");
    function shader(kind, src) {
        const s = gl.createShader(kind);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
    }
    const program = gl.createProgram();
    gl.attachShader(program, shader(gl.VERTEX_SHADER, `#version 300 es
        void main(){
            vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
            gl_Position=vec4(p,0.,1.);
        }`));
    gl.attachShader(program, shader(gl.FRAGMENT_SHADER, `#version 300 es
        precision highp float;
        precision highp int;
        precision highp sampler2DArray;
        precision highp sampler2D;
        uniform highp sampler2D cells;
        uniform highp sampler2D params;
        layout(location=0) out highp uvec4 result;
        ${include}
        vec4 tap(int x, int y){return texelFetch(cells,ivec2(x,y),0);}
        vec4 blend4(int start, int j, vec2 uv) {
            return mix(mix(tap(start,j), tap(start+1,j), uv.x),
                       mix(tap(start+2,j), tap(start+3,j), uv.x), uv.y);
        }
        void main(){
            int j=int(gl_FragCoord.y);
            vec4 box=texelFetch(params,ivec2(0,j),0);
            vec4 uv=texelFetch(params,ivec2(1,j),0);
            vec3 v=normalize(texelFetch(params,ivec2(2,j),0).xyz);
            vec3 l=normalize(texelFetch(params,ivec2(3,j),0).xyz);
            vec4 a=mix(blend4(121,j,uv.xy),blend4(125,j,uv.zw),box.w);
            vec4 b=mix(blend4(129,j,uv.xy),blend4(133,j,uv.zw),box.w);
            float ref=0.;
            for(int y=0;y<11;y++)for(int x=0;x<11;x++){
                vec2 point=vec2(x,y);
                vec2 covered=max(vec2(0.),min(point+1.,box.xy+box.z)-max(point,box.xy));
                ref+=covered.x*covered.y*glintEvaluateSingle(tap(11*y+x,j),v,l);
            }
            result=floatBitsToUint(vec4(glintEvaluateSingle(a,v,l),glintEvaluateRadial(b,v,l),
                                        ref/(box.z*box.z),1.));
        }`));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const make=(unit,w,iformat,format,type,data)=>{
        gl.activeTexture(gl.TEXTURE0+unit);
        const t=gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D,t);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
        gl.texImage2D(gl.TEXTURE_2D,0,iformat,w,count,0,format,type,data);
        return t;
    };
    const packed=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
    make(0,137,gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,packed(bytes));
    make(1,4,gl.RGBA32F,gl.RGBA,gl.FLOAT,new Float32Array(packed(offsets).buffer));
    gl.uniform1i(gl.getUniformLocation(program,"cells"),0);
    gl.uniform1i(gl.getUniformLocation(program,"params"),1);
    const out=make(2,1,gl.RGBA32UI,gl.RGBA_INTEGER,gl.UNSIGNED_INT,null);
    gl.bindFramebuffer(gl.FRAMEBUFFER,gl.createFramebuffer());
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,out,0);
    gl.viewport(0,0,1,count);
    gl.drawArrays(gl.TRIANGLES,0,3);
    const data=new Uint32Array(count*4);
    gl.readPixels(0,0,1,count,gl.RGBA_INTEGER,gl.UNSIGNED_INT,data);
    if(gl.getError()!==gl.NO_ERROR)throw new Error("Readback failed");
    const renderer=gl.getExtension("WEBGL_debug_renderer_info");
    const name=gl.getParameter(renderer?renderer.UNMASKED_RENDERER_WEBGL:gl.RENDERER);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return [name,Array.from(new Float32Array(data.buffer))];
}
