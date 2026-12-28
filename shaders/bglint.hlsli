#ifndef BGLINT_HLSLI
#define BGLINT_HLSLI

// Linear RGBA8, trilinear repeat. Keep all baked levels and disable sRGB.
// Supply unit tangent-space vectors pointing towards the viewer and light.
// Results include N.L with unit Fresnel. Apply F and intensity externally.
float3 glintNormal(float2 packedXY) {
    float2 xy = packedXY * 2.0 - 1.0;
    return normalize(float3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))));
}

float glintGGX(float3 n, float roughness, float3 v, float3 l, float3 h) {
    float nv = dot(n, v), nl = dot(n, l), nh = min(1.0, dot(n, h));
    if (nv <= 0.0 || nl <= 0.0 || nh <= 0.0) return 0.0;
    float r = max(0.075, roughness);
    float a2 = r*r*r*r;
    // Near a narrow peak, 1 - dot(n,h)^2 loses most of its precision.
    // The squared cross product gives sin^2 directly for unit vectors.
    float3 axis = cross(n, h);
    float d = dot(axis, axis) + nh*nh*a2;
    float g = nl * sqrt(nv*nv*(1.0 - a2) + a2)
            + nv * sqrt(nl*nl*(1.0 - a2) + a2);
    return 0.5 * nl * a2 / (3.14159265359 * d*d * g);
}

float glintLobe(float4 data, float3 v, float3 l, float3 h) {
    return data.a * glintGGX(glintNormal(data.rg), data.b, v, l, h);
}

float glintEvaluateSingle(float4 data, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(normalize(data.rgb * 2.0 - 1.0), data.a, v, l, normalize(v+l));
}

float glintEvaluateDual(float4 a, float4 b, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    float3 h = normalize(v+l);
    return glintLobe(a, v, l, h) + glintLobe(b, v, l, h);
}

// One linear RGBA8 or BC7 texture.
float glintSingle(Texture2D<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l) {
    return glintEvaluateSingle(material.Sample(filterState, uv), v, l);
}
float glintSingleLod(Texture2D<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateSingle(material.SampleLevel(filterState, uv, lod), v, l);
}

// A matched BC5 normal and BC7 roughness pair. Filter before reconstructing Z.
float glintPair(Texture2D<float4> normals, Texture2D<float4> roughness, SamplerState s, float2 uv, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(normals.Sample(s, uv).rg), roughness.Sample(s, uv).g, v, l, normalize(v+l));
}
float glintPairLod(Texture2D<float4> normals, Texture2D<float4> roughness, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(normals.SampleLevel(s, uv, lod).rg), roughness.SampleLevel(s, uv, lod).g, v, l, normalize(v+l));
}

// Two RGBA8 array layers from dual.
float glintSpecular(Texture2DArray<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l) {
    float4 a = material.Sample(filterState, float3(uv, 0.0));
    float4 b = material.Sample(filterState, float3(uv, 1.0));
    return glintEvaluateDual(a, b, v, l);
}
float glintSpecularLod(Texture2DArray<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l, float lod) {
    float4 a = material.SampleLevel(filterState, float3(uv, 0.0), lod);
    float4 b = material.SampleLevel(filterState, float3(uv, 1.0), lod);
    return glintEvaluateDual(a, b, v, l);
}
#endif
