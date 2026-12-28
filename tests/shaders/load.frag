#version 450
#extension GL_GOOGLE_include_directive : require
#include "bglint.glsl"
layout(set=0, binding=0) uniform sampler2DArray maps;
layout(set=0, binding=1) uniform sampler2D mono;
layout(location=0) in vec2 uv;
layout(location=0) out float spec;
void main() {
    vec3 v = vec3(0,0,1), l = normalize(vec3(.2,0,1));
    spec = glintSpecular(maps, uv, v, l) + glintSpecularLod(maps, uv, v, l, 1.25)
         + glintEllipse(maps, uv, v, l) + glintEllipseLod(maps, uv, v, l, 1.2)
         + glintAtlasLod(mono, uv, vec2(1,0), 1.25, 3, 8).a
         + glintSingle(mono, uv, v, l)
         + glintDirectional(mono, uv, v, l)
         + glintRadial(mono, uv, v, l)
         + glintRadialLod(mono, uv, v, l, 2.3)
         + glintDirectionalLod(mono, uv, v, l, 2.3) + glintSingleLod(mono, uv, v, l, 2.3)
         + glintRadialPair(mono, mono, uv, v, l)
         + glintRadialPairLod(mono, mono, uv, v, l, 1.5)
         + glintDirectionalPair(mono, mono, uv, v, l)
         + glintDirectionalPairLod(mono, mono, uv, v, l, 1.5)
         + glintPair(mono, mono, uv, v, l) + glintPairLod(mono, mono, uv, v, l, 2.3);
}
