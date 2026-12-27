#ifndef GLINTBAKE_GLSL
#define GLINTBAKE_GLSL

// For a linear, trilinear sampler2DArray created by --method dual.
// Use unit tangent-space directions pointing towards the viewer and light.
// The result includes N.L with unit Fresnel. Apply F and light intensity outside.
vec3 glintNormal(vec2 packedXY) {
    vec2 xy = packedXY * 2.0 - 1.0;
    return normalize(vec3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))));
}

float glintLobe(vec4 data, vec3 v, vec3 l, vec3 h) {
    vec3 n = glintNormal(data.rg);
    float nv = dot(n, v), nl = dot(n, l), nh = min(1.0, dot(n, h));
    if (nv <= 0.0 || nl <= 0.0 || nh <= 0.0) return 0.0;
    float r = max(0.075, data.b);
    float a2 = r*r*r*r;
    float d = (1.0 - nh*nh) + nh*nh*a2;
    float g = nl * sqrt(nv*nv*(1.0 - a2) + a2)
            + nv * sqrt(nl*nl*(1.0 - a2) + a2);
    return data.a * 0.5 * nl * a2 / (3.14159265359 * d*d * g);
}

float glintSpecular(sampler2DArray material, vec2 uv, vec3 v, vec3 l) {
    vec4 a = texture(material, vec3(uv, 0.0));
    vec4 b = texture(material, vec3(uv, 1.0));
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    vec3 h = normalize(v+l);
    return glintLobe(a, v, l, h) + glintLobe(b, v, l, h);
}
#endif
