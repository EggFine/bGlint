#ifndef GLINTBAKE_HLSLI
#define GLINTBAKE_HLSLI

// Linear trilinear sampling. Input directions are unit vectors in tangent
// space. The return value includes N.L and assumes unit Fresnel.
float3 glintNormal(float2 packedXY) {
    float2 xy = packedXY * 2.0 - 1.0;
    return normalize(float3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))));
}

float glintLobe(float4 data, float3 v, float3 l, float3 h) {
    float3 n = glintNormal(data.rg);
    float nv = dot(n, v), nl = dot(n, l), nh = min(1.0, dot(n, h));
    if (nv <= 0.0 || nl <= 0.0 || nh <= 0.0) return 0.0;
    float r = max(0.075, data.b);
    float a2 = r*r*r*r;
    float d = (1.0 - nh*nh) + nh*nh*a2;
    float g = nl * sqrt(nv*nv*(1.0 - a2) + a2)
            + nv * sqrt(nl*nl*(1.0 - a2) + a2);
    return data.a * 0.5 * nl * a2 / (3.14159265359 * d*d * g);
}

float glintSpecular(Texture2DArray<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l) {
    float4 a = material.Sample(filterState, float3(uv, 0.0));
    float4 b = material.Sample(filterState, float3(uv, 1.0));
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    float3 h = normalize(v+l);
    return glintLobe(a, v, l, h) + glintLobe(b, v, l, h);
}
#endif
