#version 450
#extension GL_GOOGLE_include_directive : require
#include "glintbake.glsl"
layout(set=0, binding=0) uniform sampler2DArray maps;
layout(location=0) in vec2 uv;
layout(location=0) out float spec;
void main() {
    spec = glintSpecular(maps, uv, vec3(0,0,1), normalize(vec3(.2,0,1)));
}
