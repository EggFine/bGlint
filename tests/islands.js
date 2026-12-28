() => {
    const {info,target}=current;
    const ext=gl.getExtension("EXT_texture_filter_anisotropic");
    if(!ext || gl.getParameter(ext.MAX_TEXTURE_MAX_ANISOTROPY_EXT)<4)throw Error("4x AF required");
    let checks=0;
    for(const native of [false,true]){
        gl.texParameterf(target,ext.TEXTURE_MAX_ANISOTROPY_EXT,native?4:1);
        const expr=native?
          "textureGrad(tex,uv,axis*4.*scale,vec2(-axis.y,axis.x)*scale)":
          "glintAtlasLod(tex,uv,axis,lod,last,taps)";
        const program=gl.createProgram();
        for(const [stage,body] of [[gl.VERTEX_SHADER,
            "void main(){gl_Position=vec4(vec2((gl_VertexID<<1)&2,gl_VertexID&2)*2.-1.,0.,1.);}"],
            [gl.FRAGMENT_SHADER,`precision highp float;precision highp sampler2DArray;
             uniform vec2 uv,axis;uniform float lod;uniform int last,taps;
             uniform highp sampler2D tex;out vec4 color;
             ${library}
             void main(){vec2 scale=exp2(lod)/vec2(textureSize(tex,0));color=vec4((${expr}).aaa,1.);}`]]){
            const shader=gl.createShader(stage);
            gl.shaderSource(shader,"#version 300 es\n"+body);gl.compileShader(shader);
            if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
            gl.attachShader(program,shader);gl.deleteShader(shader);
        }
        gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
        gl.useProgram(program);
        const u=name=>gl.getUniformLocation(program,name);
        gl.uniform1i(u("last"),info.last);gl.uniform1i(u("taps"),8);
        for(const [x,alpha] of [[63.5,30],[192.5,210]]){
            gl.uniform2f(u("uv"),x/256,.5);
            for(let t=0;t<8;t++){
                gl.uniform2f(u("axis"),Math.cos(t*Math.PI/8),Math.sin(t*Math.PI/8));
                for(let i=0;i<=2*info.last+(native?0:4);i++){
                    gl.uniform1f(u("lod"),i/2);gl.drawArrays(gl.TRIANGLES,0,3);
                    const pixel=new Uint8Array(4);
                    gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
                    if(gl.getError() || Math.abs(pixel[0]-alpha)>1)throw Error([native,x,t,i/2,pixel[0]]);
                    checks++;
                }
            }
        }
        gl.deleteProgram(program);
    }
    const identity=gl.getExtension("WEBGL_debug_renderer_info");
    return {checks,max_lod:info.last,native_checks:16*(2*info.last+1),
        actual_renderer:identity && gl.getParameter(identity.UNMASKED_RENDERER_WEBGL)};
}
